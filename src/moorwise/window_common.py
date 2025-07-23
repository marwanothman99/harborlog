"""Shared mechanics for timed window bookings and coded fleets.

Ramp slots, courtesy cars and crane lifts all occupy a half-open
window ``[starts_at, ends_at)`` for one parent row, list coded rows
by status, move rows between statuses with an audit entry, and
invoice a fixed charge exactly once. Those mechanics live here
once; each module keeps its own names, error codes, messages and
audit entities, passed in explicitly so behaviour is unchanged.

Table and column names are interpolated into SQL, so they are
restricted to the closed allowlists below rather than trusted from
callers, mirroring ``store`` and ``booking_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import MoorwiseError, StateError, ValidationError

# Tables listable by an optional status filter, ordered by code.
_LIST_TABLES = {
    "picnic_areas",
    "clubhouse_rooms",
    "observatory_decks",
    "gym_rooms",
    "ramp_lanes",
    "cranes",
    "courtesy_cars",
    "catering_items",
    "helipads",
    "battery_lockers",
}
# (table, parent key) pairs whose live rows occupy a time window.
_WINDOW_TABLES = {
    ("ramp_slots", "lane_id"),
    ("courtesy_bookings", "car_id"),
    ("crane_lifts", "crane_id"),
    ("crane_lifts", "vessel_id"),
    ("helipad_bookings", "pad_id"),
    ("battery_sessions", "locker_id"),
}
# Statuses a window row may hold while still occupying its window.
_LIVE_STATUSES = {"scheduled", "in_progress", "booked", "out", "landed", "charging"}
# (table, column) pairs checked for a duplicate code or plate.
_UNIQUE_COLUMNS = {
    ("ramp_lanes", "code"),
    ("cranes", "code"),
    ("courtesy_cars", "code"),
    ("courtesy_cars", "plate"),
    ("helipads", "code"),
    ("battery_lockers", "code"),
}
# Tables whose status column the generic writer may move, with the
# audit entity each table's rows are recorded under.
_STATUS_ENTITIES = {
    "ramp_lanes": "ramp_lane",
    "ramp_slots": "ramp_slot",
    "ramp_permits": "ramp_permit",
    "cranes": "crane",
    "courtesy_cars": "courtesy_car",
    "courtesy_bookings": "courtesy_booking",
    "helipads": "helipad",
    "helipad_bookings": "helipad_booking",
    "battery_lockers": "battery_locker",
    "battery_sessions": "battery_session",
}
# (table, invoice column) pairs the fixed-fee invoicer may link.
_INVOICE_COLUMNS = {
    ("ramp_permits", "invoice_id"),
    ("courtesy_bookings", "invoiced_invoice_id"),
}

Getter = Callable[[sqlite3.Connection, int], dict[str, object]]


def _unknown(what: str) -> ValidationError:
    return ValidationError("unknown_table", f"no venue writer for {what}")


def list_by_status(
    conn: sqlite3.Connection,
    table: str,
    statuses: tuple[str, ...],
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Coded rows of ``table``, optionally filtered by status."""
    if table not in _LIST_TABLES:
        raise _unknown(table)
    store.require_list_options(limit, (status, "status", statuses))
    query = f"SELECT * FROM {table} WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?"  # noqa: S608
    return store.fetch_all(conn, query, (status, status, limit))


def require_code_free(
    conn: sqlite3.Connection,
    table: str,
    column: str,
    value: str,
    code: str,
    message: str,
) -> None:
    """Refuse a duplicate code/plate; ``message`` may use ``{clash}``
    and ``{value}``."""
    if (table, column) not in _UNIQUE_COLUMNS:
        raise _unknown(f"{table}.{column}")
    query = f"SELECT id FROM {table} WHERE {column} = ?"  # noqa: S608
    store.require_no_clash(conn, query, (value,), code, message)


def require_no_overlap(
    conn: sqlite3.Connection,
    *,
    table: str,
    parent_key: str,
    parent_id: int,
    starts_at: str,
    ends_at: str,
    statuses: tuple[str, ...],
    code: str,
    message: str,
) -> None:
    """Refuse a window overlapping a live row for the same parent.

    Half-open, so a window starting exactly when another ends does
    not clash. ``message`` may use ``{clash}``. Runs in the caller's
    write transaction, which is the overlap authority.
    """
    if (table, parent_key) not in _WINDOW_TABLES or not set(statuses) <= _LIVE_STATUSES:
        raise _unknown(table)
    placeholders = ", ".join("?" for _ in statuses)
    query = (
        f"SELECT id FROM {table} WHERE {parent_key} = ? "  # noqa: S608
        f"AND status IN ({placeholders}) AND starts_at < ? AND ? < ends_at LIMIT 1"
    )
    store.require_no_clash(conn, query, (parent_id, *statuses, ends_at, starts_at), code, message)


def update_status(
    conn: sqlite3.Connection,
    actor: str,
    table: str,
    record_id: int,
    status: str,
    *,
    action: str = "status",
    detail: str | None = None,
) -> None:
    """Move one row to ``status`` and audit it, in the caller's
    transaction. The audit detail defaults to the new status."""
    entity = _STATUS_ENTITIES.get(table)
    if entity is None:
        raise _unknown(table)
    query = f"UPDATE {table} SET status = ? WHERE id = ?"  # noqa: S608
    conn.execute(query, (status, record_id))
    store.audit(conn, actor, action, entity, record_id, status if detail is None else detail)


def transition_record(
    conn: sqlite3.Connection,
    actor: str,
    *,
    table: str,
    record_id: int,
    get: Getter,
    allowed: str,
    target: str,
    action: str,
    code: str,
    label: str,
    detail: Callable[[dict[str, object]], str] | None = None,
) -> dict[str, object]:
    """Move one record from its one allowed status to ``target``."""
    with store.write_transaction(conn):
        record = get(conn, record_id)
        store.require_state(record, allowed, code, label, record_id, target)
        update_status(
            conn,
            actor,
            table,
            record_id,
            target,
            action=action,
            detail=detail(record) if detail is not None else target,
        )
    return get(conn, record_id)


def invoice_fixed_charge(
    conn: sqlite3.Connection,
    actor: str,
    *,
    table: str,
    entity: str,
    record_id: int,
    get: Getter,
    due_date: str,
    ready_status: str,
    not_ready_code: str,
    label: str,
    invoice_column: str,
    already_invoiced_code: str,
    already_invoiced_message: str,
    charge_of: Callable[[dict[str, object]], int],
    describe: Callable[[dict[str, object]], str],
    zero_code: str,
    zero_message: str,
    zero_error: type[MoorwiseError],
    audit_detail: Callable[[dict[str, object], int, int], str],
    return_record: bool,
) -> dict[str, object]:
    """Draft-invoice a record's fixed charge exactly once.

    The record must be in ``ready_status`` and carry a non-zero
    charge; a zero charge is refused whole with the caller's error
    type rather than billed at zero. ``already_invoiced_message``
    may use ``{invoice_id}``.
    """
    if (table, invoice_column) not in _INVOICE_COLUMNS:
        raise _unknown(f"{table}.{invoice_column}")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        record = get(conn, record_id)
        store.require_state(record, ready_status, not_ready_code, label, record_id)
        if record[invoice_column] is not None:
            raise StateError(
                already_invoiced_code,
                already_invoiced_message.format(invoice_id=record[invoice_column]),
            )
        charge = charge_of(record)
        if charge == 0:
            raise zero_error(zero_code, zero_message)
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(record["customer_id"]),
            due_date=due_date,
            lines=[(describe(record), 1, charge)],
        )
        invoice_id = store.as_int(invoice["id"])
        query = f"UPDATE {table} SET {invoice_column} = ? WHERE id = ?"  # noqa: S608
        conn.execute(query, (invoice_id, record_id))
        store.audit(
            conn, actor, "invoice", entity, record_id, audit_detail(record, invoice_id, charge)
        )
    return get(conn, record_id) if return_record else invoice


def get_record(
    conn: sqlite3.Connection,
    select: str,
    record_id: int,
    field: str,
    entity: str,
    *,
    alias: str = "j",
) -> dict[str, object]:
    """Fetch one row by id through the module's joined select."""
    return store.fetch_by_id(conn, select + f" WHERE {alias}.id = ?", record_id, field, entity)


def list_filtered(
    conn: sqlite3.Connection,
    select: str,
    filters: Sequence[tuple[str, int | str]],
    order_by: str,
    limit: int | None,
) -> list[dict[str, object]]:
    """List rows with the sentinel-filter shape every module uses.

    Each filter is ``(column, value)``; a zero id or empty string
    means "no filter", matching the CLI's optional flags. Columns
    come from the calling module's own literals, never from input.
    """
    if limit is not None:
        store.require_list_options(limit)
    clauses = []
    params: list[object] = []
    for column, value in filters:
        sentinel = 0 if isinstance(value, int) else ""
        clauses.append(f"(? = {sentinel!r} OR {column} = ?)")
        params.extend((value, value))
    where = " AND ".join(clauses)
    query = f"{select} WHERE {where} ORDER BY {order_by}"
    if limit is None:
        return store.fetch_all(conn, query, tuple(params))
    return store.fetch_all(conn, query + " LIMIT ?", (*params, limit))
