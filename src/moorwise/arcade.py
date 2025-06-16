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

from moorwise import booking_common, store, validate, venue_bookings, venue_common, window_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("arcade", "games", "vr")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_MACHINES = 200
MAX_MINIMUM_AGE = 21
MAX_TOKEN_PACKS = 100

_SPEC = venue_common.VenueSpec(
    venue_table="arcade_rooms",
    booking_table="arcade_bookings",
    parent_key="room_id",
    venue_entity="arcade_room",
    booking_entity="arcade_booking",
    id_field="room_id",
    code_alias="room_code",
    label="arcade room",
    booking_label="arcade booking",
    duplicate_code="duplicate_arcade_code",
    not_available_code="arcade_room_not_available",
    occupied_code="arcade_room_occupied",
    has_future_code="arcade_room_has_future_bookings",
    invalid_transition_code="invalid_arcade_transition",
    interval_code="invalid_arcade_interval",
    too_long_code="arcade_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Arcade room",
    not_finished_code="arcade_booking_not_finished",
    deposit_settled_code="arcade_deposit_already_settled",
    forfeit_code="arcade_deposit_forfeit_needs_completed",
    not_completed_code="arcade_booking_not_completed",
    already_invoiced_code="arcade_booking_already_invoiced",
)


def _token_lines(
    conn: sqlite3.Connection, booking: dict[str, object]
) -> list[tuple[str, int, int]]:
    del conn  # quantity and unit price ride on the booking row
    packs = store.as_int(booking["token_packs"])
    if not packs:
        return []
    return [("Token packs", packs, store.as_int(booking["token_pack_cents"]))]


_VENUE = venue_bookings.VenueBookings(_SPEC, invoice_extra_lines=_token_lines)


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
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("machines", machines, "checked"),
            ("minimum_age", minimum_age, "checked"),
            ("token_pack_cents", token_pack_cents, "non_negative"),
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
    store.require_list_options(
        limit,
        (status, "status", ROOM_STATUSES),
        (kind, "kind", ROOM_KINDS),
    )
    return window_common.list_filtered(
        conn,
        "SELECT * FROM arcade_rooms",
        [("status", status), ("kind", kind)],
        "code",
        limit,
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
        booking_common.require_window_free(
            conn,
            table=_SPEC.booking_table,
            parent_key=_SPEC.parent_key,
            parent_id=room_id,
            starts_at=starts_at,
            ends_at=ends_at,
            code=_SPEC.occupied_code,
            message=f"arcade room {room['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO arcade_bookings (room_id, customer_id, starts_at, ends_at, "
            "guests, youngest_age, token_packs, token_pack_cents, hourly_cents, "
            "deposit_cents, deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                room_id,
                customer_id,
                starts_at,
                ends_at,
                players,
                youngest_age,
                token_packs,
                store.as_int(room["token_pack_cents"]),
                store.as_int(room["hourly_cents"]),
                store.as_int(room["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", _SPEC.booking_entity, booking_id, str(room["code"]))
    return get_booking(conn, booking_id)


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def arcade_report(conn: sqlite3.Connection) -> dict[str, object]:
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS players, "
        "COALESCE(SUM(token_packs), 0) AS token_packs "
        "FROM arcade_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM arcade_rooms"),
            "rooms_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM arcade_rooms GROUP BY kind", ROOM_KINDS
            ),
            "machines": store.fetch_count(
                conn, "SELECT COALESCE(SUM(machines), 0) FROM arcade_rooms"
            ),
            "players": store.as_int(totals["players"]),
            "token_packs_sold": store.as_int(totals["token_packs"]),
        },
    )
