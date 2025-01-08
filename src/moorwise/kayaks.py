"""Kayak hire: the small fleet customers take out by the hour.

A kayak is either on the rack (``available``), out with a customer
(``hired``), in the workshop (``maintenance``), or gone from the fleet
(``retired``). ``hired`` is never set by hand: hiring a kayak moves it
there, returning it puts it back to ``available``, and marking a hire
``lost`` retires the kayak, since a kayak that never came back is no
longer part of the fleet. Manual status changes are therefore refused
while a kayak is out.

Safety kit is checked at the desk, not assumed: a hire must state how
many lifejackets went out with it, and that count must equal the
kayak's seat count -- one jacket per seat, no more and no fewer -- or
the hire is refused whole.

Billing is by started hour: the charge fixed on return is the ceiling
of the hire's length in hours (with a one-hour minimum, so handing the
kayak straight back still pays for the first hour) times the kayak's
hourly rate. A lost hire carries no charge here; replacement is a
separate conversation, not an hourly bill."""

from __future__ import annotations

import sqlite3

from moorwise import hire_common, store, validate
from moorwise.errors import ValidationError

KAYAK_STATUSES = hire_common.FLEET_STATUSES
MANUAL_KAYAK_STATUSES = hire_common.MANUAL_FLEET_STATUSES
HIRE_STATUSES = hire_common.HIRE_STATUSES
_SPEC = hire_common.FleetSpec("kayaks", "kayak", "kayak_hires", "kayak_hire", "kayak_id")
_HIRE_SELECT = (
    "SELECT h.*, k.code AS kayak_code, k.seats AS kayak_seats, "
    "k.hourly_cents AS kayak_hourly_cents, c.name AS customer_name "
    "FROM kayak_hires h JOIN kayaks k ON k.id = h.kayak_id "
    "JOIN customers c ON c.id = h.customer_id "
)


def billed_hours(minutes: int) -> int:
    """Started hours in a hire, with a one-hour minimum."""
    return hire_common.billed_hours(minutes)


def create_kayak(
    conn: sqlite3.Connection, actor: str, *, code: str, seats: int, hourly_cents: int
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    if isinstance(seats, bool) or not 1 <= seats <= 3:
        raise ValidationError("invalid_seats", "seats must be between 1 and 3")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    kayak_id = hire_common.create_item(
        conn,
        actor,
        _SPEC,
        code=clean_code,
        columns=("seats", "hourly_cents"),
        values=(seats, hourly_cents),
        audit_detail=f"{clean_code} {seats} seats {hourly_cents} cents/hour",
    )
    return get_kayak(conn, kayak_id)


def get_kayak(conn: sqlite3.Connection, kayak_id: int) -> dict[str, object]:
    return hire_common.get_item(conn, _SPEC, kayak_id, "kayak_id")


def list_kayaks(
    conn: sqlite3.Connection, *, status: str = "", seats: int = 0, limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", KAYAK_STATUSES))
    if isinstance(seats, bool) or not 0 <= seats <= 3:
        raise ValidationError("invalid_seats", "seats filter must be between 0 and 3")
    return hire_common.list_items(
        conn,
        _SPEC,
        limit=limit,
        filters=(("status", status, KAYAK_STATUSES), ("seats", seats, None)),
    )


def set_kayak_status(
    conn: sqlite3.Connection, actor: str, kayak_id: int, status: str
) -> dict[str, object]:
    """Move a kayak in/out of service by hand; refused while it is out."""
    hire_common.set_manual_status(
        conn,
        actor,
        _SPEC,
        kayak_id,
        "kayak_id",
        status,
        out_status="hired",
        out_code="kayak_hired",
        out_message="kayak {code} is out with a customer; return or lose the hire first",
    )
    return get_kayak(conn, kayak_id)


def hire_kayak(
    conn: sqlite3.Connection,
    actor: str,
    *,
    kayak_id: int,
    customer_id: int,
    lifejackets: int,
    hired_at: str = "",
) -> dict[str, object]:
    """Hire an available kayak; lifejackets must equal its seat count."""
    if isinstance(lifejackets, bool) or lifejackets < 0:
        raise ValidationError("invalid_lifejackets", "lifejackets must be a non-negative integer")
    start = hire_common.moment(hired_at, "hired_at")
    with store.write_transaction(conn):
        kayak = get_kayak(conn, kayak_id)
        hire_common.require_active_customer(conn, customer_id)
        store.require_state(kayak, "available", "kayak_not_available", "kayak", kayak["code"])
        seats = store.as_int(kayak["seats"])
        if lifejackets != seats:
            raise ValidationError(
                "lifejacket_count_mismatch",
                f"kayak {kayak['code']} has {seats} seats and needs "
                f"{seats} lifejackets, got {lifejackets}",
            )
        hire_id = hire_common.start_hire(
            conn,
            actor,
            _SPEC,
            item_id=kayak_id,
            customer_id=customer_id,
            start=start,
            audit_detail=(
                f"kayak {kayak['code']} to customer {customer_id} at "
                f"{hire_common.stamp(start)} with {lifejackets} lifejackets"
            ),
        )
    return get_hire(conn, hire_id)


def get_hire(conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
    return hire_common.get_hire(conn, _SPEC, _HIRE_SELECT, hire_id)


def list_hires(
    conn: sqlite3.Connection,
    *,
    kayak_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return hire_common.list_hires(
        conn,
        _SPEC,
        _HIRE_SELECT,
        order_column="hired_at",
        item_id=kayak_id,
        customer_id=customer_id,
        status=status,
        limit=limit,
    )


def return_kayak(
    conn: sqlite3.Connection, actor: str, hire_id: int, *, returned_at: str = ""
) -> dict[str, object]:
    """Take a kayak back, fix its charge, and return it to the rack."""
    end = hire_common.moment(returned_at, "returned_at")
    with store.write_transaction(conn):
        current = get_hire(conn, hire_id)
        store.require_state(
            current, "out", "invalid_hire_transition", "kayak_hire", hire_id, "returned"
        )
        hours = billed_hours(hire_common.return_minutes(current, end))
        charge = hours * store.as_int(current["kayak_hourly_cents"])
        hire_common.close_hire(
            conn,
            actor,
            _SPEC,
            current,
            hire_id,
            target="returned",
            action="return",
            audit_detail=(
                f"kayak {current['kayak_code']} back at {hire_common.stamp(end)}; "
                f"{hours} billed hours, charge {charge} cents"
            ),
            returned_stamp=hire_common.stamp(end),
            charge_cents=charge,
            fleet_status="available",
        )
    return get_hire(conn, hire_id)


def mark_lost(conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
    """Write off a kayak that never came back; the kayak is retired."""
    hire_common.mark_lost(
        conn,
        actor,
        _SPEC,
        _HIRE_SELECT,
        hire_id,
        code_key="kayak_code",
        audit_detail="kayak {code} lost; retired from the fleet",
    )
    return get_hire(conn, hire_id)


def kayaks_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Fleet counts, utilisation, and hire revenue."""
    by_status = hire_common.status_counts(conn, "kayaks", KAYAK_STATUSES)
    working = hire_common.working_fleet(by_status)
    hired = by_status["hired"]
    return {
        "kayaks_by_status": by_status,
        "hires_by_status": hire_common.status_counts(conn, "kayak_hires", HIRE_STATUSES),
        "total_kayaks": sum(by_status.values()),
        "working_fleet": working,
        "kayaks_hired": hired,
        "utilisation_basis_points": hire_common.utilisation_basis_points(hired, working),
        "revenue_cents": hire_common.returned_revenue(conn, _SPEC),
    }
