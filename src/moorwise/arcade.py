"""Marina arcade and game room bookings.

A room is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one party ending
at 20:00 and another starting at 20:00 do not clash. Rooms are
arcade, table-games or virtual-reality rooms with a stated machine
count and a minimum player age; a booking declares its players and
the youngest player's age, and a party below the room's minimum --
or larger than the room -- is refused whole rather than trimmed.

Token packs are priced per pack on the room and snapshotted at
booking time alongside the hourly rate and deposit; the deposit is
held outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the arcade
names, codes, the player/age/token gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("arcade", "games", "vr")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_MACHINES = 200
MAX_MINIMUM_AGE = 21
MAX_TOKEN_PACKS = 100

_SPEC = venue_bookings.venue_spec("arcade", "room", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Token packs", "token_packs", "token_pack_cents")
    ),
    venue_filters=(("kind", ROOM_KINDS),),
)


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    machines: int,
    minimum_age: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    token_pack_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ROOM_KINDS)
    validate.require_int_range(
        machines,
        1,
        MAX_MACHINES,
        "invalid_arcade_machines",
        "machines must be a whole number",
        f"an arcade room has 1..{MAX_MACHINES} machines, not {machines}",
    )
    validate.require_int_range(
        minimum_age,
        0,
        MAX_MINIMUM_AGE,
        "invalid_arcade_minimum_age",
        "minimum_age must be a whole number",
        f"a minimum age is 0..{MAX_MINIMUM_AGE}, not {minimum_age}",
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("machines", machines, "checked"),
            ("minimum_age", minimum_age, "checked"),
            ("token_pack_cents", token_pack_cents, "non_negative"),
        ),
    )


get_room, list_rooms, set_room_status = _VENUE.venue_methods()


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    youngest_age: int,
    token_packs: int = 0,
) -> dict[str, object]:
    validate.require_positive(players, "players")
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_arcade_youngest_age",
        "youngest_age must be a whole number",
        f"a youngest player age is 0..120, not {youngest_age}",
    )
    validate.require_int_range(
        token_packs,
        0,
        MAX_TOKEN_PACKS,
        "invalid_arcade_token_packs",
        "token_packs must be a whole number",
        f"a booking takes 0..{MAX_TOKEN_PACKS} token packs, not {token_packs}",
    )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        room = venue_common.fetch_bookable(conn, _SPEC, room_id, customer_id)
        if players > store.as_int(room["capacity"]):
            raise ValidationError(
                "arcade_room_too_small",
                f"{players} players for arcade room {room['code']} " f"holding {room['capacity']}",
            )
        if youngest_age < store.as_int(room["minimum_age"]):
            raise ValidationError(
                "arcade_player_too_young",
                f"youngest player is {youngest_age}, arcade room {room['code']} "
                f"is for ages {room['minimum_age']} and over",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            room,
            venue_common.BookingShell(room_id, customer_id, starts_at, ends_at, players),
            extra=(
                ("youngest_age", youngest_age),
                ("token_packs", token_packs),
                ("token_pack_cents", store.as_int(room["token_pack_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def arcade_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "rooms": _VENUE.venue_count(conn),
            "rooms_by_kind": _VENUE.venues_by(conn, "kind", ROOM_KINDS),
            "machines": _VENUE.venue_sum(conn, "machines"),
            **_VENUE.booking_sums(conn, ("players", "guests"), ("token_packs_sold", "token_packs")),
        },
    )
