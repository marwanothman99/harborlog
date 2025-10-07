"""Marina rowing erg studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most two hours, so one crew
finishing at 09:00 and another starting at 09:00 do not clash.
Studios are air, water or mixed rooms, and the kind is held to
the ergs actually installed: an air studio carries only air
ergs, a water studio only water ergs, and a mixed studio at
least one of each, so a transposed kind is refused rather than
recorded. A booking declares its rowers, format and level, and
the ergs, sliders, heart-rate monitors and seat pads it will
use: every rower rows an erg, so the ergs used must equal the
rowers, and sliders, monitors or seat pads beyond the rowers --
or beyond the studio's inventory -- are refused whole rather
than trimmed.

The format carries the session's discipline. A steady piece is
rowed at no more than 24 strokes a minute, intervals at 24 or
more and a race at 28 or more; a declared target rate outside
its format is refused whole. A test or race piece declares the
target 500-metre split it is chasing, and no other format may
declare one. A race is a crew piece of at least two rowers,
never a beginner session, rowed under a named coach in front
of a studio screen; a technique session likewise names its
coach, and an advanced session always does. Nobody under ten
rows.

The hourly rate, deposit and per-monitor and per-seat-pad hire
prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
rowing names, codes, the studio-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

STUDIO_KINDS = ("air", "water", "mixed")
FORMATS = ("steady", "intervals", "test", "race", "technique")
LEVELS = venue_common.LEVELS
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=2)

_SPEC = venue_bookings.venue_spec("rowing", "studio", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Heart-rate monitor hire", "monitors_used", "monitor_cents"),
        ("Seat pad hire", "seat_pads_used", "seat_pad_cents"),
    ),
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
    air_ergs: int = 0,
    water_ergs: int = 0,
    sliders: int = 0,
    screens: int = 0,
    heart_monitors: int = 0,
    seat_pads: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    monitor_cents: int = 0,
    seat_pad_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    venue_common.require_inventory(_SPEC, air_ergs, capacity, "air_ergs")
    venue_common.require_inventory(_SPEC, water_ergs, capacity, "water_ergs")
    if not 1 <= air_ergs + water_ergs <= capacity:
        raise ValidationError(
            "invalid_rowing_ergs",
            f"a rowing studio of capacity {capacity} takes 1..{capacity} ergs in all, "
            f"not {air_ergs + water_ergs}",
        )
    if clean_kind == "air" and water_ergs:
        raise ValidationError(
            "rowing_air_studio_has_water_ergs",
            "an air rowing studio carries only air ergs",
        )
    if clean_kind == "water" and air_ergs:
        raise ValidationError(
            "rowing_water_studio_has_air_ergs",
            "a water rowing studio carries only water ergs",
        )
    if clean_kind == "mixed" and not (air_ergs and water_ergs):
        raise ValidationError(
            "rowing_mixed_studio_needs_both_ergs",
            "a mixed rowing studio carries at least one air and one water erg",
        )
    venue_common.require_inventory(_SPEC, sliders, air_ergs + water_ergs, "sliders")
    validate.require_int_range(
        screens,
        0,
        12,
        "invalid_rowing_screens",
        "screens must be a whole number",
        f"a rowing studio takes 0..12 screens, not {screens}",
    )
    venue_common.require_inventory(_SPEC, heart_monitors, capacity, "heart_monitors")
    venue_common.require_inventory(_SPEC, seat_pads, capacity, "seat_pads")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("air_ergs", air_ergs, "checked"),
            ("water_ergs", water_ergs, "checked"),
            ("sliders", sliders, "checked"),
            ("screens", screens, "checked"),
            ("heart_monitors", heart_monitors, "checked"),
            ("seat_pads", seat_pads, "checked"),
            ("monitor_cents", monitor_cents, "non_negative"),
            ("seat_pad_cents", seat_pad_cents, "non_negative"),
        ),
    )


get_studio, list_studios, set_studio_status = _VENUE.venue_methods()


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    rowers: int,
    format: str = "steady",
    level: str = "all-levels",
    coach: str = "",
    youngest_age: int = 0,
    target_rate_spm: int = 0,
    target_split_seconds: int = 0,
    ergs_used: int = 0,
    sliders_used: int = 0,
    monitors_used: int = 0,
    seat_pads_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_coach = validate.require_optional_name(coach, "invalid_rowing_coach", "coach")
    venue_common.require_advanced_instructor(
        _SPEC, "rowing", clean_coach, needed=clean_level == "advanced"
    )
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_rowing_youngest_age",
        "youngest_age must be a whole number",
        f"the youngest rower is 0..120 years old, not {youngest_age}",
    )
    if 0 < youngest_age < 10:
        raise ValidationError(
            "rowing_youngest_too_young",
            "nobody under ten rows in the erg studio",
        )
    validate.require_int_range(
        target_rate_spm,
        0,
        42,
        "invalid_rowing_target_rate_spm",
        "target_rate_spm must be a whole number",
        f"a target rate is 0..42 strokes a minute, not {target_rate_spm}",
    )
    if target_rate_spm and target_rate_spm < 14:
        raise ValidationError(
            "invalid_rowing_target_rate_spm",
            f"a declared target rate is at least 14 strokes a minute, not {target_rate_spm}",
        )
    if clean_format == "steady" and target_rate_spm > 24:
        raise ValidationError(
            "rowing_steady_rate_too_high",
            f"a steady piece is rowed at no more than 24 strokes a minute, "
            f"not {target_rate_spm}",
        )
    if clean_format == "intervals" and 0 < target_rate_spm < 24:
        raise ValidationError(
            "rowing_intervals_rate_too_low",
            f"an intervals piece is rowed at 24 or more strokes a minute, "
            f"not {target_rate_spm}",
        )
    if clean_format == "race" and 0 < target_rate_spm < 28:
        raise ValidationError(
            "rowing_race_rate_too_low",
            f"a race piece is rowed at 28 or more strokes a minute, not {target_rate_spm}",
        )
    validate.require_int_range(
        target_split_seconds,
        0,
        240,
        "invalid_rowing_target_split_seconds",
        "target_split_seconds must be a whole number",
        f"a target split is 0..240 seconds per 500 metres, not {target_split_seconds}",
    )
    if clean_format in {"test", "race"} and not 70 <= target_split_seconds <= 240:
        raise ValidationError(
            "rowing_test_or_race_needs_target_split",
            f"a {clean_format} piece declares a target split of 70..240 seconds " "per 500 metres",
        )
    if clean_format not in {"test", "race"} and target_split_seconds:
        raise ValidationError(
            "rowing_split_needs_test_or_race",
            f"only a test or race piece declares a target split, not a {clean_format} piece",
        )
    if clean_format == "race" and clean_level == "beginner":
        raise ValidationError(
            "rowing_race_needs_experience",
            "a race piece is never a beginner session",
        )
    if clean_format in {"race", "technique"} and not clean_coach:
        raise ValidationError(
            f"rowing_{clean_format}_needs_coach",
            f"a {clean_format} rowing session must name its coach",
        )
    validate.require_positive(rowers, "rowers")
    if clean_format == "race" and rowers < 2:
        raise ValidationError(
            "rowing_race_needs_crew",
            f"a race piece is a crew piece of at least two rowers, not {rowers}",
        )
    venue_common.require_used("rowing", "rowers", ergs_used, rowers, "ergs")
    venue_common.require_used("rowing", "rowers", sliders_used, rowers, "sliders")
    venue_common.require_used("rowing", "rowers", monitors_used, rowers, "monitors")
    venue_common.require_used("rowing", "rowers", seat_pads_used, rowers, "seat_pads")
    if ergs_used != rowers:
        raise ValidationError(
            "rowing_each_rower_needs_an_erg",
            f"each of the {rowers} rowers rows an erg, not {ergs_used} ergs",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = _VENUE.fetch_bookable(conn, studio_id, customer_id, rowers, "rowers")
        held_ergs = store.as_int(studio["air_ergs"]) + store.as_int(studio["water_ergs"])
        if ergs_used > held_ergs:
            raise ValidationError(
                "rowing_ergs_exceed_studio",
                f"{ergs_used} ergs for rowing studio {studio['code']} with {held_ergs} ergs",
            )
        if clean_format == "race" and not store.as_int(studio["screens"]):
            raise ValidationError(
                "rowing_race_needs_screen",
                f"a race piece is rowed in front of a studio screen, and rowing "
                f"studio {studio['code']} carries none",
            )
        venue_common.require_held(
            _SPEC,
            studio,
            ("sliders", "sliders", sliders_used, "sliders"),
            ("monitors", "monitors", monitors_used, "heart_monitors"),
            ("seat_pads", "seat pads", seat_pads_used, "seat_pads"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_common.BookingShell(studio_id, customer_id, starts_at, ends_at, rowers),
            extra=(
                ("format", clean_format),
                ("level", clean_level),
                ("coach", clean_coach),
                ("youngest_age", youngest_age),
                ("target_rate_spm", target_rate_spm),
                ("target_split_seconds", target_split_seconds),
                ("ergs_used", ergs_used),
                ("sliders_used", sliders_used),
                ("monitors_used", monitors_used),
                ("seat_pads_used", seat_pads_used),
                ("monitor_cents", store.as_int(studio["monitor_cents"])),
                ("seat_pad_cents", store.as_int(studio["seat_pad_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def rowing_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "studios": _VENUE.venue_count(conn),
            "studios_by_kind": _VENUE.venues_by(conn, "kind", STUDIO_KINDS),
            **_VENUE.venue_sums(
                conn,
                ("air_ergs", "air_ergs"),
                ("water_ergs", "water_ergs"),
                ("sliders", "sliders"),
                ("screens", "screens"),
                ("heart_monitors", "heart_monitors"),
                ("seat_pads", "seat_pads"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("rowers", "guests"),
                ("ergs_used", "ergs_used"),
                ("sliders_used", "sliders_used"),
                ("monitors_used", "monitors_used"),
                ("seat_pads_used", "seat_pads_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
