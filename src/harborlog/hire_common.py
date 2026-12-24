"""Shared mechanics for the hire fleets (bikes, kayaks, boards, ...).

Each module owns its domain rules; the fleet plumbing (coded item, hire
row, overdue sweep, status report) lives here once, parameterised by
:class:`FleetSpec`. Codes/messages/audit stay caller-defined.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from harborlog import store, validate
from harborlog.crew import parse_datetime
from harborlog.errors import ConflictError, StateError, ValidationError
from harborlog.hire_reports import (
    in_use_today,
    overdue_window_rows,
    rentable_count,
    returned_revenue,
    status_counts,
    utilisation_basis_points,
    window_days,
    working_fleet,
)
from harborlog.hire_spec import (
    BOOKED_HIRE_STATUSES,
    FLEET_STATUSES,
    HIRE_STATUSES,
    MANUAL_FLEET_STATUSES,
    FleetSpec,
    checked_column,
    checked_table,
    fleet_table,
    hire_table,
)
from harborlog.registry import get_customer

__all__ = [
    "BOOKED_HIRE_STATUSES",
    "FLEET_STATUSES",
    "HIRE_STATUSES",
    "MANUAL_FLEET_STATUSES",
    "FleetSpec",
    "in_use_today",
    "overdue_window_rows",
    "rentable_count",
    "returned_revenue",
    "status_counts",
    "utilisation_basis_points",
    "window_days",
    "working_fleet",
]
_table = checked_table
_fleet = fleet_table
_hire = hire_table
_col = checked_column

Conn = sqlite3.Connection
_FMT = "%Y-%m-%dT%H:%M"
Row = dict[str, object]


def stamp(moment: datetime) -> str:
    return moment.strftime(_FMT)


def now_minute(now: datetime | None = None) -> datetime:
    moment = now if now is not None else datetime.now(timezone.utc).replace(tzinfo=None)
    return moment.replace(second=0, microsecond=0)


def moment(value: str, field: str) -> datetime:
    return parse_datetime(value, field) if value else now_minute()


def billed_hours(minutes: int, *, minimum: int = 1, validate_minutes: bool = False) -> int:
    if validate_minutes and (isinstance(minutes, bool) or minutes < 0):
        raise ValidationError("invalid_minutes", "minutes must be a non-negative integer")
    return max(minimum, -(-minutes // 60))


def create_item(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    *,
    code: str,
    columns: tuple[str, ...] = (),
    values: tuple[object, ...] = (),
    audit_detail: str,
) -> int:
    """Insert one item as available, refusing a duplicate code."""
    table = _fleet(spec)
    names = "".join(f", {_col(column)}" for column in columns)
    marks = "".join(", ?" for _ in values)
    with store.write_transaction(conn):
        clash = store.fetch_first(conn, f"SELECT id FROM {table} WHERE code = ?", (code,))  # noqa: S608
        if clash is not None:
            raise ConflictError(
                f"duplicate_{spec.entity}_code", f"code {code} already exists in {table}"
            )
        item_id = store.insert_row(
            conn,
            f"INSERT INTO {table} (code{names}, status, created_at) "  # noqa: S608
            f"VALUES (?{marks}, 'available', ?)",
            (code, *values, store.utc_now()),
        )
        store.audit(conn, actor, "create", spec.entity, item_id, audit_detail)
    return item_id


def get_item(conn: Conn, spec: FleetSpec, item_id: int, field: str) -> Row:
    return store.fetch_by_id(
        conn,
        f"SELECT * FROM {_fleet(spec)} WHERE id = ?",  # noqa: S608
        item_id,
        field,
        spec.entity,
    )


def list_items(
    conn: Conn,
    spec: FleetSpec,
    *,
    limit: int,
    filters: tuple[tuple[str, int | str, tuple[str, ...] | None], ...],
) -> list[Row]:
    """Fleet rows by code; filters validated in the order given."""
    options = tuple(
        (str(value), column, choices) for column, value, choices in filters if choices is not None
    )
    store.require_list_options(limit, *options)
    checked = [(_col(column), value) for column, value, _choices in filters]
    return store.list_filtered(
        conn,
        f"SELECT * FROM {_fleet(spec)}",  # noqa: S608
        checked,
        "code",
        limit,
    )


def set_manual_status(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    item_id: int,
    field: str,
    status: str,
    *,
    choices: tuple[str, ...] = MANUAL_FLEET_STATUSES,
    out_status: str = "",
    out_code: str = "",
    out_message: str = "",
    guard: Callable[[Conn, Row], None] | None = None,
) -> None:
    """Move one item by hand; ``out_message`` may contain ``{code}``."""
    validate.require_choice(status, "status", choices)
    with store.write_transaction(conn):
        item = get_item(conn, spec, item_id, field)
        if out_status and item["status"] == out_status:
            raise StateError(out_code, out_message.format(code=item["code"]))
        if guard is not None:
            guard(conn, item)
        conn.execute(f"UPDATE {_fleet(spec)} SET status = ? WHERE id = ?", (status, item_id))  # noqa: S608
        store.audit(conn, actor, "status", spec.entity, item_id, status)


def manual_status(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    item_id: int,
    status: str,
    get: Callable[[Conn, int], Row],
    *,
    out_message: str = "",
    choices: tuple[str, ...] = MANUAL_FLEET_STATUSES,
    guard: Callable[[Conn, Row], None] | None = None,
) -> Row:
    """A family's manual status move, returning the fresh row.

    Id field, out status and refusal code derive from the spec;
    families guarded by live work instead pass no ``out_message``.
    """
    set_manual_status(
        conn,
        actor,
        spec,
        item_id,
        spec.hire_fk,
        status,
        choices=choices,
        out_status=spec.out_status if out_message else "",
        out_code=f"{spec.entity}_{spec.out_status}" if out_message else "",
        out_message=out_message,
        guard=guard,
    )
    return get(conn, item_id)


def require_no_active(
    conn: Conn, query: str, params: tuple[object, ...], code: str, message: str
) -> None:
    """Refuse while a probe finds rows; ``message`` may use ``{active}``."""
    active = store.fetch_count(conn, query, params)
    if active:
        raise StateError(code, message.format(active=active))


def require_active_customer(conn: Conn, customer_id: int) -> Row:
    customer = get_customer(conn, customer_id)
    store.require_active_customer(customer, customer_id)
    return customer


def start_hire(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    *,
    item_id: int,
    customer_id: int,
    start: datetime,
    action: str = "hire",
    audit_detail: str,
    extra_columns: tuple[str, ...] = (),
    extra_values: tuple[object, ...] = (),
    charge_column: bool = True,
) -> int:
    """Insert an out hire and move the item to its out status."""
    names = "".join(f", {_col(column)}" for column in extra_columns)
    marks = "".join(", ?" for _ in extra_values)
    charge = (", charge_cents", ", NULL") if charge_column else ("", "")
    hire_id = store.insert_row(
        conn,
        f"INSERT INTO {_hire(spec)} ({_col(spec.hire_fk)}, customer_id, "  # noqa: S608
        f"{_col(spec.start_column)}, returned_at{names}, status{charge[0]}, created_at) "
        f"VALUES (?, ?, ?, NULL{marks}, 'out'{charge[1]}, ?)",
        (item_id, customer_id, stamp(start), *extra_values, store.utc_now()),
    )
    conn.execute(
        f"UPDATE {_fleet(spec)} SET status = ? WHERE id = ?",  # noqa: S608
        (spec.out_status, item_id),
    )
    store.audit(conn, actor, action, spec.hire_entity, hire_id, audit_detail)
    return hire_id


def with_duration(
    hire: Row, start_column: str = "hired_at", *, minimum_hours: int | None = 1
) -> Row:
    returned_at = hire["returned_at"]
    if returned_at is None:
        hire["duration_minutes"] = None
        if minimum_hours is not None:
            hire["billed_hours"] = None
    else:
        start = parse_datetime(str(hire[start_column]), start_column)
        end = parse_datetime(str(returned_at), "returned_at")
        minutes = int((end - start).total_seconds()) // 60
        hire["duration_minutes"] = minutes
        if minimum_hours is not None:
            hire["billed_hours"] = billed_hours(minutes, minimum=minimum_hours)
    return hire


def get_hire(
    conn: Conn,
    spec: FleetSpec,
    select: str,
    hire_id: int,
    *,
    alias: str = "h",
    field: str = "hire_id",
    minimum_hours: int | None = 1,
) -> Row:
    hire = store.fetch_by_id(
        conn, select + f"WHERE {alias}.id = ?", hire_id, field, spec.hire_entity
    )
    return with_duration(hire, spec.start_column, minimum_hours=minimum_hours)


def list_hires(
    conn: Conn,
    spec: FleetSpec,
    select: str,
    *,
    alias: str = "h",
    order_column: str,
    item_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    statuses: tuple[str, ...] = HIRE_STATUSES,
    limit: int = 500,
    minimum_hours: int | None = 1,
) -> list[Row]:
    store.require_list_options(limit, (status, "status", statuses))
    rows = store.fetch_all(
        conn,
        select
        + f"WHERE (? = 0 OR {alias}.{_col(spec.hire_fk)} = ?) "
        + f"AND (? = 0 OR {alias}.customer_id = ?) AND (? = '' OR {alias}.status = ?) "
        + f"ORDER BY {alias}.{_col(order_column)}, {alias}.id LIMIT ?",
        (item_id, item_id, customer_id, customer_id, status, status, limit),
    )
    return [
        with_duration(row, spec.start_column, minimum_hours=minimum_hours)
        if spec.start_column in row and "returned_at" in row
        else row
        for row in rows
    ]


def return_minutes(
    hire: Row,
    end: datetime,
    *,
    start_column: str = "hired_at",
    error_code: str = "returned_before_hired",
) -> int:
    start = parse_datetime(str(hire[start_column]), start_column)
    if end < start:
        raise ValidationError(
            error_code, f"returned_at {stamp(end)} is before {start_column} {stamp(start)}"
        )
    return int((end - start).total_seconds()) // 60


def close_hire(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    hire: Row,
    hire_id: int,
    *,
    target: str,
    action: str,
    audit_detail: str,
    returned_stamp: str | None = None,
    charge_cents: int | None = None,
    extra_assignments: tuple[tuple[str, object], ...] = (),
    fleet_status: str,
    fleet_assignments: tuple[tuple[str, object], ...] = (),
) -> None:
    """Write hire row, fleet row, and audit as one shape."""
    sets = ["status = ?"]
    params: list[object] = [target]
    if returned_stamp is not None:
        sets.append("returned_at = ?")
        params.append(returned_stamp)
    for column, value in extra_assignments:
        sets.append(f"{_col(column)} = ?")
        params.append(value)
    if charge_cents is not None:
        sets.append("charge_cents = ?")
        params.append(charge_cents)
    conn.execute(
        f"UPDATE {_hire(spec)} SET {', '.join(sets)} WHERE id = ?",  # noqa: S608
        (*params, hire_id),
    )
    fleet_sets = ["status = ?"]
    fleet_params: list[object] = [fleet_status]
    for column, value in fleet_assignments:
        fleet_sets.append(f"{_col(column)} = ?")
        fleet_params.append(value)
    conn.execute(
        f"UPDATE {_fleet(spec)} SET {', '.join(fleet_sets)} WHERE id = ?",  # noqa: S608
        (*fleet_params, store.as_int(hire[spec.hire_fk])),
    )
    store.audit(conn, actor, action, spec.hire_entity, hire_id, audit_detail)


def mark_lost(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    select: str,
    hire_id: int,
    *,
    alias: str = "h",
    field: str = "hire_id",
    code_key: str,
    audit_detail: str,
    minimum_hours: int | None = 1,
) -> None:
    """Write off an out hire: item retired, unbilled."""
    with store.write_transaction(conn):
        current = get_hire(
            conn, spec, select, hire_id, alias=alias, field=field, minimum_hours=minimum_hours
        )
        code = "invalid_hire_transition" if field == "hire_id" else "invalid_checkout_transition"
        store.require_state(current, "out", code, spec.hire_entity, hire_id, "lost")
        close_hire(
            conn,
            actor,
            spec,
            current,
            hire_id,
            target="lost",
            action="lost",
            audit_detail=audit_detail.format(code=current[code_key]),
            fleet_status="retired",
        )


def overdue_hires(
    conn: Conn,
    spec: FleetSpec,
    select: str,
    *,
    alias: str = "h",
    now: datetime | None,
    after: timedelta,
    minimum_hours: int | None = 1,
) -> list[Row]:
    """Out strictly past ``after`` (exactly at it is not overdue)."""
    moment = now_minute(now)
    start_column = _col(spec.start_column)
    rows = store.fetch_all(
        conn,
        select
        + f"WHERE {alias}.status = 'out' AND {alias}.{start_column} < ? "
        + f"ORDER BY {alias}.{start_column}, {alias}.id",
        (stamp(moment - after),),
    )
    overdue = []
    for row in rows:
        start = parse_datetime(str(row[spec.start_column]), spec.start_column)
        minutes_out = int((moment - start).total_seconds()) // 60
        row["minutes_out"] = minutes_out
        row["overdue_by_minutes"] = minutes_out - int(after.total_seconds()) // 60
        overdue.append(with_duration(row, spec.start_column, minimum_hours=minimum_hours))
    return overdue


def set_record_status(
    conn: Conn,
    actor: str,
    spec: FleetSpec,
    record_id: int,
    status: str,
    action: str,
    detail: str = "",
) -> None:
    conn.execute(f"UPDATE {_hire(spec)} SET status = ? WHERE id = ?", (status, record_id))  # noqa: S608
    store.audit(conn, actor, action, spec.hire_entity, record_id, detail)


def book_window(
    conn: Conn, spec: FleetSpec, *, item_id: int, start: date, end: date, code: str, message: str
) -> None:
    """Refuse a half-open window clashing with a booked/out hire."""
    store.require_no_clash(
        conn,
        f"SELECT id FROM {_hire(spec)} WHERE {_col(spec.hire_fk)} = ? "  # noqa: S608
        "AND status IN ('booked', 'out') AND starts_on < ? AND ? < ends_on",
        (item_id, end.isoformat(), start.isoformat()),
        code,
        message,
    )
