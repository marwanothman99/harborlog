"""Marina barbecue and picnic area bookings.

An area is booked for a half-open window ``[starts_at, ends_at)``, so a
party ending at 18:00 and another starting at 18:00 do not clash. The
hourly rate and the refundable deposit are snapshotted at booking time;
the deposit is held outside the invoice and settled explicitly, either
returned or forfeited, never silently netted against the bill. The
shared venue mechanics live in ``venue_common``; this module carries
the picnic names, codes and report shape.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import store, venue_common, window_common

AREA_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=8)

_SPEC = venue_common.VenueSpec(
    venue_table="picnic_areas",
    booking_table="picnic_bookings",
    parent_key="area_id",
    venue_entity="picnic_area",
    booking_entity="picnic_booking",
    id_field="area_id",
    code_alias="area_code",
    label="picnic area",
    booking_label="picnic booking",
    duplicate_code="duplicate_picnic_code",
    not_available_code="picnic_area_not_available",
    occupied_code="picnic_area_occupied",
    has_future_code="picnic_area_has_future_bookings",
    invalid_transition_code="invalid_picnic_transition",
    interval_code="invalid_picnic_interval",
    too_long_code="picnic_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Picnic area",
    not_finished_code="picnic_booking_not_finished",
    deposit_settled_code="picnic_deposit_already_settled",
    forfeit_code="picnic_deposit_forfeit_needs_completed",
    not_completed_code="picnic_booking_not_completed",
    already_invoiced_code="picnic_booking_already_invoiced",
)


def create_area(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    grills: int,
    hourly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
    return venue_common.create_venue(
        conn,
        actor,
        _SPEC,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(("grills", grills, "non_negative"),),
    )


def get_area(conn: sqlite3.Connection, area_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, area_id)


def list_areas(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return window_common.list_by_status(
        conn, "picnic_areas", AREA_STATUSES, status=status, limit=limit
    )


def set_area_status(
    conn: sqlite3.Connection,
    actor: str,
    area_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, area_id, status, now)


def book_area(
    conn: sqlite3.Connection,
    actor: str,
    *,
    area_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
) -> dict[str, object]:
    return venue_common.book_exclusive(
        conn,
        actor,
        _SPEC,
        venue_id=area_id,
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

    A cancelled booking's deposit can only be returned; forfeiting is
    for damage or mess left by a party that actually used the area.
    """
    return venue_common.settle_deposit(conn, actor, _SPEC, booking_id, outcome, get_booking)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once."""
    return venue_common.invoice_hourly(conn, actor, _SPEC, booking_id, due_date, get_booking)


def picnic_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    held, forfeited = venue_common.deposit_totals(conn, _SPEC)
    return {
        "areas": store.fetch_count(conn, "SELECT COUNT(*) FROM picnic_areas"),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "deposits_held_cents": held,
        "deposits_forfeited_cents": forfeited,
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
