"""Jet ski hire: powered craft let out by the hour, fuel included.

A ski is ``available``, ``hired``, ``maintenance``, or ``retired``;
``hired`` is never set by hand, returning a hire makes it available
again, and a ``lost`` hire retires it. Manual status changes and
refuelling are refused while a ski is out.

Fuel is a whole percent of the tank. A ski only goes out at least
half full (``MIN_FUEL_PERCENT_TO_HIRE``), snapshotted as
``fuel_out_percent``; the return gauge reading becomes its new level.
The charge is started hours (one-hour minimum) times the hourly
rate plus ``FUEL_CENTS_PER_PERCENT`` per percent point burned.
Returning fuller earns no credit. A lost hire carries no charge.
A hire still out after four hours is overdue; exactly four is not."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import hire_common, store, validate
from moorwise.errors import StateError, ValidationError

JETSKI_STATUSES = hire_common.FLEET_STATUSES
MANUAL_JETSKI_STATUSES = hire_common.MANUAL_FLEET_STATUSES
HIRE_STATUSES = hire_common.HIRE_STATUSES
MIN_FUEL_PERCENT_TO_HIRE = 50
FUEL_CENTS_PER_PERCENT = 40
OVERDUE_AFTER = timedelta(hours=4)
_SPEC = hire_common.FleetSpec("jetskis", "jetski", "jetski_hires", "jetski_hire", "jetski_id")
_HIRE_SELECT = (
    "SELECT h.*, j.code AS jetski_code, j.hourly_cents AS jetski_hourly_cents, "
    "c.name AS customer_name FROM jetski_hires h "
    "JOIN jetskis j ON j.id = h.jetski_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def _require_fuel_percent(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ValidationError(
            "invalid_fuel_percent", f"{field} must be a whole percent between 0 and 100"
        )
    return value


def billed_hours(minutes: int) -> int:
    """Started hours in a hire, with a one-hour minimum."""
    return hire_common.billed_hours(minutes, validate_minutes=True)


def fuel_charge_cents(fuel_out_percent: int, fuel_in_percent: int) -> int:
    """Fuel burned between hand-over and return, at the fixed rate."""
    _require_fuel_percent(fuel_out_percent, "fuel_out_percent")
    _require_fuel_percent(fuel_in_percent, "fuel_in_percent")
    return FUEL_CENTS_PER_PERCENT * max(0, fuel_out_percent - fuel_in_percent)


def quote_charge(
    hourly_cents: int, minutes: int, fuel_out_percent: int, fuel_in_percent: int
) -> int:
    """What a hire of ``minutes`` burning that much fuel would be billed."""
    validate.require_non_negative(hourly_cents, "hourly_cents")
    return billed_hours(minutes) * hourly_cents + fuel_charge_cents(
        fuel_out_percent, fuel_in_percent
    )


def create_jetski(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    hourly_cents: int,
    fuel_percent: int = 100,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    _require_fuel_percent(fuel_percent, "fuel_percent")
    jetski_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("hourly_cents", "fuel_percent"),
        values=(hourly_cents, fuel_percent),
        audit_detail=f"{clean_code} {hourly_cents} cents/hour, fuel {fuel_percent}%",
    )
    return get_jetski(conn, jetski_id)


def get_jetski(conn: sqlite3.Connection, jetski_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, jetski_id, "jetski_id")


def list_jetskis(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn, _SPEC, limit=limit, filters=(("status", status, JETSKI_STATUSES),)
    )


def set_jetski_status(
    conn: sqlite3.Connection, actor: str, jetski_id: int, status: str
) -> dict[str, object]:
    """Move a ski in/out of service by hand; refused while it is out."""
    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        jetski_id,
        "jetski_id",
        status,
        out_status="hired",
        out_code="jetski_hired",
        out_message="jetski {code} is out with a customer; return or lose the hire first",
    )
    return get_jetski(conn, jetski_id)


def refuel_jetski(
    conn: sqlite3.Connection, actor: str, jetski_id: int, fuel_percent: int
) -> dict[str, object]:
    """Record the tank level after refuelling; only ever raises it."""
    _require_fuel_percent(fuel_percent, "fuel_percent")
    with store.write_transaction(conn):
        jetski = get_jetski(conn, jetski_id)
        if jetski["status"] == "hired":
            raise StateError(
                "jetski_hired",
                f"jetski {jetski['code']} is out with a customer; "
                "it cannot be refuelled until it comes back",
            )
        current = store.as_int(jetski["fuel_percent"])
        if fuel_percent < current:
            raise ValidationError(
                "fuel_level_decrease",
                f"refuelling cannot lower the level from {current}% to {fuel_percent}%",
            )
        conn.execute("UPDATE jetskis SET fuel_percent = ? WHERE id = ?", (fuel_percent, jetski_id))
        store.audit(
            conn, actor, "refuel", "jetski", jetski_id, f"fuel {current}% -> {fuel_percent}%"
        )
    return get_jetski(conn, jetski_id)


def hire_jetski(
    conn: sqlite3.Connection,
    actor: str,
    *,
    jetski_id: int,
    customer_id: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available, at-least-half-full ski to an active customer."""
    start = hire_common.moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        jetski = get_jetski(conn, jetski_id)
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(jetski, "available", "jetski_not_available", "jetski", jetski["code"])
        fuel_out = store.as_int(jetski["fuel_percent"])
        if fuel_out < MIN_FUEL_PERCENT_TO_HIRE:
            raise StateError(
                "jetski_fuel_too_low",
                f"jetski {jetski['code']} has {fuel_out}% fuel; "
                f"at least {MIN_FUEL_PERCENT_TO_HIRE}% is required to hire",
            )
        hire_id = hire_common.start_hire(
            conn,
            actor,
            _SPEC,
            item_id=jetski_id,
            customer_id=customer_id,
            start=start,
            extra_columns=("fuel_out_percent", "fuel_in_percent"),
            extra_values=(fuel_out, None),
            audit_detail=(
                f"jetski {jetski['code']} to customer {customer_id} at "
                f"{hire_common.stamp(start)}, fuel {fuel_out}%"
            ),
        )
    return get_hire(conn, hire_id)


def _with_fuel(hire: dict[str, object]) -> dict[str, object]:
    if hire["returned_at"] is None:
        hire["fuel_used_percent"] = None
        hire["fuel_charge_cents"] = None
    else:
        fuel_out = store.as_int(hire["fuel_out_percent"])
        fuel_in = store.as_int(hire["fuel_in_percent"])
        hire["fuel_used_percent"] = max(0, fuel_out - fuel_in)
        hire["fuel_charge_cents"] = fuel_charge_cents(fuel_out, fuel_in)
    return hire


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return _with_fuel(hire_common.get_hire(conn, _SPEC, _HIRE_SELECT, hire_id))


def list_hires(
    conn: sqlite3.Connection,
    *,
    jetski_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    rows = hire_common.list_hires(
        conn,
        _SPEC,
        _HIRE_SELECT,
        order_column="hired_at",
        item_id=jetski_id,
        customer_id=customer_id,
        status=status,
        limit=limit,
    )
    return [_with_fuel(row) for row in rows]


def return_jetski(
    conn: sqlite3.Connection,
    actor: str,
    hire_id: int,
    *,
    fuel_in_percent: int,
    returned_at: str = "",
) -> dict[str, object]:
    """Take a ski back, fix its charge, and return it to the pontoon."""
    _require_fuel_percent(fuel_in_percent, "fuel_in_percent")
    end = hire_common.moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current, "out", "invalid_hire_transition", "jetski_hire", hire_id, "returned"
        )
        hours = billed_hours(hire_common.return_minutes(current, end))
        fuel_out = store.as_int(current["fuel_out_percent"])
        charge = hours * store.as_int(current["jetski_hourly_cents"]) + fuel_charge_cents(
            fuel_out, fuel_in_percent
        )
        hire_common.close_hire(
            conn,
            actor,
            _SPEC,
            current,
            hire_id,
            target="returned",
            action="return",
            audit_detail=(
                f"jetski {current['jetski_code']} back at {hire_common.stamp(end)}; "
                f"{hours} billed hours, fuel {fuel_out}% -> {fuel_in_percent}%, "
                f"charge {charge} cents"
            ),
            returned_stamp=hire_common.stamp(end),
            charge_cents=charge,
            extra_assignments=(("fuel_in_percent", fuel_in_percent),),
            fleet_status="available",
            fleet_assignments=(("fuel_percent", fuel_in_percent),),
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a ski that never came back; it is retired, unbilled."""
    hire_common.mark_lost(
        conn,
        actor,
        _SPEC,
        _HIRE_SELECT,
        hire_id,
        code_key="jetski_code",
        audit_detail="jetski {code} lost; retired from the fleet",
    )
    return get_hire(conn, hire_id)


def overdue_hires(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    """Hires still out strictly more than four hours, oldest first."""
    rows = hire_common.overdue_hires(conn, _SPEC, _HIRE_SELECT, now=now, after=OVERDUE_AFTER)
    return [_with_fuel(row) for row in rows]


def jetski_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, fuel state, overdue hires, and revenue."""
    by_status = hire_common.status_counts(conn, "jetskis", JETSKI_STATUSES)
    working = hire_common.working_fleet(by_status)
    hired = by_status["hired"]
    fuel_used = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(MAX(0, fuel_out_percent - fuel_in_percent)), 0) "
        "FROM jetski_hires WHERE status = 'returned'",
    )
    return {
        "jetskis_by_status": by_status,
        "hires_by_status": hire_common.status_counts(conn, "jetski_hires", HIRE_STATUSES),
        "total_jetskis": sum(by_status.values()),
        "working_fleet": working,
        "jetskis_hired": hired,
        "utilisation_basis_points": hire_common.utilisation_basis_points(hired, working),
        "low_fuel_available": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM jetskis WHERE status = 'available' AND fuel_percent < ?",
            (MIN_FUEL_PERCENT_TO_HIRE,),
        ),
        "overdue_hires": len(overdue_hires(conn, now)),
        "fuel_used_percent": fuel_used,
        "fuel_revenue_cents": fuel_used * FUEL_CENTS_PER_PERCENT,
        "revenue_cents": hire_common.returned_revenue(conn, _SPEC),
    }
