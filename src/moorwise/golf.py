"""Marina indoor golf simulator bay bookings.

A bay is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most five hours, so one group
finishing at 18:00 and another teeing off at 18:00 do not clash.
Bays are standard, premium or tour grade, and the grade is held
to the bay actually built: the screen widens with the grade, an
auto-tee is a premium fitting and a putting green a tour one,
and a tour bay carries a second launch monitor. A booking
declares its format, purpose and level, the holes it will play
and the tee and slope it will play them from, how many of its
golfers are left-handed, and the club sets, shoes and ball packs
it will hire. Left-handed sets go to left-handed golfers and
right-handed sets to the rest, a scramble or best-ball needs a
team, match play is singles or doubles, a full eighteen is not
squeezed into a short slot, beginners stay off the championship
tee and off steep slopes, and equipment beyond the golfers, or
beyond the bay's inventory, is refused whole rather than
trimmed.

The hourly rate, deposit and per-club-set, per-shoe and
per-ball-pack hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this module
carries the golf names, codes, the bay-shape and booking gates
and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

BAY_KINDS = ("standard", "premium", "tour")
FORMATS = ("stroke-play", "match-play", "scramble", "best-ball")
PURPOSES = ("round", "practice", "coaching", "competition")
LEVELS = venue_common.LEVELS
TEES = ("championship", "regular", "forward")
BAY_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=5)
MAX_GOLFERS = 6
MAX_SPECTATOR_SEATS = 40
MAX_BALL_PACKS = 48
# The screen is the bay: a standard bay projects on a modest
# screen, a tour bay on a wall. The ranges overlap where a
# generous standard bay meets a compact premium one, but no
# grade is sold on a screen it does not have.
SCREEN_WIDTH_CM = {"standard": (250, 400), "premium": (350, 550), "tour": (450, 700)}
# A slope rating runs 55 (gentle) to 155 (brutal); beginners are
# kept on courses they can finish.
SLOPE_RATING = (55, 155)
BEGINNER_MAX_SLOPE = 125
# Simulator golf is quicker than the course, but not instant:
# nine holes need three quarters of an hour, eighteen twice
# that, however brisk the group claims to be.
HOLE_MINIMUMS = {9: timedelta(minutes=45), 18: timedelta(minutes=90)}

_SPEC = venue_bookings.venue_spec("golf", "bay", MAX_BOOKING, label="golf simulator bay")

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Left-handed club hire", "left_club_sets_used", "club_cents"),
        ("Right-handed club hire", "right_club_sets_used", "club_cents"),
        ("Shoe hire", "shoes_used", "shoe_cents"),
        ("Ball packs", "ball_packs_used", "ball_pack_cents"),
    ),
    venue_filters=(("kind", BAY_KINDS),),
)


def create_bay(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    screen_width_cm: int,
    launch_monitors: int = 1,
    spectator_seats: int = 0,
    auto_tee: bool = False,
    putting_green: bool = False,
    left_handed_sets: int = 0,
    right_handed_sets: int = 0,
    shoe_pairs: int = 0,
    ball_packs_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    club_cents: int = 0,
    shoe_cents: int = 0,
    ball_pack_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", BAY_KINDS)
    _VENUE.require_range(capacity, 1, MAX_GOLFERS, "capacity")
    low, high = SCREEN_WIDTH_CM[clean_kind]
    _VENUE.require_range(screen_width_cm, low, high, "screen_width_cm")
    _VENUE.require_range(launch_monitors, 1, 2, "launch_monitors")
    # A tour bay reads every shot twice; a standard bay does not
    # carry a second monitor it cannot use.
    if clean_kind == "tour" and launch_monitors != 2:
        raise ValidationError(
            "golf_tour_needs_two_monitors", "a tour golf simulator bay carries two launch monitors"
        )
    if clean_kind == "standard" and launch_monitors != 1:
        raise ValidationError(
            "golf_standard_one_monitor", "a standard golf simulator bay carries one launch monitor"
        )
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(auto_tee, "auto_tee")
    if auto_tee and clean_kind == "standard":
        raise ValidationError(
            "golf_auto_tee_needs_premium",
            "only a premium or tour golf simulator bay has an auto-tee",
        )
    _VENUE.require_flag(putting_green, "putting_green")
    if putting_green and clean_kind != "tour":
        raise ValidationError(
            "golf_putting_green_needs_tour", "only a tour golf simulator bay has a putting green"
        )
    _VENUE.require_inventory(left_handed_sets, capacity, "left_handed_sets")
    _VENUE.require_inventory(right_handed_sets, capacity, "right_handed_sets")
    _VENUE.require_inventory(shoe_pairs, capacity, "shoe_pairs")
    _VENUE.require_range(ball_packs_available, 0, MAX_BALL_PACKS, "ball_packs_available")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("screen_width_cm", screen_width_cm, "checked"),
            ("launch_monitors", launch_monitors, "checked"),
            ("spectator_seats", spectator_seats, "checked"),
            ("auto_tee", 1 if auto_tee else 0, "checked"),
            ("putting_green", 1 if putting_green else 0, "checked"),
            ("left_handed_sets", left_handed_sets, "checked"),
            ("right_handed_sets", right_handed_sets, "checked"),
            ("shoe_pairs", shoe_pairs, "checked"),
            ("ball_packs_available", ball_packs_available, "checked"),
            ("club_cents", club_cents, "non_negative"),
            ("shoe_cents", shoe_cents, "non_negative"),
            ("ball_pack_cents", ball_pack_cents, "non_negative"),
        ),
    )


get_bay, list_bays, set_bay_status = _VENUE.venue_methods()


def book_bay(
    conn: sqlite3.Connection,
    actor: str,
    *,
    bay_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    golfers: int,
    format: str = "stroke-play",
    purpose: str = "round",
    level: str = "all-levels",
    coach: str = "",
    holes: int = 18,
    tee: str = "regular",
    slope_rating: int = 113,
    youngest_age: int = 0,
    left_handed_golfers: int = 0,
    left_club_sets_used: int = 0,
    right_club_sets_used: int = 0,
    shoes_used: int = 0,
    ball_packs_used: int = 1,
    auto_tee_used: bool = False,
    putting_green_used: bool = False,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_tee = validate.require_choice(tee, "tee", TEES)
    clean_coach = validate.require_optional_name(coach, "invalid_golf_coach", "coach")
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "golf_coaching_needs_coach", "a golf coaching session must name its coach"
        )
    _VENUE.require_advanced_instructor(
        "golf", clean_coach, needed=clean_level == "advanced" and clean_purpose == "coaching"
    )
    validate.require_whole_number(golfers, "invalid_golf_golfers", "golfers must be a whole number")
    if golfers < 1:
        raise ValidationError(
            "invalid_golf_golfers", f"a golf booking is at least 1 golfer, not {golfers}"
        )
    if clean_format in ("scramble", "best-ball") and golfers < 2:
        raise ValidationError(
            "golf_team_format_needs_team",
            f"golf {clean_format} is a team format of at least 2 golfers",
        )
    if clean_format == "match-play" and golfers not in (2, 4):
        raise ValidationError(
            "invalid_golf_golfers", f"golf match play is 2 or 4 golfers, not {golfers}"
        )
    _VENUE.require_range(holes, 0, 18, "holes")
    if holes not in (0, 9, 18):
        raise ValidationError(
            "invalid_golf_holes", f"a golf booking plays 0, 9 or 18 holes, not {holes}"
        )
    if clean_purpose in ("round", "competition") and holes == 0:
        raise ValidationError(
            "golf_round_needs_holes", f"a golf {clean_purpose} declares 9 or 18 holes"
        )
    if clean_purpose == "practice" and holes != 0:
        raise ValidationError("golf_practice_no_holes", "golf practice declares no holes")
    if clean_purpose == "coaching" and holes == 18:
        raise ValidationError(
            "golf_coaching_no_full_round", "a golf coaching session plays at most 9 holes"
        )
    if clean_purpose in ("round", "competition"):
        low, high = SLOPE_RATING
        _VENUE.require_range(slope_rating, low, high, "slope_rating")
    elif slope_rating != 0:
        raise ValidationError(
            "invalid_golf_slope_rating", f"golf {clean_purpose} declares no slope rating"
        )
    if clean_level == "beginner" and clean_tee == "championship":
        raise ValidationError(
            "golf_beginner_championship_tee",
            "beginner golfers do not play from the championship tee",
        )
    if clean_level == "beginner" and slope_rating > BEGINNER_MAX_SLOPE:
        raise ValidationError(
            "golf_beginner_slope_too_steep",
            f"a slope rating of {slope_rating} is over the beginner limit of {BEGINNER_MAX_SLOPE}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if 0 < youngest_age < 6:
        raise ValidationError("golf_too_young", "nobody under six plays the golf simulator")
    if 0 < youngest_age < 12 and not clean_coach:
        raise ValidationError(
            "golf_junior_needs_coach", "golfers under twelve play under a named coach"
        )
    venue_common.require_used("golf", "golfers", left_handed_golfers, golfers, "left_handed")
    venue_common.require_used(
        "golf", "left-handed golfers", left_club_sets_used, left_handed_golfers, "left_club_sets"
    )
    venue_common.require_used(
        "golf",
        "right-handed golfers",
        right_club_sets_used,
        golfers - left_handed_golfers,
        "right_club_sets",
    )
    venue_common.require_used("golf", "golfers", shoes_used, golfers, "shoes")
    _VENUE.require_range(ball_packs_used, 1, MAX_BALL_PACKS, "ball_packs_used")
    _VENUE.require_flag(auto_tee_used, "auto_tee_used")
    _VENUE.require_flag(putting_green_used, "putting_green_used")
    _VENUE.parse_booking_window(starts_at, ends_at)
    if holes:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < HOLE_MINIMUMS[holes]:
            minutes = int(HOLE_MINIMUMS[holes].total_seconds() // 60)
            raise ValidationError(
                "golf_holes_too_short",
                f"{holes} holes of simulator golf need at least {minutes} minutes",
            )
    with store.write_transaction(conn):
        bay = _VENUE.fetch_bookable(conn, bay_id, customer_id, golfers, "golfers")
        if auto_tee_used and not bay["auto_tee"]:
            raise ValidationError(
                "golf_bay_has_no_auto_tee", f"golf simulator bay {bay['code']} has no auto-tee"
            )
        if putting_green_used and not bay["putting_green"]:
            raise ValidationError(
                "golf_bay_has_no_putting_green",
                f"golf simulator bay {bay['code']} has no putting green",
            )
        _VENUE.require_held(
            bay,
            ("left_club_sets", "left-handed club sets", left_club_sets_used, "left_handed_sets"),
            (
                "right_club_sets",
                "right-handed club sets",
                right_club_sets_used,
                "right_handed_sets",
            ),
            ("shoes", "shoes", shoes_used, "shoe_pairs"),
            ("ball_packs", "ball packs", ball_packs_used, "ball_packs_available"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            bay,
            venue_common.BookingShell(bay_id, customer_id, starts_at, ends_at, golfers),
            extra=(
                ("format", clean_format),
                ("purpose", clean_purpose),
                ("level", clean_level),
                ("coach", clean_coach),
                ("holes", holes),
                ("tee", clean_tee),
                ("slope_rating", slope_rating),
                ("youngest_age", youngest_age),
                ("left_handed_golfers", left_handed_golfers),
                ("left_club_sets_used", left_club_sets_used),
                ("right_club_sets_used", right_club_sets_used),
                ("shoes_used", shoes_used),
                ("ball_packs_used", ball_packs_used),
                ("auto_tee_used", 1 if auto_tee_used else 0),
                ("putting_green_used", 1 if putting_green_used else 0),
                # Both club lines share one price column; supply it
                # once so the snapshot does not add it twice.
                ("club_cents", store.as_int(bay["club_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def golf_sim_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "bays": _VENUE.venue_count(conn),
            "bays_by_kind": _VENUE.venues_by(conn, "kind", BAY_KINDS),
            "auto_tee_bays": _VENUE.venues_flagged(conn, "auto_tee"),
            "putting_green_bays": _VENUE.venues_flagged(conn, "putting_green"),
            **_VENUE.venue_sums(
                conn,
                ("launch_monitors", "launch_monitors"),
                ("spectator_seats", "spectator_seats"),
                ("left_handed_sets", "left_handed_sets"),
                ("right_handed_sets", "right_handed_sets"),
                ("shoe_pairs", "shoe_pairs"),
                ("ball_packs_available", "ball_packs_available"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("golfers", "guests"),
                ("holes", "holes"),
                ("left_handed_golfers", "left_handed_golfers"),
                ("left_club_sets_used", "left_club_sets_used"),
                ("right_club_sets_used", "right_club_sets_used"),
                ("shoes_used", "shoes_used"),
                ("ball_packs_used", "ball_packs_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_purpose": _VENUE.bookings_by(conn, "purpose", PURPOSES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
            "bookings_by_tee": _VENUE.bookings_by(conn, "tee", TEES),
        },
    )
