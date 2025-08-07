"""Marina recording studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most twelve hours, so one session
ending at 18:00 and another starting at 18:00 do not clash.
Studios are live, vocal, podcast or production rooms with a stated
input-channel count, headphone mixes and isolation booths; a
booking declares its musicians, purpose, the channels, mixes and
booths it will use, whether a house engineer is booked and how
many finished tracks it will take away, and a session asking for
more of anything than the studio holds is refused whole rather
than trimmed.

Mastering runs only in a production studio, and mixing or
mastering sessions must book the house engineer and declare at
least one finished track; finished tracks are not sold on a
tracking, overdub or podcast session. The hourly rate, deposit,
engineer rate and per-track mix price are snapshotted at booking
time; the engineer bills per started hour alongside the studio
hire and each finished track bills once. The deposit is held
outside the invoice and settled explicitly, returned or forfeited,
never netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the recording names, codes,
the channel/mix/booth/purpose gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

STUDIO_KINDS = ("live", "vocal", "podcast", "production")
PURPOSES = ("tracking", "overdub", "mixing", "mastering", "podcast")
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=12)
MAX_CHANNELS = 64
MAX_MIXES = 16
MAX_BOOTHS = 8
MAX_TRACKS = 50

_SPEC = venue_bookings.venue_spec("recording", "studio", MAX_BOOKING)


def _session_lines(
    conn: sqlite3.Connection, booking: dict[str, object]
) -> list[tuple[str, int, int]]:
    """Engineer line per started hour, plus one line per track batch."""
    del conn  # the snapshotted booking row carries everything needed
    lines: list[tuple[str, int, int]] = []
    if store.as_int(booking["engineer"]):
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        lines.append(
            (
                f"Recording engineer {booking['studio_code']} "
                f"{booking['starts_at']}..{booking['ends_at']}",
                booking_common.billable_hours(start, end),
                store.as_int(booking["engineer_hourly_cents"]),
            )
        )
    if store.as_int(booking["tracks"]):
        lines.append(
            (
                "Finished tracks",
                store.as_int(booking["tracks"]),
                store.as_int(booking["mix_cents"]),
            )
        )
    return lines


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=_session_lines,
    venue_filters=(("kind", STUDIO_KINDS),),
)


def create_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    input_channels: int,
    headphone_mixes: int = 0,
    isolation_booths: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    engineer_hourly_cents: int = 0,
    mix_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        input_channels,
        1,
        MAX_CHANNELS,
        "invalid_recording_input_channels",
        "input_channels must be a whole number",
        f"a recording studio has 1..{MAX_CHANNELS} input channels, not {input_channels}",
    )
    validate.require_int_range(
        headphone_mixes,
        0,
        MAX_MIXES,
        "invalid_recording_headphone_mixes",
        "headphone_mixes must be a whole number",
        f"a recording studio has 0..{MAX_MIXES} headphone mixes, not {headphone_mixes}",
    )
    if headphone_mixes > capacity:
        raise ValidationError(
            "recording_mixes_exceed_capacity",
            f"{headphone_mixes} headphone mixes for a studio holding {capacity}",
        )
    validate.require_int_range(
        isolation_booths,
        0,
        MAX_BOOTHS,
        "invalid_recording_isolation_booths",
        "isolation_booths must be a whole number",
        f"a recording studio has 0..{MAX_BOOTHS} isolation booths, not {isolation_booths}",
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
            ("input_channels", input_channels, "checked"),
            ("headphone_mixes", headphone_mixes, "checked"),
            ("isolation_booths", isolation_booths, "checked"),
            ("engineer_hourly_cents", engineer_hourly_cents, "non_negative"),
            ("mix_cents", mix_cents, "non_negative"),
        ),
    )


get_studio = _VENUE.get_venue


list_studios = _VENUE.list_venues


set_studio_status = _VENUE.set_venue_status


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    musicians: int,
    purpose: str = "tracking",
    channels_used: int = 1,
    mixes_used: int = 0,
    booths_used: int = 0,
    engineer: bool = False,
    tracks: int = 0,
) -> dict[str, object]:
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    validate.require_positive(musicians, "musicians")
    validate.require_int_range(
        channels_used,
        1,
        MAX_CHANNELS,
        "invalid_recording_channels_used",
        "channels_used must be a whole number",
        f"a session uses 1..{MAX_CHANNELS} channels, not {channels_used}",
    )
    validate.require_non_negative(mixes_used, "mixes_used")
    validate.require_non_negative(booths_used, "booths_used")
    validate.require_int_range(
        tracks,
        0,
        MAX_TRACKS,
        "invalid_recording_tracks",
        "tracks must be a whole number",
        f"a session finishes 0..{MAX_TRACKS} tracks, not {tracks}",
    )
    if not isinstance(engineer, bool):
        raise ValidationError("invalid_recording_engineer", "engineer must be true or false")
    if mixes_used > musicians:
        raise ValidationError(
            "recording_mixes_exceed_musicians",
            f"{mixes_used} headphone mixes for {musicians} musicians",
        )
    if booths_used > musicians:
        raise ValidationError(
            "recording_booths_exceed_musicians",
            f"{booths_used} isolation booths for {musicians} musicians",
        )
    if clean_purpose in {"mixing", "mastering"}:
        if not engineer:
            raise ValidationError(
                "recording_mix_needs_engineer",
                f"a {clean_purpose} session must book the house engineer",
            )
        if not tracks:
            raise ValidationError(
                "recording_mix_needs_tracks",
                f"a {clean_purpose} session must declare its finished tracks",
            )
    elif tracks:
        raise ValidationError(
            "recording_tracks_need_mix_session",
            "finished tracks are sold on mixing or mastering sessions only",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = venue_common.fetch_bookable(conn, _SPEC, studio_id, customer_id)
        if musicians > store.as_int(studio["capacity"]):
            raise ValidationError(
                "recording_studio_too_small",
                f"{musicians} musicians for recording studio {studio['code']} "
                f"holding {studio['capacity']}",
            )
        if channels_used > store.as_int(studio["input_channels"]):
            raise ValidationError(
                "recording_not_enough_channels",
                f"{channels_used} channels asked of recording studio "
                f"{studio['code']} holding {studio['input_channels']}",
            )
        if mixes_used > store.as_int(studio["headphone_mixes"]):
            raise ValidationError(
                "recording_not_enough_mixes",
                f"{mixes_used} headphone mixes asked of recording studio "
                f"{studio['code']} holding {studio['headphone_mixes']}",
            )
        if booths_used > store.as_int(studio["isolation_booths"]):
            raise ValidationError(
                "recording_not_enough_booths",
                f"{booths_used} isolation booths asked of recording studio "
                f"{studio['code']} holding {studio['isolation_booths']}",
            )
        if clean_purpose == "mastering" and studio["kind"] != "production":
            raise ValidationError(
                "recording_mastering_needs_production_studio",
                f"mastering runs in a production studio, not {studio['code']} "
                f"({studio['kind']})",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_id=studio_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=musicians,
            extra=(
                ("purpose", clean_purpose),
                ("channels_used", channels_used),
                ("mixes_used", mixes_used),
                ("booths_used", booths_used),
                ("engineer", 1 if engineer else 0),
                ("tracks", tracks),
                ("engineer_hourly_cents", store.as_int(studio["engineer_hourly_cents"])),
                ("mix_cents", store.as_int(studio["mix_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def recording_report(conn: sqlite3.Connection) -> dict[str, object]:
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS musicians, "
        "COALESCE(SUM(channels_used), 0) AS channels_used, "
        "COALESCE(SUM(tracks), 0) AS tracks, "
        "COALESCE(SUM(engineer), 0) AS engineer_sessions "
        "FROM recording_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "studios": store.fetch_count(conn, "SELECT COUNT(*) FROM recording_studios"),
            "studios_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM recording_studios GROUP BY kind", STUDIO_KINDS
            ),
            "input_channels": store.fetch_count(
                conn, "SELECT COALESCE(SUM(input_channels), 0) FROM recording_studios"
            ),
            "isolation_booths": store.fetch_count(
                conn, "SELECT COALESCE(SUM(isolation_booths), 0) FROM recording_studios"
            ),
            "musicians": store.as_int(totals["musicians"]),
            "channels_used": store.as_int(totals["channels_used"]),
            "tracks_finished": store.as_int(totals["tracks"]),
            "engineer_sessions": store.as_int(totals["engineer_sessions"]),
            "bookings_by_purpose": store.grouped_counts(
                conn,
                "SELECT purpose, COUNT(*) FROM recording_bookings "
                "WHERE status != 'cancelled' GROUP BY purpose",
                PURPOSES,
            ),
        },
    )
