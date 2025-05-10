"""Clubhouse room hire with catering add-ons.

A room is hired for a half-open window ``[starts_at, ends_at)``, so a
party ending at 18:00 and another starting at 18:00 do not clash. The
hourly rate and the refundable deposit are snapshotted at booking time;
the deposit is held outside the invoice and settled explicitly, either
returned or forfeited, never silently netted against the bill. The
shared venue mechanics live in ``venue_common``; this module carries
the clubhouse names, codes, catering lines and report shape.

Catering is ordered from a small catalog of add-ons (buffets, drinks
packages, equipment). Each add-on line snapshots the catalog price when
it is added, so repricing the catalog never rewrites a booking that is
already made. Lines can only change while the booking is still
``booked``; once it completes, the invoice is the room hire per started
hour plus one line per catering add-on, created exactly once.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings, venue_common

ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
CATERING_STATUSES = ("active", "discontinued")
MAX_BOOKING = timedelta(hours=12)

_SPEC = venue_common.VenueSpec(
    venue_table="clubhouse_rooms",
    booking_table="clubhouse_bookings",
    parent_key="room_id",
    venue_entity="clubhouse_room",
    booking_entity="clubhouse_booking",
    id_field="room_id",
    code_alias="room_code",
    label="clubhouse room",
    booking_label="clubhouse booking",
    duplicate_code="duplicate_room_code",
    not_available_code="clubhouse_room_not_available",
    occupied_code="clubhouse_room_occupied",
    has_future_code="clubhouse_room_has_future_bookings",
    invalid_transition_code="invalid_clubhouse_transition",
    interval_code="invalid_clubhouse_interval",
    too_long_code="clubhouse_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Clubhouse room",
    not_finished_code="clubhouse_booking_not_finished",
    deposit_settled_code="clubhouse_deposit_already_settled",
    forfeit_code="clubhouse_deposit_forfeit_needs_completed",
    not_completed_code="clubhouse_booking_not_completed",
    already_invoiced_code="clubhouse_booking_already_invoiced",
)

_CATERING_TOTAL = (
    ", COALESCE((SELECT SUM(l.quantity * l.unit_cents) "
    "FROM clubhouse_catering_lines l WHERE l.booking_id = b.id), 0) AS catering_cents "
)


def _with_catering(conn: sqlite3.Connection, booking: dict[str, object]) -> dict[str, object]:
    catering = list_catering_lines(conn, booking_id=store.as_int(booking["id"]))
    booking["catering"] = catering
    booking["catering_cents"] = sum(
        store.as_int(line["quantity"]) * store.as_int(line["unit_cents"]) for line in catering
    )
    return booking


def list_catering_lines(
    conn: sqlite3.Connection, *, booking_id: int, limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(
        conn,
        "SELECT l.*, i.code AS item_code, i.name AS item_name, i.unit AS item_unit "
        "FROM clubhouse_catering_lines l JOIN catering_items i ON i.id = l.item_id "
        "WHERE l.booking_id = ? ORDER BY l.id LIMIT ?",
        (booking_id, limit),
    )


def _catering_lines(
    conn: sqlite3.Connection, booking: dict[str, object]
) -> list[tuple[str, int, int]]:
    return [
        (
            f"Catering {line['item_name']} ({line['item_unit']})",
            store.as_int(line["quantity"]),
            store.as_int(line["unit_cents"]),
        )
        for line in list_catering_lines(conn, booking_id=store.as_int(booking["id"]))
    ]


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    decorate_booking=_with_catering,
    list_extra_select=_CATERING_TOTAL,
    invoice_extra_lines=_catering_lines,
)

get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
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
    )


get_room = _VENUE.get_venue
list_rooms = _VENUE.list_venues
set_room_status = _VENUE.set_venue_status


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
) -> dict[str, object]:
    return _VENUE.book(
        conn,
        actor,
        venue_id=room_id,
        customer_id=customer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        guests=guests,
    )


def clubhouse_report(conn: sqlite3.Connection) -> dict[str, object]:
    catering = store.fetch_first(
        conn,
        "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) AS ordered "
        "FROM clubhouse_catering_lines l "
        "JOIN clubhouse_bookings b ON b.id = l.booking_id WHERE b.status != 'cancelled'",
    )
    return _VENUE.report(
        conn,
        {
            "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM clubhouse_rooms"),
            "catering_items": store.fetch_count(
                conn, "SELECT COUNT(*) FROM catering_items WHERE status = 'active'"
            ),
            "catering_ordered_cents": store.as_int(catering["ordered"]) if catering else 0,
        },
    )
