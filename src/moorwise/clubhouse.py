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
from datetime import datetime, timedelta

from moorwise import store, venue_common, window_common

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
    return venue_common.create_venue(
        conn,
        actor,
        _SPEC,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
    )


def get_room(conn: sqlite3.Connection, room_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, room_id)


def list_rooms(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return window_common.list_by_status(
        conn, "clubhouse_rooms", ROOM_STATUSES, status=status, limit=limit
    )


def set_room_status(
    conn: sqlite3.Connection,
    actor: str,
    room_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, room_id, status, now)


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
    return venue_common.book_exclusive(
        conn,
        actor,
        _SPEC,
        venue_id=room_id,
        customer_id=customer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        guests=guests,
        get_booking=get_booking,
    )


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    booking = venue_common.get_booking_row(conn, _SPEC, booking_id)
    catering = list_catering_lines(conn, booking_id=booking_id)
    booking["catering"] = catering
    booking["catering_cents"] = sum(
        store.as_int(line["quantity"]) * store.as_int(line["unit_cents"]) for line in catering
    )
    return booking


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return venue_common.list_booking_rows(
        conn, _SPEC, status=status, limit=limit, extra_select=_CATERING_TOTAL
    )


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    return venue_common.transition_booking(conn, actor, _SPEC, booking_id, target, get_booking)


def settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting is
    for damage or mess left by a party that actually used the room.
    """
    return venue_common.settle_deposit(conn, actor, _SPEC, booking_id, outcome, get_booking)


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


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice: room per started hour plus each catering line, once."""
    return venue_common.invoice_hourly(
        conn, actor, _SPEC, booking_id, due_date, get_booking, extra_lines=_catering_lines
    )


def clubhouse_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    held, forfeited = venue_common.deposit_totals(conn, _SPEC)
    catering = store.fetch_first(
        conn,
        "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) AS ordered "
        "FROM clubhouse_catering_lines l "
        "JOIN clubhouse_bookings b ON b.id = l.booking_id WHERE b.status != 'cancelled'",
    )
    return {
        "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM clubhouse_rooms"),
        "catering_items": store.fetch_count(
            conn, "SELECT COUNT(*) FROM catering_items WHERE status = 'active'"
        ),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "deposits_held_cents": held,
        "deposits_forfeited_cents": forfeited,
        "catering_ordered_cents": store.as_int(catering["ordered"]) if catering else 0,
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
