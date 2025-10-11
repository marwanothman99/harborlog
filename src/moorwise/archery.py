"""Marina archery range bookings.

A range is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one session
ending at 18:00 and another starting at 18:00 do not clash.
Ranges are indoor, outdoor or field, and the kind is held to the
range actually built: an indoor hall shoots short distances, an
outdoor range long ones, and a booking past the range's own
maximum distance is refused rather than recorded. A booking
declares its discipline, purpose and level, the distance it will
shoot and the lanes, bows, arm guards and target faces it will
use. Beginners and juniors shoot under a named instructor, a
competition names its range officer, nobody under eight shoots,
and an unlit outdoor or field range closes at 19:00; equipment
beyond the archers, or beyond the range's inventory, is refused
whole rather than trimmed.

The hourly rate, deposit and per-bow, per-arm-guard and
per-target-face hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The shared
venue mechanics live in ``venue_common``; this module carries the
archery names, codes, the range-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import time, timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

RANGE_KINDS = ("indoor", "outdoor", "field")
DISCIPLINES = ("recurve", "compound", "barebow", "longbow")
PURPOSES = ("practice", "coaching", "competition")
LEVELS = venue_common.LEVELS
RANGE_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MAX_LANES = 24
MAX_TARGET_FACES = 48
MAX_ARCHERS = 64
# An indoor hall shoots at most 25 m, a field course is walked
# between 20 m and 60 m, and an outdoor range reaches the full
# 70 m recurve distance and beyond; a transposed kind cannot pass
# as a long indoor hall or a short outdoor range.
MAX_DISTANCE_M = {"indoor": (10, 25), "field": (20, 60), "outdoor": (30, 90)}
# Beginners shoot short while form is learned, whatever the range
# could reach.
BEGINNER_MAX_DISTANCE_M = 30
# Nobody under eight shoots, and juniors under twelve shoot only
# under a named instructor.
MINIMUM_AGE = 8
JUNIOR_AGE = 12
# An unlit outdoor or field range is unusable after dusk; 19:00
# is the marina's closing time for one.
UNLIT_CLOSE = time(19, 0)

_SPEC = venue_bookings.venue_spec("archery", "range", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Bow hire", "bows_used", "bow_cents"),
        ("Arm guard hire", "arm_guards_used", "arm_guard_cents"),
        ("Target faces", "faces_used", "face_cents"),
    ),
    venue_filters=(("kind", RANGE_KINDS),),
)


def create_range(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    lanes: int,
    max_distance_m: int,
    target_faces: int = 0,
    bow_sets: int = 0,
    arm_guard_sets: int = 0,
    floodlit: bool = False,
    hourly_cents: int,
    deposit_cents: int,
    bow_cents: int = 0,
    arm_guard_cents: int = 0,
    face_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", RANGE_KINDS)
    low, high = MAX_DISTANCE_M[clean_kind]
    _VENUE.require_range(max_distance_m, low, high, "max_distance_m")
    _VENUE.require_range(lanes, 1, MAX_LANES, "lanes")
    _VENUE.require_inventory(lanes, capacity, "lanes")
    _VENUE.require_range(target_faces, 0, MAX_TARGET_FACES, "target_faces")
    _VENUE.require_inventory(bow_sets, capacity, "bow_sets", noun="bow sets")
    _VENUE.require_inventory(arm_guard_sets, capacity, "arm_guard_sets", noun="arm guard sets")
    _VENUE.require_flag(floodlit, "floodlit")
    # An indoor hall is lit by the building; floodlights there are
    # a data error, not a feature.
    if clean_kind == "indoor" and floodlit:
        raise ValidationError(
            "archery_indoor_not_floodlit", "an indoor archery range carries no floodlights"
        )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("lanes", lanes, "checked"),
            ("max_distance_m", max_distance_m, "checked"),
            ("target_faces", target_faces, "checked"),
            ("bow_sets", bow_sets, "checked"),
            ("arm_guard_sets", arm_guard_sets, "checked"),
            ("floodlit", 1 if floodlit else 0, "checked"),
            ("bow_cents", bow_cents, "non_negative"),
            ("arm_guard_cents", arm_guard_cents, "non_negative"),
            ("face_cents", face_cents, "non_negative"),
        ),
    )


get_range, list_ranges, set_range_status = _VENUE.venue_methods()


def _require_daylight(range_row: dict[str, object], starts_at: str, ends_at: str) -> None:
    if range_row["kind"] == "indoor" or store.as_int(range_row["floodlit"]):
        return
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end.date() != start.date() or end.time() > UNLIT_CLOSE:
        raise ValidationError(
            "archery_range_not_floodlit",
            f"range {range_row['code']} has no floodlights and closes at "
            f"{UNLIT_CLOSE.strftime('%H:%M')}",
        )


def book_range(
    conn: sqlite3.Connection,
    actor: str,
    *,
    range_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    archers: int,
    discipline: str = "recurve",
    purpose: str = "practice",
    level: str = "all-levels",
    instructor: str = "",
    distance_m: int = 18,
    lanes_used: int = 1,
    bows_used: int = 0,
    arm_guards_used: int = 0,
    faces_used: int = 1,
    youngest_age: int = 0,
) -> dict[str, object]:
    clean_discipline = validate.require_choice(discipline, "discipline", DISCIPLINES)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_instructor = validate.require_optional_name(
        instructor, "invalid_archery_instructor", "instructor"
    )
    _VENUE.require_range(archers, 1, MAX_ARCHERS, "archers")
    _VENUE.require_range(distance_m, 5, 90, "distance_m")
    if clean_level == "beginner" and distance_m > BEGINNER_MAX_DISTANCE_M:
        raise ValidationError(
            "archery_beginner_distance_too_long",
            f"beginners shoot at most {BEGINNER_MAX_DISTANCE_M} m, not {distance_m}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "archery_youngest_too_young",
            f"the youngest archer is {youngest_age}; nobody under {MINIMUM_AGE} shoots",
        )
    if not clean_instructor:
        if clean_purpose == "coaching":
            raise ValidationError(
                "archery_coaching_needs_instructor",
                "an archery coaching session must name its instructor",
            )
        if clean_purpose == "competition":
            raise ValidationError(
                "archery_competition_needs_instructor",
                "an archery competition must name its range officer",
            )
        if clean_level == "beginner":
            raise ValidationError(
                "archery_beginner_needs_instructor",
                "beginner archers shoot under a named instructor",
            )
        if youngest_age and youngest_age < JUNIOR_AGE:
            raise ValidationError(
                "archery_junior_needs_instructor",
                f"the youngest archer is {youngest_age}; juniors under "
                f"{JUNIOR_AGE} shoot under a named instructor",
            )
    _VENUE.require_range(lanes_used, 1, archers, "lanes_used")
    venue_common.require_used("archery", "archers", bows_used, archers, "bows")
    venue_common.require_used("archery", "archers", arm_guards_used, archers, "arm_guards")
    _VENUE.require_range(faces_used, 0, lanes_used, "faces_used")
    if clean_level == "beginner" and arm_guards_used != archers:
        raise ValidationError(
            "archery_beginner_needs_arm_guards",
            f"all {archers} beginner archers wear an arm guard",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    with store.write_transaction(conn):
        range_row = venue_common.fetch_bookable(conn, _SPEC, range_id, customer_id)
        _VENUE.require_room_for(range_row, archers, "archers")
        if distance_m > store.as_int(range_row["max_distance_m"]):
            raise ValidationError(
                "archery_distance_exceeds_range",
                f"{distance_m} m for range {range_row['code']} "
                f"shooting at most {range_row['max_distance_m']} m",
            )
        _require_daylight(range_row, starts_at, ends_at)
        _VENUE.require_held(
            range_row,
            ("lanes", "lanes", lanes_used, "lanes"),
            ("bows", "bows", bows_used, "bow_sets"),
            ("arm_guards", "arm guards", arm_guards_used, "arm_guard_sets"),
            ("faces", "target faces", faces_used, "target_faces"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            range_row,
            venue_common.BookingShell(range_id, customer_id, starts_at, ends_at, archers),
            extra=(
                ("discipline", clean_discipline),
                ("purpose", clean_purpose),
                ("level", clean_level),
                ("instructor", clean_instructor),
                ("distance_m", distance_m),
                ("lanes_used", lanes_used),
                ("bows_used", bows_used),
                ("arm_guards_used", arm_guards_used),
                ("faces_used", faces_used),
                ("youngest_age", youngest_age),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def archery_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "ranges": _VENUE.venue_count(conn),
            "ranges_by_kind": _VENUE.venues_by(conn, "kind", RANGE_KINDS),
            "floodlit_ranges": _VENUE.venues_flagged(conn, "floodlit"),
            **_VENUE.venue_sums(
                conn,
                ("lanes", "lanes"),
                ("target_faces", "target_faces"),
                ("bow_sets", "bow_sets"),
                ("arm_guard_sets", "arm_guard_sets"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("archers", "guests"),
                ("lanes_used", "lanes_used"),
                ("bows_used", "bows_used"),
                ("arm_guards_used", "arm_guards_used"),
                ("faces_used", "faces_used"),
            ),
            "bookings_by_discipline": _VENUE.bookings_by(conn, "discipline", DISCIPLINES),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
