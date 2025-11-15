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

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

ROOM_KINDS = ("standard", "party", "vip")
MAX_MICROPHONES = 12
MAX_SCREENS = 4
MAX_SONGS = 100000
MAX_SONG_REQUESTS = 100
CURFEW = "23:00"


_VENUE = venue_bookings.bind_venue(
    "karaoke",
    "room",
    5,
    priced_lines=(("Refreshment packs", "refreshment_packs", "refreshment_cents"),),
    kinds=ROOM_KINDS,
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
    _VENUE.require_range(microphones, 1, MAX_MICROPHONES, "microphones")
    if microphones > capacity:
        raise ValidationError(
            "karaoke_microphones_exceed_capacity",
            f"{microphones} microphones for a karaoke room holding {capacity}",
        )
    _VENUE.require_range(screens, 1, MAX_SCREENS, "screens")
    _VENUE.require_range(songs, 0, MAX_SONGS, "songs")
    _VENUE.require_flag(soundproof, "soundproof")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices=("refreshment_cents",),
        kind=clean_kind,
        microphones=microphones,
        screens=screens,
        songs=songs,
        soundproof=1 if soundproof else 0,
        refreshment_cents=refreshment_cents,
    )


get_room, list_rooms, set_room_status = _VENUE.venues()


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
    _VENUE.require_range(microphones_used, 1, MAX_MICROPHONES, "microphones_used")
    _VENUE.require_range(song_requests, 0, MAX_SONG_REQUESTS, "song_requests")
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
    _VENUE.parse_booking_window(starts_at, ends_at)
    with store.write_transaction(conn):
        room = _VENUE.fetch_bookable(conn, room_id, customer_id)
        _VENUE.require_room_for(room, singers, "singers")
        _VENUE.require_asked(room, microphones=(microphones_used, "microphones"))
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
            venue_common.BookingShell(room_id, customer_id, starts_at, ends_at, singers),
            microphones_used=microphones_used,
            song_requests=song_requests,
            refreshment_packs=refreshment_packs,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def karaoke_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "rooms": _VENUE.venue_count(conn),
            "rooms_by_kind": _VENUE.venues_by(conn, "kind", ROOM_KINDS),
            "soundproof_rooms": _VENUE.venues_flagged(conn, "soundproof"),
            "microphones": _VENUE.venue_sum(conn, "microphones"),
            **_VENUE.booking_sums(
                conn,
                singers="guests",
                song_requests="song_requests",
                refreshment_packs_sold="refreshment_packs",
            ),
        },
    )
