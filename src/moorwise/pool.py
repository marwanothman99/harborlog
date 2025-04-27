"""Marina swimming pool lane bookings.

A lane is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one party ending
at 09:00 and another starting at 09:00 do not clash. Each lane
records its length and depth and the water temperature it is kept
at; implausible dimensions (a two-metre lane, water at sauna heat)
are data errors, refused rather than stored. The hourly rate and
refundable deposit are snapshotted at booking time; the deposit is
held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the pool
names, codes, dimension ranges and report.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import store, venue_common
from moorwise.errors import ValidationError

LANE_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
# Plausible lane dimensions, inclusive: a training lane is at least
# ten metres and no marina pool runs a lane past a hundred; depth
# covers a shallow teaching lane through a diving end; water is
# kept swimmable, well below sauna heat.
LENGTH_RANGE_M = (10, 100)
DEPTH_RANGE_CM = (80, 500)
TEMPERATURE_RANGE_C = (20, 34)

_SPEC = venue_common.VenueSpec(
    venue_table="pool_lanes",
    booking_table="pool_bookings",
    parent_key="lane_id",
    venue_entity="pool_lane",
    booking_entity="pool_booking",
    id_field="lane_id",
    code_alias="lane_code",
    label="pool lane",
    booking_label="pool booking",
    duplicate_code="duplicate_pool_code",
    not_available_code="pool_lane_not_available",
    occupied_code="pool_lane_occupied",
    has_future_code="pool_lane_has_future_bookings",
    invalid_transition_code="invalid_pool_transition",
    interval_code="invalid_pool_interval",
    too_long_code="pool_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Pool lane",
    not_finished_code="pool_booking_not_finished",
    deposit_settled_code="pool_deposit_already_settled",
    forfeit_code="pool_deposit_forfeit_needs_completed",
    not_completed_code="pool_booking_not_completed",
    already_invoiced_code="pool_booking_already_invoiced",
)


def _require_dimension(value: int, field: str, bounds: tuple[int, int], unit: str) -> None:
    low, high = bounds
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"invalid_pool_{field}", f"{field} must be a whole number of {unit}")
    if not low <= value <= high:
        raise ValidationError(
            f"invalid_pool_{field}", f"a pool lane's {field} is {low}..{high} {unit}, not {value}"
        )


def create_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    length_m: int,
    depth_cm: int,
    temperature_c: int,
    capacity: int,
    hourly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
    _require_dimension(length_m, "length_m", LENGTH_RANGE_M, "metres")
    _require_dimension(depth_cm, "depth_cm", DEPTH_RANGE_CM, "centimetres")
    _require_dimension(temperature_c, "temperature_c", TEMPERATURE_RANGE_C, "degrees")
    return venue_common.create_venue(
        conn,
        actor,
        _SPEC,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("length_m", length_m, "checked"),
            ("depth_cm", depth_cm, "checked"),
            ("temperature_c", temperature_c, "checked"),
        ),
    )


def get_lane(conn: sqlite3.Connection, lane_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, lane_id)


def list_lanes(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", LANE_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM pool_lanes WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_lane_status(
    conn: sqlite3.Connection,
    actor: str,
    lane_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, lane_id, status, now)


def book_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    lane_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
) -> dict[str, object]:
    return venue_common.book_exclusive(
        conn,
        actor,
        _SPEC,
        venue_id=lane_id,
        customer_id=customer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        guests=guests,
        get_booking=get_booking,
    )


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return venue_common.get_booking_row(conn, _SPEC, booking_id)


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return venue_common.list_booking_rows(conn, _SPEC, status=status, limit=limit)


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    return venue_common.transition_booking(conn, actor, _SPEC, booking_id, target, get_booking)


def settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting
    is for damage left by a party that actually used the lane.
    Double settlement is refused, never silently repeated.
    """
    return venue_common.settle_deposit(conn, actor, _SPEC, booking_id, outcome, get_booking)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once."""
    return venue_common.invoice_hourly(conn, actor, _SPEC, booking_id, due_date, get_booking)


def pool_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    held, forfeited = venue_common.deposit_totals(conn, _SPEC)
    lanes_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM pool_lanes GROUP BY status", LANE_STATUSES
    )
    return {
        "lanes": store.fetch_count(conn, "SELECT COUNT(*) FROM pool_lanes"),
        "lanes_by_status": lanes_by_status,
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "deposits_held_cents": held,
        "deposits_forfeited_cents": forfeited,
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
