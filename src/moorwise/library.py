"""Marina library reading room bookings.

A reading room is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most eight hours, so one party ending
at 17:00 and another starting at 17:00 do not clash. Rooms are
silent, group or children rooms; a meeting belongs in a group room
only and is refused whole elsewhere rather than quietly relabelled.
A booking states its readers, the desks and power outlets it will
use, any collection items to have reserved, and any printing pages;
desks cannot exceed readers or the room's desks, outlets cannot
exceed desks used or the room's outlets, and reserved items cannot
exceed the room's collection.

The hourly rate, deposit and per-page printing price are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never netted
against the bill. The shared venue mechanics live in
``venue_common``; this module carries the library names, codes, the
room-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("silent", "group", "children")
PURPOSES = ("reading", "study", "research", "meeting")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=8)
MAX_PRINTING_PAGES = 500
MAX_RESERVED_ITEMS = 50

_SPEC = venue_bookings.venue_spec("library", "room", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Printing", "printing_pages", "printing_cents")
    ),
)


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    desks: int,
    outlets: int,
    collection_items: int,
    hourly_cents: int,
    deposit_cents: int,
    printing_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ROOM_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        desks,
        1,
        capacity,
        "invalid_library_desks",
        "desks must be a whole number",
        f"a library room of capacity {capacity} takes 1..{capacity} desks, not {desks}",
    )
    validate.require_int_range(
        outlets,
        0,
        desks,
        "invalid_library_outlets",
        "outlets must be a whole number",
        f"{desks} desks take at most {desks} power outlets, not {outlets}",
    )
    return _VENUE.create(
        conn,
        actor,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("desks", desks, "checked"),
            ("outlets", outlets, "checked"),
            ("collection_items", collection_items, "non_negative"),
            ("printing_cents", printing_cents, "non_negative"),
        ),
    )


get_room = _VENUE.get_venue


def list_rooms(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return _VENUE.list_venues(
        conn, status=status, limit=limit, filters=(("kind", kind, ROOM_KINDS),)
    )


set_room_status = _VENUE.set_venue_status


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    readers: int,
    desks_used: int,
    purpose: str = "reading",
    outlets_used: int = 0,
    reserved_items: int = 0,
    printing_pages: int = 0,
) -> dict[str, object]:
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    validate.require_positive(readers, "readers")
    validate.require_int_range(
        desks_used,
        1,
        readers,
        "invalid_library_desks_used",
        "desks_used must be a whole number",
        f"{readers} readers use 1..{readers} desks, not {desks_used}",
    )
    validate.require_int_range(
        outlets_used,
        0,
        desks_used,
        "invalid_library_outlets_used",
        "outlets_used must be a whole number",
        f"{desks_used} desks use at most {desks_used} outlets, not {outlets_used}",
    )
    validate.require_int_range(
        reserved_items,
        0,
        MAX_RESERVED_ITEMS,
        "invalid_library_reserved_items",
        "reserved_items must be a whole number",
        f"a library booking reserves at most {MAX_RESERVED_ITEMS} items, not {reserved_items}",
    )
    validate.require_int_range(
        printing_pages,
        0,
        MAX_PRINTING_PAGES,
        "invalid_library_printing_pages",
        "printing_pages must be a whole number",
        f"a library booking prints at most {MAX_PRINTING_PAGES} pages, not {printing_pages}",
    )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        room = venue_common.fetch_bookable(conn, _SPEC, room_id, customer_id)
        booking_common.require_guests_fit(
            readers,
            room["capacity"],
            f"{readers} readers exceed library room capacity {room['capacity']}",
        )
        if clean_purpose == "meeting" and room["kind"] != "group":
            raise ValidationError(
                "library_meeting_needs_group_room",
                f"library room {room['code']} is a {room['kind']} room, not a group room",
            )
        if desks_used > store.as_int(room["desks"]):
            raise ValidationError(
                "library_desks_exceed_room",
                f"{desks_used} desks for library room {room['code']} "
                f"with {room['desks']} desks",
            )
        if outlets_used > store.as_int(room["outlets"]):
            raise ValidationError(
                "library_outlets_exceed_room",
                f"{outlets_used} outlets for library room {room['code']} "
                f"with {room['outlets']} outlets",
            )
        if reserved_items > store.as_int(room["collection_items"]):
            raise ValidationError(
                "library_reserved_items_exceed_collection",
                f"{reserved_items} reserved items from a collection of "
                f"{room['collection_items']} in library room {room['code']}",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            room,
            venue_id=room_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=readers,
            extra=(
                ("purpose", clean_purpose),
                ("desks_used", desks_used),
                ("outlets_used", outlets_used),
                ("reserved_items", reserved_items),
                ("printing_pages", printing_pages),
                ("printing_cents", store.as_int(room["printing_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def library_report(conn: sqlite3.Connection) -> dict[str, object]:
    rooms = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(desks), 0) AS desks, "
        "COALESCE(SUM(outlets), 0) AS outlets, "
        "COALESCE(SUM(collection_items), 0) AS collection_items FROM library_rooms",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS readers, "
        "COALESCE(SUM(desks_used), 0) AS desks_used, "
        "COALESCE(SUM(outlets_used), 0) AS outlets_used, "
        "COALESCE(SUM(reserved_items), 0) AS reserved_items, "
        "COALESCE(SUM(printing_pages), 0) AS printing_pages "
        "FROM library_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM library_rooms"),
            "rooms_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM library_rooms GROUP BY kind", ROOM_KINDS
            ),
            "desks": store.as_int(rooms["desks"]),
            "outlets": store.as_int(rooms["outlets"]),
            "collection_items": store.as_int(rooms["collection_items"]),
            "readers": store.as_int(totals["readers"]),
            "desks_used": store.as_int(totals["desks_used"]),
            "outlets_used": store.as_int(totals["outlets_used"]),
            "reserved_items": store.as_int(totals["reserved_items"]),
            "printing_pages": store.as_int(totals["printing_pages"]),
            "bookings_by_purpose": store.grouped_counts(
                conn,
                "SELECT purpose, COUNT(*) FROM library_bookings "
                "WHERE status != 'cancelled' GROUP BY purpose",
                PURPOSES,
            ),
        },
    )
