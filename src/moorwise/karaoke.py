"""Marina karaoke room bookings.

A room is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most five hours, so one party ending
at 22:00 and another starting at 22:00 do not clash. Rooms are
standard, party or VIP rooms with a stated microphone and screen
count and a song catalogue size; a booking declares its singers,
the microphones it will use, its song requests and any refreshment
packs, and a party larger than the room -- or asking for more
microphones than the room holds or than it has singers -- is
refused whole rather than trimmed.

Only a soundproofed room may run past the 23:00 curfew (or across
midnight); a late booking in an ordinary room is refused whole
rather than cut short. Refreshment packs are priced per pack on
the room and snapshotted at booking time alongside the hourly rate
and deposit; the deposit is held outside the invoice and settled
explicitly, returned or forfeited, never netted against the bill.
The shared venue mechanics live in ``venue_common``; this module
carries the karaoke names, codes, the singer/microphone/curfew
gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("standard", "party", "vip")
ROOM_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=5)
MAX_MICROPHONES = 12
MAX_SCREENS = 4
MAX_SONGS = 100000
MAX_SONG_REQUESTS = 100
CURFEW = "23:00"

_SPEC = venue_bookings.venue_spec("karaoke", "room", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Refreshment packs", "refreshment_packs", "refreshment_cents")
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
    microphones: int,
    screens: int = 1,
    songs: int = 0,
    soundproof: bool = False,
    hourly_cents: int,
    deposit_cents: int,
    refreshment_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", ROOM_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        microphones,
        1,
        MAX_MICROPHONES,
        "invalid_karaoke_microphones",
        "microphones must be a whole number",
        f"a karaoke room has 1..{MAX_MICROPHONES} microphones, not {microphones}",
    )
    if microphones > capacity:
        raise ValidationError(
            "karaoke_microphones_exceed_capacity",
            f"{microphones} microphones for a karaoke room holding {capacity}",
        )
    validate.require_int_range(
        screens,
        1,
        MAX_SCREENS,
        "invalid_karaoke_screens",
        "screens must be a whole number",
        f"a karaoke room has 1..{MAX_SCREENS} screens, not {screens}",
    )
    validate.require_int_range(
        songs,
        0,
        MAX_SONGS,
        "invalid_karaoke_songs",
        "songs must be a whole number",
        f"a song catalogue holds 0..{MAX_SONGS} songs, not {songs}",
    )
    if not isinstance(soundproof, bool):
        raise ValidationError("invalid_karaoke_soundproof", "soundproof must be true or false")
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
            ("microphones", microphones, "checked"),
            ("screens", screens, "checked"),
            ("songs", songs, "checked"),
            ("soundproof", 1 if soundproof else 0, "checked"),
            ("refreshment_cents", refreshment_cents, "non_negative"),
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
    singers: int,
    microphones_used: int = 1,
    song_requests: int = 0,
    refreshment_packs: int = 0,
) -> dict[str, object]:
    validate.require_positive(singers, "singers")
    validate.require_int_range(
        microphones_used,
        1,
        MAX_MICROPHONES,
        "invalid_karaoke_microphones_used",
        "microphones_used must be a whole number",
        f"a booking uses 1..{MAX_MICROPHONES} microphones, not {microphones_used}",
    )
    validate.require_int_range(
        song_requests,
        0,
        MAX_SONG_REQUESTS,
        "invalid_karaoke_song_requests",
        "song_requests must be a whole number",
        f"a booking requests 0..{MAX_SONG_REQUESTS} songs, not {song_requests}",
    )
    validate.require_non_negative(refreshment_packs, "refreshment_packs")
    if microphones_used > singers:
        raise ValidationError(
            "karaoke_microphones_exceed_singers",
            f"{microphones_used} microphones for {singers} singers",
        )
    if refreshment_packs > singers:
        raise ValidationError(
            "karaoke_refreshments_exceed_singers",
            f"{refreshment_packs} refreshment packs for {singers} singers",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        room = venue_common.fetch_bookable(conn, _SPEC, room_id, customer_id)
        if singers > store.as_int(room["capacity"]):
            raise ValidationError(
                "karaoke_room_too_small",
                f"{singers} singers for karaoke room {room['code']} " f"holding {room['capacity']}",
            )
        if microphones_used > store.as_int(room["microphones"]):
            raise ValidationError(
                "karaoke_not_enough_microphones",
                f"{microphones_used} microphones asked of karaoke room "
                f"{room['code']} holding {room['microphones']}",
            )
        late = ends_at[:10] != starts_at[:10] or ends_at[11:16] > CURFEW
        if late and not store.as_int(room["soundproof"]):
            raise ValidationError(
                "karaoke_room_not_soundproof",
                f"karaoke room {room['code']} is not soundproofed and " f"closes at {CURFEW}",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            room,
            venue_id=room_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=singers,
            extra=(
                ("microphones_used", microphones_used),
                ("song_requests", song_requests),
                ("refreshment_packs", refreshment_packs),
                ("refreshment_cents", store.as_int(room["refreshment_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def karaoke_report(conn: sqlite3.Connection) -> dict[str, object]:
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS singers, "
        "COALESCE(SUM(song_requests), 0) AS song_requests, "
        "COALESCE(SUM(refreshment_packs), 0) AS refreshment_packs "
        "FROM karaoke_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM karaoke_rooms"),
            "rooms_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM karaoke_rooms GROUP BY kind", ROOM_KINDS
            ),
            "soundproof_rooms": store.fetch_count(
                conn, "SELECT COUNT(*) FROM karaoke_rooms WHERE soundproof = 1"
            ),
            "microphones": store.fetch_count(
                conn, "SELECT COALESCE(SUM(microphones), 0) FROM karaoke_rooms"
            ),
            "singers": store.as_int(totals["singers"]),
            "song_requests": store.as_int(totals["song_requests"]),
            "refreshment_packs_sold": store.as_int(totals["refreshment_packs"]),
        },
    )
