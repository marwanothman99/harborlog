"""Marina rugby pitch bookings.

A pitch is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours. Pitches are marked for union, league or sevens and held to the pitch actually
built: a union pitch is the full rectangle, a league pitch is narrower, a sevens pitch is
the smaller training rectangle that may carry a single set of posts, and the surface is
grass, hybrid or artificial. A booking declares its format (15s at least thirty players on
a union pitch, 13s at least twenty-six on a league pitch, 10s and 7s on a union or sevens
pitch, touch anywhere with no scrums or lineouts), purpose, division, level, ball size,
halves, scrum and lineout use and the balls, bibs, headguards, mouthguards and boots it
will hire. Coaching and advanced play name their coach, a match names its referee, a
tournament also names a distinct touch judge, is not beginner play and needs a scoreboard
and padded posts, and the window must hold the game clock plus breaks. Nobody under six
plays, juniors use the ball sized for them, contested scrums are never beginner or junior
play, an unlit pitch closes at 19:00, and equipment beyond the players or the pitch's
inventory is refused whole. Rates and hire prices are snapshotted at booking; the deposit
is held outside the invoice and settled explicitly. Shared venue mechanics live in
``venue_common``; this module carries the gates.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

PITCH_KINDS = ("union", "league", "sevens")
SURFACES = ("grass", "hybrid", "artificial")
FORMATS = ("15s", "13s", "10s", "7s", "touch")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
BALL_SIZES = ("size-3", "size-4", "size-5")
SCRUMS = ("contested", "uncontested", "none")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS, MAX_BALLS_USED = 46, 2000, 24, 12
MAX_CHANGING_ROOMS = 8
# Union 94-100 m by 68-70 m, league 88-100 m by 64-67 m, sevens
# 60-80 m by 45-60 m: the widths never overlap.
LENGTH_CM = {"union": (9400, 10000), "league": (8800, 10000), "sevens": (6000, 8000)}
WIDTH_CM = {"union": (6800, 7000), "league": (6400, 6700), "sevens": (4500, 6000)}
CAPACITY = {"union": (30, 46), "league": (26, 40), "sevens": (14, 28)}
MAX_WIND_KNOTS = 30
MINIMUM_AGE, JUNIOR_BALL_AGE, SENIOR_BALL_AGE, CONTESTED_AGE = 6, 10, 15, 13
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)
MINIMUM_PLAYERS = {"15s": 30, "13s": 26, "10s": 20, "7s": 14, "touch": 10}
# A format is played only on a pitch marked for its code.
FORMAT_KINDS = {
    "15s": {"union"},
    "13s": {"league"},
    "10s": {"union", "sevens"},
    "7s": {"union", "sevens"},
    "touch": {"union", "league", "sevens"},
}
HALF_MINUTES = {
    "15s": {30, 35, 40},
    "13s": {30, 35, 40},
    "10s": {10, 15},
    "7s": {7, 10},
    "touch": {15, 20},
}

_VENUE = venue_bookings.bind_venue(
    "rugby",
    "pitch",
    5,
    venue_table="rugby_pitches",
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Headguard hire", "headguards_used", "headguard_cents"),
        ("Mouthguard hire", "mouthguards_used", "mouthguard_cents"),
        ("Boot hire", "boots_used", "boot_cents"),
    ),
    kinds=PITCH_KINDS,
)


def create_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    surface: str = "grass",
    capacity: int,
    length_cm: int,
    width_cm: int,
    posts: int = 2,
    changing_rooms: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    padded_posts: bool = False,
    balls_available: int = 0,
    bib_sets: int = 0,
    headguards: int = 0,
    mouthguards: int = 0,
    boot_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
    headguard_cents: int = 0,
    mouthguard_cents: int = 0,
    boot_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", PITCH_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    low, high = CAPACITY[clean_kind]
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = LENGTH_CM[clean_kind]
    _VENUE.require_range(length_cm, low, high, "length_cm")
    low, high = WIDTH_CM[clean_kind]
    _VENUE.require_range(width_cm, low, high, "width_cm")
    _VENUE.require_range(posts, 1, 2, "posts")
    if clean_kind in {"union", "league"} and posts != 2:
        raise ValidationError(
            "invalid_rugby_posts",
            f"a {clean_kind} rugby pitch carries 2 sets of posts, not {posts}",
        )
    _VENUE.require_range(changing_rooms, 0, MAX_CHANGING_ROOMS, "changing_rooms")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(padded_posts, "padded_posts")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventory(bib_sets, capacity, "bib_sets", noun="bib sets")
    _VENUE.require_inventory(headguards, capacity, "headguards")
    _VENUE.require_inventory(mouthguards, capacity, "mouthguards")
    _VENUE.require_inventory(boot_pairs, capacity, "boot_pairs", noun="boot pairs")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "ball_cents": ball_cents,
            "bib_cents": bib_cents,
            "headguard_cents": headguard_cents,
            "mouthguard_cents": mouthguard_cents,
            "boot_cents": boot_cents,
        },
        kind=clean_kind,
        surface=clean_surface,
        length_cm=length_cm,
        width_cm=width_cm,
        posts=posts,
        changing_rooms=changing_rooms,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        scoreboard=1 if scoreboard else 0,
        padded_posts=1 if padded_posts else 0,
        balls_available=balls_available,
        bib_sets=bib_sets,
        headguards=headguards,
        mouthguards=mouthguards,
        boot_pairs=boot_pairs,
    )


get_pitch, list_pitches, set_pitch_status = _VENUE.venues()


def book_pitch(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pitch_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "15s",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    touch_judge: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    halves: int = 2,
    half_minutes: int = 40,
    scrums: str = "contested",
    lineouts_used: bool = True,
    posts_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    headguards_used: int = 0,
    mouthguards_used: int = 0,
    boots_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_division = validate.require_choice(division, "division", DIVISIONS)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_ball = validate.require_choice(ball_size, "ball_size", BALL_SIZES)
    clean_scrums = validate.require_choice(scrums, "scrums", SCRUMS)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_referee = _VENUE.optional_name(referee, "referee")
    clean_touch_judge = _VENUE.optional_name(touch_judge, "touch_judge")
    _VENUE.require_flag(lineouts_used, "lineouts_used")
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "rugby_coaching_needs_coach",
            "a rugby coaching session must name its coach",
        )
    if clean_level == "advanced" and not clean_coach:
        raise ValidationError(
            "rugby_advanced_needs_coach",
            "an advanced rugby session must name its coach",
        )
    if clean_purpose in {"match", "tournament"} and not clean_referee:
        raise ValidationError(
            "rugby_match_needs_referee",
            f"a rugby {clean_purpose} must name its referee",
        )
    if clean_purpose == "tournament" and not clean_touch_judge:
        raise ValidationError(
            "rugby_tournament_needs_touch_judge",
            "a rugby tournament must name its touch judge",
        )
    if clean_touch_judge and clean_touch_judge == clean_referee:
        raise ValidationError(
            "rugby_touch_judge_is_referee",
            "the touch judge is not the referee; name a second official",
        )
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "rugby_tournament_not_beginner",
            "a rugby tournament is not beginner play",
        )
    if clean_format == "touch" and clean_scrums != "none":
        raise ValidationError(
            "rugby_touch_no_scrums",
            "touch rugby has no scrums; declare scrums none",
        )
    if clean_format == "touch" and lineouts_used:
        raise ValidationError(
            "rugby_touch_no_lineouts",
            "touch rugby has no lineouts",
        )
    if clean_format == "13s" and lineouts_used:
        raise ValidationError(
            "rugby_league_no_lineouts",
            "rugby league has no lineouts",
        )
    if clean_scrums == "contested" and clean_level == "beginner":
        raise ValidationError(
            "rugby_beginner_no_contested_scrums",
            "beginners scrummage uncontested or not at all",
        )
    if clean_scrums == "contested" and not (clean_coach or clean_referee):
        raise ValidationError(
            "rugby_contested_scrums_need_official",
            "contested scrums are supervised; name the coach or referee",
        )
    if lineouts_used and clean_level == "beginner":
        raise ValidationError(
            "rugby_beginner_no_lineouts",
            "beginners do not contest lineouts",
        )
    validate.require_whole_number(
        players, "invalid_rugby_players", "players must be a whole number"
    )
    minimum = MINIMUM_PLAYERS[clean_format]
    if players < minimum or players > MAX_PLAYERS:
        raise ValidationError(
            "invalid_rugby_players",
            f"rugby {clean_format} fields {minimum}..{MAX_PLAYERS} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if clean_division == "junior" and not (MINIMUM_AGE <= youngest_age < 18):
        raise ValidationError(
            "rugby_junior_division_age",
            "the junior division declares a youngest player aged 6..17",
        )
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "rugby_player_too_young",
            f"nobody under {MINIMUM_AGE} plays rugby; the youngest player is {youngest_age}",
        )
    if youngest_age and youngest_age < JUNIOR_BALL_AGE and clean_ball != "size-3":
        raise ValidationError(
            "rugby_junior_needs_size_3_ball",
            f"the youngest player is {youngest_age}; under-{JUNIOR_BALL_AGE} "
            "play uses a size-3 ball",
        )
    if (
        youngest_age
        and JUNIOR_BALL_AGE <= youngest_age < SENIOR_BALL_AGE
        and clean_ball != "size-4"
    ):
        raise ValidationError(
            "rugby_youth_needs_size_4_ball",
            f"the youngest player is {youngest_age}; play under "
            f"{SENIOR_BALL_AGE} uses a size-4 ball",
        )
    if youngest_age >= SENIOR_BALL_AGE and clean_ball != "size-5":
        raise ValidationError(
            "rugby_senior_needs_size_5_ball",
            f"the youngest player is {youngest_age}; play from "
            f"{SENIOR_BALL_AGE} uses a size-5 ball",
        )
    if (
        youngest_age
        and youngest_age < 14
        and clean_purpose in {"match", "tournament"}
        and not clean_coach
    ):
        raise ValidationError(
            "rugby_junior_needs_coach",
            f"the youngest player is {youngest_age}; a junior " f"{clean_purpose} names its coach",
        )
    if clean_scrums == "contested" and youngest_age and youngest_age < CONTESTED_AGE:
        raise ValidationError(
            "rugby_junior_no_contested_scrums",
            f"the youngest player is {youngest_age}; contested scrums " f"start at {CONTESTED_AGE}",
        )
    _VENUE.require_range(halves, 1, 4, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_rugby_halves",
            f"a rugby {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 7, 40, "half_minutes")
    if half_minutes not in HALF_MINUTES[clean_format]:
        allowed = ", ".join(str(value) for value in sorted(HALF_MINUTES[clean_format]))
        raise ValidationError(
            "invalid_rugby_half_minutes",
            f"a rugby {clean_format} half is {allowed} minutes, not {half_minutes}",
        )
    if youngest_age and youngest_age < 16 and half_minutes > 30:
        raise ValidationError(
            "rugby_junior_half_too_long",
            f"the youngest player is {youngest_age}; under-16 halves "
            f"run at most 30 minutes, not {half_minutes}",
        )
    _VENUE.require_range(posts_used, 0, 2, "posts_used")
    if clean_format == "touch" and posts_used:
        raise ValidationError(
            "invalid_rugby_posts_used",
            "touch rugby scores without posts; declare no posts used",
        )
    if clean_format != "touch" and clean_purpose in {"match", "tournament"} and posts_used != 2:
        raise ValidationError(
            "invalid_rugby_posts_used",
            f"a rugby {clean_purpose} uses 2 sets of posts, not {posts_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    _VENUE.require_used(
        players,
        "players",
        bibs=bibs_used,
        headguards=headguards_used,
        mouthguards=mouthguards_used,
        boots=boots_used,
    )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in {"match", "tournament"}:
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        breaks = MATCH_BREAKS if clean_purpose == "match" else TOURNAMENT_BREAKS
        needed = timedelta(minutes=halves * half_minutes) + breaks
        if window < needed:
            raise ValidationError(
                "rugby_window_too_short",
                f"a {halves}x{half_minutes}-minute rugby {clean_purpose} "
                f"needs at least {int(needed.total_seconds() // 60)} minutes on pitch",
            )
    with store.write_transaction(conn):
        pitch = _VENUE.fetch_bookable(conn, pitch_id, customer_id, players, "players")
        if pitch["kind"] not in FORMAT_KINDS[clean_format]:
            raise ValidationError(
                "rugby_format_not_on_pitch",
                f"pitch {pitch['code']} is a {pitch['kind']} pitch; "
                f"{clean_format} is not played on it",
            )
        if posts_used > store.as_int(pitch["posts"]):
            raise ValidationError(
                "rugby_posts_exceed_pitch",
                f"{posts_used} sets of posts for rugby pitch {pitch['code']} "
                f"with {pitch['posts']}",
            )
        if clean_purpose in {"match", "tournament"} and not store.as_int(pitch["scoreboard"]):
            raise ValidationError(
                "rugby_match_needs_scoreboard",
                f"pitch {pitch['code']} has no scoreboard for a {clean_purpose}",
            )
        if clean_purpose in {"match", "tournament"} and not store.as_int(pitch["padded_posts"]):
            raise ValidationError(
                "rugby_match_needs_padded_posts",
                f"pitch {pitch['code']} has no padded posts for a {clean_purpose}",
            )
        _VENUE.require_wind(pitch, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(pitch, starts_at, ends_at)
        _VENUE.require_held(
            pitch,
            balls=(balls_used, "balls_available"),
            bibs=(bibs_used, "bib_sets"),
            headguards=(headguards_used, "headguards"),
            mouthguards=(mouthguards_used, "mouthguards"),
            boots=(boots_used, "boot_pairs"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            pitch,
            venue_common.BookingShell(pitch_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            division=clean_division,
            level=clean_level,
            coach=clean_coach,
            referee=clean_referee,
            touch_judge=clean_touch_judge,
            youngest_age=youngest_age,
            ball_size=clean_ball,
            halves=halves,
            half_minutes=half_minutes,
            scrums=clean_scrums,
            lineouts_used=1 if lineouts_used else 0,
            posts_used=posts_used,
            wind_knots=wind_knots,
            balls_used=balls_used,
            bibs_used=bibs_used,
            headguards_used=headguards_used,
            mouthguards_used=mouthguards_used,
            boots_used=boots_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def rugby_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="pitches",
        venue_by={"kind": PITCH_KINDS, "surface": SURFACES},
        flagged={
            "floodlit_pitches": "floodlit",
            "scoreboard_pitches": "scoreboard",
            "padded_post_pitches": "padded_posts",
        },
        venue_sums=(
            "posts",
            "changing_rooms",
            "spectator_seats",
            "balls_available",
            "bib_sets",
            "headguards",
            "mouthguards",
            "boot_pairs",
        ),
        booking_sums=(
            ("players", "guests"),
            "balls_used",
            "bibs_used",
            "headguards_used",
            "mouthguards_used",
            "boots_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "ball_size": BALL_SIZES,
            "scrums": SCRUMS,
        },
    )
