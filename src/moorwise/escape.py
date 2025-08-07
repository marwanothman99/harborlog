"""Marina escape room bookings.

A room runs one party at a time for a fixed session: the booked
half-open window ``[starts_at, ends_at)`` must last exactly the
room's stated duration (30 to 120 minutes), so a 60-minute room
cannot be booked for 45 or 90 minutes and then trimmed or padded.
Rooms are mystery, horror, adventure or family games with a
difficulty of 1 to 5, a puzzle count, a minimum party size and a
minimum age; a booking declares its players, the youngest player's
age and the party's experience, and a party that is too small, too
large, too young or -- on the hardest rooms -- too inexperienced
is refused whole rather than adjusted.

Some rooms offer a live actor; requesting one where none is
offered is refused whole. Hint packs and photo packs are priced
per pack on the room and snapshotted at booking time alongside the
hourly rate, deposit and actor fee; the deposit is held outside
the invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the escape names, codes, the
party/age/experience/duration gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

ROOM_KINDS = ("mystery", "horror", "adventure", "family")
EXPERIENCE_LEVELS = ("first-time", "casual", "experienced")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=2)
MIN_DURATION_MINUTES = 30
MAX_DURATION_MINUTES = 120
MAX_PUZZLES = 100
MAX_MINIMUM_AGE = 21
MAX_HINT_PACKS = 10

_SPEC = venue_bookings.venue_spec("escape", "room", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Hint packs", "hints_bought", "hint_cents"),
        ("Photo packs", "photo_packs", "photo_cents"),
        ("Live actor", "actor_requested", "actor_cents"),
    ),
    venue_filters=(("kind", ROOM_KINDS),),
)


def _range(value: int, low: int, high: int, field: str, what: str) -> None:
    validate.require_int_range(
        value,
        low,
        high,
        f"invalid_escape_{field}",
        f"{field} must be a whole number",
        f"{what} is {low}..{high}, not {value}",
    )


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    difficulty: int,
    puzzles: int,
    duration_minutes: int = 60,
    min_players: int = 2,
    minimum_age: int = 0,
    live_actor: bool = False,
    hourly_cents: int,
    deposit_cents: int,
    hint_cents: int = 0,
    photo_cents: int = 0,
    actor_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ROOM_KINDS)
    validate.require_positive(capacity, "capacity")
    _range(difficulty, 1, 5, "difficulty", "an escape room difficulty")
    _range(puzzles, 1, MAX_PUZZLES, "puzzles", "an escape room puzzle count")
    _range(
        duration_minutes,
        MIN_DURATION_MINUTES,
        MAX_DURATION_MINUTES,
        "duration_minutes",
        "an escape session length in minutes",
    )
    validate.require_positive(min_players, "min_players")
    if min_players > capacity:
        raise ValidationError(
            "escape_min_players_exceed_capacity",
            f"a minimum party of {min_players} for an escape room holding {capacity}",
        )
    _range(minimum_age, 0, MAX_MINIMUM_AGE, "minimum_age", "an escape room minimum age")
    if not isinstance(live_actor, bool):
        raise ValidationError("invalid_escape_live_actor", "live_actor must be true or false")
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
            ("difficulty", difficulty, "checked"),
            ("puzzles", puzzles, "checked"),
            ("duration_minutes", duration_minutes, "checked"),
            ("min_players", min_players, "checked"),
            ("minimum_age", minimum_age, "checked"),
            ("live_actor", 1 if live_actor else 0, "checked"),
            ("hint_cents", hint_cents, "non_negative"),
            ("photo_cents", photo_cents, "non_negative"),
            ("actor_cents", actor_cents, "non_negative"),
        ),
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
    players: int,
    youngest_age: int,
    experience: str = "first-time",
    hints_bought: int = 0,
    photo_packs: int = 0,
    actor_requested: bool = False,
) -> dict[str, object]:
    validate.require_positive(players, "players")
    _range(youngest_age, 0, 120, "youngest_age", "a youngest player age")
    clean_experience = validate.require_choice(experience, "experience", EXPERIENCE_LEVELS)
    _range(hints_bought, 0, MAX_HINT_PACKS, "hints_bought", "a hint pack count")
    validate.require_non_negative(photo_packs, "photo_packs")
    if photo_packs > players:
        raise ValidationError(
            "escape_photo_packs_exceed_players",
            f"{photo_packs} photo packs for {players} players",
        )
    if not isinstance(actor_requested, bool):
        raise ValidationError(
            "invalid_escape_actor_requested", "actor_requested must be true or false"
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    minutes = (
        int(
            (
                parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
            ).total_seconds()
        )
        // 60
    )
    with store.write_transaction(conn):
        room = venue_common.fetch_bookable(conn, _SPEC, room_id, customer_id)
        if players > store.as_int(room["capacity"]):
            raise ValidationError(
                "escape_room_too_small",
                f"{players} players for escape room {room['code']} holding {room['capacity']}",
            )
        if players < store.as_int(room["min_players"]):
            raise ValidationError(
                "escape_party_too_small",
                f"{players} players for escape room {room['code']} "
                f"needing at least {room['min_players']}",
            )
        if youngest_age < store.as_int(room["minimum_age"]):
            raise ValidationError(
                "escape_player_too_young",
                f"a {youngest_age}-year-old in escape room {room['code']} "
                f"for ages {room['minimum_age']} and up",
            )
        difficulty = store.as_int(room["difficulty"])
        if difficulty >= 5 and clean_experience != "experienced":
            raise ValidationError(
                "escape_room_too_hard",
                f"escape room {room['code']} is difficulty {difficulty} "
                "and needs an experienced party",
            )
        if difficulty >= 4 and clean_experience == "first-time":
            raise ValidationError(
                "escape_room_too_hard",
                f"escape room {room['code']} is difficulty {difficulty} "
                "and is not for a first-time party",
            )
        if minutes != store.as_int(room["duration_minutes"]):
            raise ValidationError(
                "escape_session_length_mismatch",
                f"escape room {room['code']} runs {room['duration_minutes']} "
                f"minute sessions, not {minutes}",
            )
        if actor_requested and not store.as_int(room["live_actor"]):
            raise ValidationError(
                "escape_no_live_actor",
                f"escape room {room['code']} offers no live actor",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            room,
            venue_id=room_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=players,
            extra=(
                ("youngest_age", youngest_age),
                ("experience", clean_experience),
                ("hints_bought", hints_bought),
                ("hint_cents", store.as_int(room["hint_cents"])),
                ("photo_packs", photo_packs),
                ("photo_cents", store.as_int(room["photo_cents"])),
                ("actor_requested", 1 if actor_requested else 0),
                ("actor_cents", store.as_int(room["actor_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def escape_room_report(conn: sqlite3.Connection) -> dict[str, object]:
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS players, "
        "COALESCE(SUM(hints_bought), 0) AS hints_bought, "
        "COALESCE(SUM(photo_packs), 0) AS photo_packs, "
        "COALESCE(SUM(actor_requested), 0) AS actor_sessions "
        "FROM escape_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM escape_rooms"),
            "rooms_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM escape_rooms GROUP BY kind", ROOM_KINDS
            ),
            "live_actor_rooms": store.fetch_count(
                conn, "SELECT COUNT(*) FROM escape_rooms WHERE live_actor = 1"
            ),
            "puzzles": store.fetch_count(
                conn, "SELECT COALESCE(SUM(puzzles), 0) FROM escape_rooms"
            ),
            "players": store.as_int(totals["players"]),
            "bookings_by_experience": store.grouped_counts(
                conn,
                "SELECT experience, COUNT(*) FROM escape_bookings "
                "WHERE status != 'cancelled' GROUP BY experience",
                EXPERIENCE_LEVELS,
            ),
            "hint_packs_sold": store.as_int(totals["hints_bought"]),
            "photo_packs_sold": store.as_int(totals["photo_packs"]),
            "actor_sessions": store.as_int(totals["actor_sessions"]),
        },
    )


escape_report = escape_room_report
