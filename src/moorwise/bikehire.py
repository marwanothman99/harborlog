"""Bike hire: the marina's rental bikes, hired out by the hour.

A bike is ``available``, out on ``hired``, in the workshop
(``maintenance``), or gone from the fleet (``retired``). ``hired`` is
never set by hand: hiring a bike moves it there, returning it puts it
back to ``available``, and marking a hire ``lost`` retires the bike,
since a bike that never came back is no longer part of the fleet.
Manual status changes are therefore refused while a bike is out.

Returning a bike charges whole hours rounded up (ceiling) at the
bike's hourly rate, so 61 minutes bills two hours and exactly 60
minutes bills one; a same-minute return bills nothing. The charge is
fixed on the hire row at return time and never recomputed, so later
rate changes cannot rewrite history. A hire still ``out`` more than
eight hours after it left is overdue; exactly eight hours is not, so
the boundary is strict."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import hire_common, store, validate
from moorwise.errors import ValidationError

BIKE_KINDS = ("city", "mountain", "electric")
BIKE_STATUSES = hire_common.FLEET_STATUSES
MANUAL_BIKE_STATUSES = hire_common.MANUAL_FLEET_STATUSES
HIRE_STATUSES = hire_common.HIRE_STATUSES
OVERDUE_AFTER = timedelta(hours=8)
_SPEC = hire_common.FleetSpec("bikes", "bike", "bike_hires", "bike_hire", "bike_id")
_HIRE_SELECT = (
    "SELECT h.*, b.code AS bike_code, b.kind AS bike_kind, "
    "b.hourly_cents AS hourly_cents, c.name AS customer_name "
    "FROM bike_hires h JOIN bikes b ON b.id = h.bike_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def _require_cents(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return validate.require_non_negative(value, field)


def create_bike(
    conn: sqlite3.Connection, actor: str, *, code: str, kind: str, hourly_cents: int
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_choice(kind, "kind", BIKE_KINDS)
    rate = _require_cents(hourly_cents, "hourly_cents")
    bike_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("kind", "hourly_cents"),
        values=(kind, rate),
        audit_detail=f"{clean_code} {kind} {rate} cents/hour",
    )
    return get_bike(conn, bike_id)


def get_bike(conn: sqlite3.Connection, bike_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, bike_id, "bike_id")


def list_bikes(
    conn: sqlite3.Connection, *, kind: str = "", status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return hire_common.list_items(
        conn,
        _SPEC,
        limit=limit,
        filters=(("kind", kind, BIKE_KINDS), ("status", status, BIKE_STATUSES)),
    )


def set_bike_status(
    conn: sqlite3.Connection, actor: str, bike_id: int, status: str
) -> dict[str, object]:
    """Move a bike in/out of service by hand; refused while it is out."""
    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        bike_id,
        "bike_id",
        status,
        out_status="hired",
        out_code="bike_hired",
        out_message="bike {code} is out on hire; return or lose the hire first",
    )
    return get_bike(conn, bike_id)


def hire_bike(
    conn: sqlite3.Connection,
    actor: str,
    *,
    bike_id: int,
    customer_id: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available bike to an active customer, atomically."""
    start = hire_common.moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        bike = get_bike(conn, bike_id)
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(bike, "available", "bike_not_available", "bike", bike["code"])
        hire_id = hire_common.start_hire(
            conn,
            actor,
            _SPEC,
            item_id=bike_id,
            customer_id=customer_id,
            start=start,
            audit_detail=(
                f"bike {bike['code']} to customer {customer_id} " f"at {hire_common.stamp(start)}"
            ),
        )
    return get_hire(conn, hire_id)


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return hire_common.get_hire(conn, _SPEC, _HIRE_SELECT, hire_id, minimum_hours=0)


def list_hires(
    conn: sqlite3.Connection,
    *,
    bike_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return hire_common.list_hires(
        conn,
        _SPEC,
        _HIRE_SELECT,
        order_column="hired_at",
        item_id=bike_id,
        customer_id=customer_id,
        status=status,
        limit=limit,
        minimum_hours=0,
    )


def return_bike(
    conn: sqlite3.Connection, actor: str, hire_id: int, *, returned_at: str = ""
) -> dict[str, object]:
    """Take a bike back and charge ceiling hours at its hourly rate."""
    end = hire_common.moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current, "out", "invalid_hire_transition", "bike_hire", hire_id, "returned"
        )
        minutes = hire_common.return_minutes(current, end)
        billed = hire_common.billed_hours(minutes, minimum=0)
        charge = billed * store.as_int(current["hourly_cents"])
        hire_common.close_hire(
            conn,
            actor,
            _SPEC,
            current,
            hire_id,
            target="returned",
            action="return",
            audit_detail=(
                f"bike {current['bike_code']} back at {hire_common.stamp(end)}; "
                f"{billed}h charge {charge} cents"
            ),
            returned_stamp=hire_common.stamp(end),
            charge_cents=charge,
            fleet_status="available",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a bike that never came back; the bike is retired."""
    hire_common.mark_lost(
        conn,
        actor,
        _SPEC,
        _HIRE_SELECT,
        hire_id,
        code_key="bike_code",
        audit_detail="bike {code} lost; retired from the fleet",
        minimum_hours=0,
    )
    return get_hire(conn, hire_id)


def overdue_hires(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    """Hires out more than eight hours; exactly eight is not overdue."""
    return hire_common.overdue_hires(
        conn, _SPEC, _HIRE_SELECT, now=now, after=OVERDUE_AFTER, minimum_hours=0
    )


def bikehire_report(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, object]:
    """Fleet counts, utilisation, overdue hires, and hire revenue."""
    moment = hire_common.now_minute(now)
    bikes_by_status = hire_common.status_counts(conn, "bikes", BIKE_STATUSES)
    bikes_by_kind = store.grouped_counts(
        conn, "SELECT kind, COUNT(*) FROM bikes GROUP BY kind", BIKE_KINDS
    )
    hires_by_status = hire_common.status_counts(conn, "bike_hires", HIRE_STATUSES)
    revenue_by_kind = {
        kind: store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(h.charge_cents), 0) FROM bike_hires h "
            "JOIN bikes b ON b.id = h.bike_id "
            "WHERE h.status = 'returned' AND b.kind = ?",
            (kind,),
        )
        for kind in BIKE_KINDS
    }
    working = hire_common.working_fleet(bikes_by_status)
    hired = bikes_by_status["hired"]
    return {
        "as_of": hire_common.stamp(moment),
        "bikes_by_status": bikes_by_status,
        "bikes_by_kind": bikes_by_kind,
        "hires_by_status": hires_by_status,
        "total_bikes": sum(bikes_by_status.values()),
        "working_fleet": working,
        "bikes_hired": hired,
        "utilisation_basis_points": hire_common.utilisation_basis_points(hired, working),
        "overdue_hires": len(overdue_hires(conn, moment)),
        "revenue_cents": hire_common.returned_revenue(conn, _SPEC),
        "revenue_by_kind_cents": revenue_by_kind,
    }
