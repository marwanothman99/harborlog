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

from moorwise import venue_bookings, venue_common

_VENUE = venue_bookings.bind_venue("picnic", "area", 8)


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
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=("grills",),
        grills=grills,
    )


get_area, list_areas, set_area_status = _VENUE.venues()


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
        venue_common.BookingShell(area_id, customer_id, starts_at, ends_at, guests),
    )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def picnic_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(conn, {"areas": _VENUE.venue_count(conn)})
