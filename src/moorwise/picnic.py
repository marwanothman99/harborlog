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
from datetime import timedelta

from moorwise import store, venue_bookings, venue_common

AREA_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=8)

_SPEC = venue_bookings.venue_spec("picnic", "area", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(_SPEC)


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
    return _VENUE.create(
        conn,
        actor,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(("grills", grills, "non_negative"),),
    )


get_area = _VENUE.get_venue
list_areas = _VENUE.list_venues
set_area_status = _VENUE.set_venue_status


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
    return _VENUE.book(
        conn,
        actor,
        venue_id=area_id,
        customer_id=customer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        guests=guests,
    )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def picnic_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn, {"areas": store.fetch_count(conn, "SELECT COUNT(*) FROM picnic_areas")}
    )
