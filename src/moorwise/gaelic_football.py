"""Marina Gaelic football pitch bookings.

A pitch is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours. Pitches are marked full, reduced or training and held to the pitch actually
built: a full pitch is the senior rectangle, a reduced pitch the smaller club rectangle,
a training pitch the short rectangle that may carry a single H-shaped goal, and the
surface is grass, hybrid or artificial. A booking declares its format (15-a-side at
least thirty players on a full pitch, 13-a-side at least twenty-six on a full or reduced
pitch, 11-a-side and 7-a-side anywhere the party fits), purpose, division, level, ball
size, halves, extra time, advanced-mark and sin-bin use and the balls, bibs, gloves,
mouthguards and boots it will hire. Coaching and advanced play name their coach, a match
names its referee, a tournament also names a distinct linesman, is not beginner play,
fields a full or 13-a-side game and needs a scoreboard and goal nets, and the window
must hold the game clock plus breaks. Nobody under six plays, juniors use the ball sized
for them and the women's game the size-4 ball, every competitive player wears a
mouthguard, the advanced mark is senior competitive play, a sin bin is timed by a named
timekeeper, an unlit pitch closes at 19:00, and equipment beyond the players or the
pitch's inventory is refused whole. Rates and hire prices are snapshotted at booking;
the deposit is held outside the invoice and settled explicitly. Shared venue mechanics
live in ``venue_common``; this module carries the gates.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

PITCH_KINDS = ("full", "reduced", "training")
SURFACES = ("grass", "hybrid", "artificial")
FORMATS = ("15-a-side", "13-a-side", "11-a-side", "7-a-side")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
BALL_SIZES = ("size-3", "size-4", "size-5")
MAX_PLAYERS, MAX_SPECTATOR_SEATS, MAX_BALLS, MAX_BALLS_USED = 44, 3000, 24, 12
MAX_CHANGING_ROOMS, MAX_DUGOUTS = 8, 4
# Full 130-145 m by 80-90 m, reduced 100-129 m by 65-79 m, training
# 70-99 m by 45-64 m: the lengths and widths never overlap.
LENGTH_CM = {"full": (13000, 14500), "reduced": (10000, 12900), "training": (7000, 9900)}
WIDTH_CM = {"full": (8000, 9000), "reduced": (6500, 7900), "training": (4500, 6400)}
CAPACITY = {"full": (30, 44), "reduced": (22, 36), "training": (14, 28)}
MAX_WIND_KNOTS = 25
MINIMUM_AGE, YOUTH_BALL_AGE, SENIOR_BALL_AGE = 6, 12, 16
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)
MINIMUM_PLAYERS = {"15-a-side": 30, "13-a-side": 26, "11-a-side": 22, "7-a-side": 14}
FORMAT_KINDS = {
    "15-a-side": {"full"},
    "13-a-side": {"full", "reduced"},
    "11-a-side": {"full", "reduced", "training"},
    "7-a-side": {"full", "reduced", "training"},
}
HALF_MINUTES = {
    "15-a-side": {30, 35},
    "13-a-side": {25, 30},
    "11-a-side": {20, 25},
    "7-a-side": {10, 15},
}

_VENUE = venue_bookings.bind_venue(
    "gaelic_football",
    "pitch",
    5,
    venue_table="gaelic_football_pitches",
    label="gaelic football pitch",
    priced_lines=(
        ("Ball hire", "balls_used", "ball_cents"),
        ("Bib hire", "bibs_used", "bib_cents"),
        ("Glove hire", "gloves_used", "glove_cents"),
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
    goals: int = 2,
    changing_rooms: int = 0,
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    goal_nets: bool = False,
    dugouts: int = 0,
    balls_available: int = 0,
    bib_sets: int = 0,
    glove_sets: int = 0,
    mouthguards: int = 0,
    boot_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    bib_cents: int = 0,
    glove_cents: int = 0,
    mouthguard_cents: int = 0,
    boot_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", PITCH_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "length_cm", length_cm, LENGTH_CM)
    _VENUE.require_kind_range(clean_kind, "width_cm", width_cm, WIDTH_CM)
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_kind in {"full", "reduced"} and goals != 2:
        raise ValidationError(
            "invalid_gaelic_football_goals",
            f"a {clean_kind} gaelic football pitch carries 2 goals, not {goals}",
        )
    _VENUE.require_range(changing_rooms, 0, MAX_CHANGING_ROOMS, "changing_rooms")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(scoreboard=scoreboard, goal_nets=goal_nets)
    _VENUE.require_range(dugouts, 0, MAX_DUGOUTS, "dugouts")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    _VENUE.require_inventories(
        capacity,
        bib_sets=bib_sets,
        glove_sets=glove_sets,
        mouthguards=mouthguards,
        boot_pairs=boot_pairs,
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "ball_cents": ball_cents,
            "bib_cents": bib_cents,
            "glove_cents": glove_cents,
            "mouthguard_cents": mouthguard_cents,
            "boot_cents": boot_cents,
        },
        kind=clean_kind,
        surface=clean_surface,
        length_cm=length_cm,
        width_cm=width_cm,
        goals=goals,
        changing_rooms=changing_rooms,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        goal_nets=goal_nets,
        dugouts=dugouts,
        balls_available=balls_available,
        bib_sets=bib_sets,
        glove_sets=glove_sets,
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
    format: str = "15-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    linesman: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    ball_size: str = "size-5",
    halves: int = 2,
    half_minutes: int = 30,
    extra_time_minutes: int = 0,
    advanced_mark: bool = False,
    sin_bin: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    bibs_used: int = 0,
    gloves_used: int = 0,
    mouthguards_used: int = 0,
    boots_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_ball = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
        ball_size=(ball_size, BALL_SIZES),
    )
    clean_coach, clean_referee, clean_linesman, clean_timekeeper = _VENUE.optional_names(
        coach=coach, referee=referee, linesman=linesman, timekeeper=timekeeper
    )
    _VENUE.require_flags(advanced_mark=advanced_mark, sin_bin=sin_bin)
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_official(clean_purpose, clean_referee, "referee")
    _VENUE.require_official(clean_purpose, clean_linesman, "linesman", ("tournament",))
    _VENUE.require_distinct_officials(clean_linesman, clean_referee, "linesman", "referee")
    _VENUE.require_tournament_level(clean_purpose, clean_level, code="tournament_not_beginner")
    if clean_purpose == "tournament" and clean_format not in {"15-a-side", "13-a-side"}:
        raise ValidationError(
            "gaelic_football_tournament_format",
            f"a gaelic football tournament is 15-a-side or 13-a-side, not {clean_format}",
        )
    if advanced_mark and (
        clean_format != "15-a-side" or clean_purpose not in {"match", "tournament"}
    ):
        raise ValidationError(
            "gaelic_football_advanced_mark_senior",
            "the advanced mark is senior 15-a-side competitive play",
        )
    if advanced_mark and clean_level == "beginner":
        raise ValidationError(
            "gaelic_football_beginner_no_advanced_mark",
            "beginners play without the advanced mark",
        )
    if sin_bin and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "gaelic_football_sin_bin_competitive",
            "a sin bin times competitive play; practice has no black card",
        )
    if sin_bin and not clean_timekeeper:
        raise ValidationError(
            "gaelic_football_sin_bin_needs_timekeeper",
            "a sin bin is timed; name the timekeeper",
        )
    _VENUE.require_players(
        players, clean_format, minimum=MINIMUM_PLAYERS[clean_format], maximum=MAX_PLAYERS
    )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE, code="player_too_young")
    if youngest_age and youngest_age < YOUTH_BALL_AGE and clean_ball != "size-3":
        raise ValidationError(
            "gaelic_football_junior_needs_size_3_ball",
            f"the youngest player is {youngest_age}; under-{YOUTH_BALL_AGE} "
            "play uses a size-3 ball",
        )
    if youngest_age and YOUTH_BALL_AGE <= youngest_age < SENIOR_BALL_AGE and clean_ball != "size-4":
        raise ValidationError(
            "gaelic_football_youth_needs_size_4_ball",
            f"the youngest player is {youngest_age}; play under "
            f"{SENIOR_BALL_AGE} uses a size-4 ball",
        )
    if clean_division == "women" and clean_ball != "size-4":
        raise ValidationError(
            "gaelic_football_women_needs_size_4_ball",
            "the women's game uses a size-4 ball",
        )
    if clean_division != "women" and youngest_age >= SENIOR_BALL_AGE and clean_ball != "size-5":
        raise ValidationError(
            "gaelic_football_senior_needs_size_5_ball",
            f"the youngest player is {youngest_age}; play from "
            f"{SENIOR_BALL_AGE} uses a size-5 ball",
        )
    _VENUE.require_junior_coach(
        youngest_age, 14, clean_coach, clean_purpose, ("match", "tournament")
    )
    _VENUE.require_range(halves, 1, 4, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_gaelic_football_halves",
            f"a gaelic football {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 10, 35, "half_minutes")
    if half_minutes not in HALF_MINUTES[clean_format]:
        allowed = ", ".join(str(value) for value in sorted(HALF_MINUTES[clean_format]))
        raise ValidationError(
            "invalid_gaelic_football_half_minutes",
            f"a gaelic football {clean_format} half is {allowed} minutes, not {half_minutes}",
        )
    if youngest_age and youngest_age < 14 and half_minutes > 25:
        raise ValidationError(
            "gaelic_football_junior_half_too_long",
            f"the youngest player is {youngest_age}; under-14 halves "
            f"run at most 25 minutes, not {half_minutes}",
        )
    if youngest_age and youngest_age < 12 and half_minutes > 20:
        raise ValidationError(
            "gaelic_football_youth_half_too_long",
            f"the youngest player is {youngest_age}; under-12 halves "
            f"run at most 20 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 20, "extra_time_minutes")
    if extra_time_minutes not in {0, 10, 20}:
        raise ValidationError(
            "invalid_gaelic_football_extra_time_minutes",
            f"gaelic football extra time is 0, 10 or 20 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "gaelic_football_extra_time_tournament",
            "extra time settles a tournament game, not a match or practice",
        )
    _VENUE.require_range(goals_used, 0, 2, "goals_used")
    if clean_purpose in {"match", "tournament"} and goals_used != 2:
        raise ValidationError(
            "invalid_gaelic_football_goals_used",
            f"a gaelic football {clean_purpose} uses 2 goals, not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    _VENUE.require_used(
        players,
        "players",
        bibs=bibs_used,
        gloves=gloves_used,
        mouthguards=mouthguards_used,
        boots=boots_used,
    )
    if clean_purpose in {"match", "tournament"} and mouthguards_used != players:
        raise ValidationError(
            "gaelic_football_mouthguards_for_all",
            f"every competitive player wears a mouthguard: {players} "
            f"players, not {mouthguards_used} mouthguards",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute gaelic football",
    )
    with store.write_transaction(conn):
        pitch = _VENUE.fetch_bookable(conn, pitch_id, customer_id, players, "players")
        if pitch["kind"] not in FORMAT_KINDS[clean_format]:
            raise ValidationError(
                "gaelic_football_format_not_on_pitch",
                f"pitch {pitch['code']} is a {pitch['kind']} pitch; "
                f"{clean_format} is not played on it",
            )
        if goals_used > store.as_int(pitch["goals"]):
            raise ValidationError(
                "gaelic_football_goals_exceed_pitch",
                f"{goals_used} goals for gaelic football pitch {pitch['code']} "
                f"with {pitch['goals']}",
            )
        _VENUE.require_fitting(pitch, clean_purpose, "goal_nets")
        _VENUE.require_fitting(pitch, clean_purpose, "scoreboard", ("tournament",))
        _VENUE.require_wind(pitch, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(pitch, starts_at, ends_at)
        _VENUE.require_held(
            pitch,
            balls=(balls_used, "balls_available"),
            bibs=(bibs_used, "bib_sets"),
            gloves=(gloves_used, "glove_sets"),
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
            linesman=clean_linesman,
            timekeeper=clean_timekeeper,
            youngest_age=youngest_age,
            ball_size=clean_ball,
            halves=halves,
            half_minutes=half_minutes,
            extra_time_minutes=extra_time_minutes,
            advanced_mark=advanced_mark,
            sin_bin=sin_bin,
            goals_used=goals_used,
            wind_knots=wind_knots,
            balls_used=balls_used,
            bibs_used=bibs_used,
            gloves_used=gloves_used,
            mouthguards_used=mouthguards_used,
            boots_used=boots_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def gaelic_football_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="pitches",
        venue_by={"kind": PITCH_KINDS, "surface": SURFACES},
        flagged={
            "floodlit_pitches": "floodlit",
            "scoreboard_pitches": "scoreboard",
            "goal_net_pitches": "goal_nets",
        },
        venue_sums=(
            "goals",
            "changing_rooms",
            "spectator_seats",
            "dugouts",
            "balls_available",
            "bib_sets",
            "glove_sets",
            "mouthguards",
            "boot_pairs",
        ),
        booking_sums=(
            ("players", "guests"),
            "balls_used",
            "bibs_used",
            "gloves_used",
            "mouthguards_used",
            "boots_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "ball_size": BALL_SIZES,
        },
    )
