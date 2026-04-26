"""Catalog mechanics for storage resources: create, get, list, status.

Split from storage_common for size; specs and allowlists are shared.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import date

from moorwise import store, validate
from moorwise.errors import StateError
from moorwise.storage_common import (
    BOOKING_FKS,
    BOOKING_TABLES,
    RESOURCE_TABLES,
    Getter,
    Record,
    Resource,
    placeholders,
    require_name,
)

__all__ = [
    "create_resource",
    "create_resource_from",
    "get_resource",
    "list_resources",
    "set_resource_status",
]


def set_resource_status(
    conn: sqlite3.Connection,
    actor: str,
    resource: Resource,
    resource_id: int,
    status: str,
    get: Getter,
    today: date | None = None,
) -> Record:
    """Move a resource to ``status``, refusing to strand future bookings.

    Taking a resource out of service (any of its blocked statuses) is
    refused while a holding booking still runs past ``today``; the
    refusal is re-read inside the write transaction.
    """
    validate.require_choice(status, "status", resource.statuses)
    table = require_name(resource.table, RESOURCE_TABLES, "status writer")
    bookings = require_name(resource.booking_table, BOOKING_TABLES, "status guard")
    fk = require_name(resource.booking_fk, BOOKING_FKS, "status guard")
    with store.write_transaction(conn):
        get(conn, resource_id)
        if status in resource.blocked_statuses:
            active = store.fetch_count(
                conn,
                f"SELECT COUNT(*) FROM {bookings} WHERE {fk} = ? "  # noqa: S608
                f"AND status IN ({placeholders(resource.holding_statuses)}) "
                "AND ends_on > ?",
                (
                    resource_id,
                    *resource.holding_statuses,
                    (today or date.today()).isoformat(),
                ),
            )
            if active:
                raise StateError(
                    resource.error_code,
                    f"{resource.label} {resource_id} has {active} "
                    f"current/future {resource.noun}(s)",
                )
        store.set_status(conn, actor, table, resource_id, status)
    return get(conn, resource_id)


_CREATE_COLUMNS = {
    "code",
    "kind",
    "size_label",
    "monthly_cents",
    "max_length_cm",
    "max_beam_cm",
    "indoor",
    "level",
    "max_weight_kg",
    "nightly_cents",
    "last_inspected_on",
    "capacity",
    "daily_cents",
    "berth_id",
    "amps",
    "max_axles",
    "base_monthly_cents",
    "per_axle_monthly_cents",
    "per_metre_monthly_cents",
    "covered",
    "location",
    "capacity_kg",
    "setpoint_c_x10",
    "deposit_cents",
    "name",
    "species",
    "size",
    "walk_cents",
}
_FILTER_COLUMNS = {"kind", "status", "indoor", "level", "amps", "covered", "species"}
_ORDERINGS = {"code", "level, code"}


def create_resource(
    conn: sqlite3.Connection,
    actor: str,
    resource: Resource,
    code: str,
    duplicate_code: str,
    columns: Sequence[str],
    values: Sequence[object],
    get: Getter,
    *,
    status: str = "available",
    audit_detail: str | None = None,
    before_unique: Callable[[], object] | None = None,
) -> Record:
    """Insert one coded resource, refusing a duplicate code.

    The caller has validated every field; ``before_unique`` runs
    inside the transaction first (for example a pedestal's berth
    existence check, which precedes the duplicate-code refusal).
    """
    table = require_name(resource.table, RESOURCE_TABLES, "creator")
    checked = [require_name(column, _CREATE_COLUMNS, "creator") for column in columns]
    with store.write_transaction(conn):
        if before_unique is not None:
            before_unique()
        store.require_unique(conn, table, "code", code, duplicate_code)
        names = ", ".join([*checked, "status", "created_at"])
        marks = ", ".join("?" for _ in range(len(checked) + 2))
        resource_id = store.insert_row(
            conn,
            f"INSERT INTO {table} ({names}) VALUES ({marks})",  # noqa: S608
            (*values, status, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            _entity(table),
            resource_id,
            code if audit_detail is None else audit_detail,
        )
    return get(conn, resource_id)


# Columns whose cleaned local breaks the ``clean_<column>``
# convention in a storage create leaf.
_FIELD_ALIASES = {"size_label": "clean_size", "last_inspected_on": "inspected"}


def create_resource_from(
    values: Mapping[str, object],
    resource: Resource,
    duplicate_code: str,
    get: Getter,
    *,
    supplied: Mapping[str, object] | None = None,
    status: str = "available",
    audit_detail: str | None = None,
    before_unique: Callable[[], object] | None = None,
) -> Record:
    """Create a resource from its create leaf's own locals.

    The table's schema is the declaration, as in the venue
    facade: every column beyond ``id``/``status``/``created_at``
    rides in the leaf's locals under its own name or
    ``clean_<column>`` (the two shortened spellings are
    ``_FIELD_ALIASES``), booleans stored as 0/1, and any column
    the caller supplies separately rides in ``supplied``. A
    column the leaf does not hold is a programming error,
    refused loudly rather than stored as a default.
    """
    conn = values["conn"]
    if not isinstance(conn, sqlite3.Connection):
        raise TypeError("create_resource_from() got no connection local")
    table = require_name(resource.table, RESOURCE_TABLES, "creator")
    columns: list[str] = []
    picked: list[object] = []
    for row in conn.execute(f"PRAGMA table_info({table})"):
        column = str(row[1])
        if column in ("id", "status", "created_at"):
            continue
        if supplied is not None and column in supplied:
            value = supplied[column]
        else:
            source = _FIELD_ALIASES.get(column, f"clean_{column}")
            if source in values:
                value = values[source]
            elif column in values:
                value = values[column]
            else:
                raise TypeError(f"create_resource_from() got no local value for {column!r}")
        columns.append(column)
        picked.append(int(value) if isinstance(value, bool) else value)
    return create_resource(
        conn,
        str(values["actor"]),
        resource,
        str(values["clean_code"]),
        duplicate_code,
        columns,
        picked,
        get,
        status=status,
        audit_detail=audit_detail,
        before_unique=before_unique,
    )


def _entity(table: str) -> str:
    """Audit entity for a resource table: its singular form."""
    return table.removesuffix("s")


def get_resource(
    conn: sqlite3.Connection, resource: Resource, resource_id: int, *, join_berth: bool = False
) -> Record:
    """Fetch one resource or raise its not-found error."""
    table = require_name(resource.table, RESOURCE_TABLES, "getter")
    if join_berth:
        query = (
            f"SELECT p.*, b.code AS berth_code FROM {table} p "  # noqa: S608
            "LEFT JOIN berths b ON b.id = p.berth_id WHERE p.id = ?"
        )
    else:
        query = f"SELECT * FROM {table} WHERE id = ?"  # noqa: S608
    return store.fetch_by_id(conn, query, resource_id, resource.booking_fk, _entity(table))


def list_resources(
    conn: sqlite3.Connection,
    resource: Resource,
    limit: int,
    filters: Sequence[tuple[str, object, object]],
    *,
    order_by: str = "code",
    join_berth: bool = False,
) -> list[Record]:
    """List resources matching sentinel filters ``(column, value, unset)``.

    A filter whose value equals its unset sentinel (``""`` or ``0``)
    matches everything, mirroring the hand-written sentinel queries
    this replaces. The caller validates limit and filter choices
    first, preserving each module's error precedence.
    """
    store.require_list_options(limit)
    table = require_name(resource.table, RESOURCE_TABLES, "lister")
    ordering = require_name(order_by, _ORDERINGS, "lister")
    clauses: list[str] = []
    params: list[object] = []
    prefix = "p." if join_berth else ""
    for column, value, unset in filters:
        checked = require_name(column, _FILTER_COLUMNS, "lister")
        clauses.append(f"(? = ? OR {prefix}{checked} = ?)")
        params.extend([value, unset, value])
    where = " AND ".join(clauses) if clauses else "1 = 1"
    if join_berth:
        query = (
            f"SELECT p.*, b.code AS berth_code FROM {table} p "  # noqa: S608
            f"LEFT JOIN berths b ON b.id = p.berth_id WHERE {where} "
            f"ORDER BY p.{ordering} LIMIT ?"
        )
    else:
        query = f"SELECT * FROM {table} WHERE {where} ORDER BY {ordering} LIMIT ?"  # noqa: S608
    return store.fetch_all(conn, query, (*params, limit))


def get_booking(
    conn: sqlite3.Connection, select: str, alias: str, record_id: int, field: str, entity: str
) -> Record:
    """Fetch one booking row by id through the module's joined select."""
    return store.fetch_by_id(conn, select + f" WHERE {alias}.id = ?", record_id, field, entity)


def list_bookings(
    conn: sqlite3.Connection,
    select: str,
    filters: Sequence[tuple[str, int | str]],
    order_by: str,
    limit: int,
) -> list[Record]:
    """List booking rows with sentinel filters (0/"" means no filter).

    Select, columns, and ordering come from the calling module's own
    literals, never from input.
    """
    store.require_list_options(limit)
    clauses = []
    params: list[object] = []
    for column, value in filters:
        sentinel = 0 if isinstance(value, int) else ""
        clauses.append(f"(? = {sentinel!r} OR {column} = ?)")
        params.extend((value, value))
    query = f"{select} WHERE {' AND '.join(clauses)} ORDER BY {order_by} LIMIT ?"
    return store.fetch_all(conn, query, (*params, limit))
