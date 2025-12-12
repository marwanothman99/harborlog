"""Marina softball diamond bookings.

A diamond is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Diamonds are built for slow-pitch, fast-pitch or youth play,
and the kind is held to the diamond actually built: base and
fence distances sit in non-overlapping ranges per kind, so a
youth diamond cannot be recorded with a slow-pitch fence.
A booking declares its format -- ten-a-side fields twenty
players on a slow-pitch diamond, nine-a-side eighteen on a
fast-pitch or youth diamond, batting practice a smaller party
on any diamond -- its purpose, division, innings and ball
size, and the bats, gloves, helmets and balls it will hire.
Coaching names its coach, a match names its umpire, a
tournament names its umpire and scorekeeper and is not
beginner play, and a competitive game needs a backstop, two
dugouts and a window that holds its innings plus breaks.
The 11-inch ball is the youth ball and the 12-inch the adult
ball, held to both the diamond and the youngest player.
Outdoors the wind is declared and play stops above the
limit, an unlit diamond closes at dusk, and equipment beyond
the players, or beyond the diamond's inventory, is refused
whole rather than trimmed.

The hourly rate, deposit and per-bat, per-glove, per-helmet
and per-ball hire prices are snapshotted at booking time;
the deposit is held outside the invoice and settled
explicitly, returned or forfeited, never netted against the
bill. The shared venue mechanics live in ``venue_common``;
this module carries the softball names, codes, the
diamond-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

DIAMOND_KINDS = ("slow-pitch", "fast-pitch", "youth")
SURFACES = ("grass", "turf", "clay")
FORMATS = ("ten-a-side", "nine-a-side", "batting-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
BALL_SIZES = ("11-inch", "12-inch")
MAX_SPECTATOR_SEATS = 1000
MAX_BALLS = 36
# Capacity, base distance and fence distance per kind, in
# non-overlapping ranges: a youth diamond is the smallest,
# slow-pitch the largest, fast-pitch between them.
CAPACITY = {"youth": (12, 24), "fast-pitch": (18, 30), "slow-pitch": (20, 36)}
BASE_DISTANCE_M = {"youth": (15, 17), "fast-pitch": (18, 19), "slow-pitch": (20, 22)}
FENCE_DISTANCE_M = {"youth": (40, 55), "fast-pitch": (56, 70), "slow-pitch": (71, 90)}
MINIMUM_PLAYERS = {"ten-a-side": 20, "nine-a-side": 18, "batting-practice": 2}
# Ten fielders is the slow-pitch game; nine is fast-pitch and
# youth. Batting practice fields nobody, so any diamond hosts it.
FORMAT_KINDS = {
    "ten-a-side": ("slow-pitch",),
    "nine-a-side": ("fast-pitch", "youth"),
    "batting-practice": DIAMOND_KINDS,
}
# A batted ball carries in a harbour wind, but past this
# declared wind fly balls will not stay fair and play stops;
# an unlit diamond closes at dusk.
MAX_WIND_KNOTS = 25
# Nobody under eight plays here, juniors under twelve play
# under a named coach with the 11-inch ball, and from twelve
# the 12-inch ball is used; zero declares no youngest player.
MINIMUM_AGE = 8
JUNIOR_AGE = 12
# A competitive game runs five or seven innings at a quarter
# hour an inning, plus breaks between them; a tournament
# allows longer changeovers than a match.
INNINGS = (5, 7)
INNING_MINUTES = 15
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=15), timedelta(minutes=25)


_VENUE = venue_bookings.bind_venue(
    "softball",
    "diamond",
    4,
    priced_lines=(
        ("Bat hire", "bats_used", "bat_cents"),
        ("Glove hire", "gloves_used", "glove_cents"),
        ("Helmet hire", "helmets_used", "helmet_cents"),
        ("Balls", "balls_used", "ball_cents"),
    ),
    kinds=DIAMOND_KINDS,
)


def create_diamond(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    base_distance_m: int,
    fence_distance_m: int,
    surface: str = "grass",
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    backstop: bool = False,
    dugouts: int = 2,
    bat_sets: int = 0,
    glove_pairs: int = 0,
    helmet_sets: int = 0,
    balls_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    bat_cents: int = 0,
    glove_cents: int = 0,
    helmet_cents: int = 0,
    ball_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", DIAMOND_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    low, high = CAPACITY[clean_kind]
    _VENUE.require_range(capacity, low, high, "capacity")
    low, high = BASE_DISTANCE_M[clean_kind]
    _VENUE.require_range(base_distance_m, low, high, "base_distance_m")
    low, high = FENCE_DISTANCE_M[clean_kind]
    _VENUE.require_range(fence_distance_m, low, high, "fence_distance_m")
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flag(floodlit, "floodlit")
    _VENUE.require_flag(scoreboard, "scoreboard")
    _VENUE.require_flag(backstop, "backstop")
    _VENUE.require_range(dugouts, 0, 2, "dugouts")
    _VENUE.require_inventory(bat_sets, capacity, "bat_sets", noun="bat sets")
    _VENUE.require_inventory(glove_pairs, capacity, "glove_pairs", noun="glove pairs")
    _VENUE.require_inventory(helmet_sets, capacity, "helmet_sets", noun="helmet sets")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "bat_cents": bat_cents,
            "glove_cents": glove_cents,
            "helmet_cents": helmet_cents,
            "ball_cents": ball_cents,
        },
        kind=clean_kind,
        surface=clean_surface,
        base_distance_m=base_distance_m,
        fence_distance_m=fence_distance_m,
        spectator_seats=spectator_seats,
        floodlit=1 if floodlit else 0,
        scoreboard=1 if scoreboard else 0,
        backstop=1 if backstop else 0,
        dugouts=dugouts,
        bat_sets=bat_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
        balls_available=balls_available,
    )


get_diamond, list_diamonds, set_diamond_status = _VENUE.venues()


def book_diamond(
    conn: sqlite3.Connection,
    actor: str,
    *,
    diamond_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "ten-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    scorekeeper: str = "",
    innings: int = 7,
    youngest_age: int = 0,
    ball_size: str = "12-inch",
    wind_knots: int = 0,
    bats_used: int = 0,
    gloves_used: int = 0,
    helmets_used: int = 0,
    balls_used: int = 1,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    clean_division = validate.require_choice(division, "division", DIVISIONS)
    clean_level = validate.require_choice(level, "level", venue_common.LEVELS)
    clean_ball = validate.require_choice(ball_size, "ball_size", BALL_SIZES)
    clean_coach = _VENUE.optional_name(coach, "coach")
    clean_umpire = _VENUE.optional_name(umpire, "umpire")
    clean_scorekeeper = _VENUE.optional_name(scorekeeper, "scorekeeper")
    if clean_format == "batting-practice" and clean_purpose in ("match", "tournament"):
        raise ValidationError(
            "softball_batting_practice_not_competitive",
            "batting practice is not a match or a tournament",
        )
    if clean_purpose == "coaching" and not clean_coach:
        raise ValidationError(
            "softball_coaching_needs_coach",
            "a softball coaching session must name its coach",
        )
    _VENUE.require_advanced_instructor("softball", clean_coach, needed=clean_level == "advanced")
    if clean_purpose in ("match", "tournament") and not clean_umpire:
        raise ValidationError(
            "softball_match_needs_umpire",
            "a softball match or tournament must name its umpire",
        )
    if clean_purpose == "tournament" and not clean_scorekeeper:
        raise ValidationError(
            "softball_tournament_needs_scorekeeper",
            "a softball tournament must name its scorekeeper",
        )
    if clean_scorekeeper and clean_scorekeeper == clean_umpire:
        raise ValidationError(
            "softball_scorekeeper_is_umpire",
            "the scorekeeper and the umpire are different people",
        )
    if clean_purpose == "tournament" and clean_level == "beginner":
        raise ValidationError(
            "softball_beginner_tournament",
            "a softball tournament is not beginner play",
        )
    _VENUE.require_range(innings, 5, 7, "innings")
    if innings not in INNINGS:
        raise ValidationError(
            "invalid_softball_innings",
            f"a softball game runs 5 or 7 innings, not {innings}",
        )
    validate.require_whole_number(
        players, "invalid_softball_players", "players must be a whole number"
    )
    minimum = MINIMUM_PLAYERS[clean_format]
    if players < minimum:
        raise ValidationError(
            "invalid_softball_players",
            f"softball {clean_format} fields at least {minimum} players, not {players}",
        )
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    if 0 < youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "softball_too_young", f"nobody under {MINIMUM_AGE} plays softball here"
        )
    if 0 < youngest_age < JUNIOR_AGE and not clean_coach:
        raise ValidationError(
            "softball_junior_needs_coach",
            f"juniors under {JUNIOR_AGE} play under a named coach",
        )
    if clean_division == "junior" and not MINIMUM_AGE <= youngest_age < 18:
        raise ValidationError(
            "softball_junior_division_age",
            "the junior division declares a youngest player aged 8 to 17",
        )
    if 0 < youngest_age < JUNIOR_AGE and clean_ball != "11-inch":
        raise ValidationError(
            "softball_junior_ball_size",
            f"juniors under {JUNIOR_AGE} play with the 11-inch ball, not {clean_ball}",
        )
    if youngest_age >= JUNIOR_AGE and clean_ball != "12-inch":
        raise ValidationError(
            "softball_adult_ball_size",
            f"players from {JUNIOR_AGE} play with the 12-inch ball, not {clean_ball}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    if clean_purpose in ("match", "tournament") and balls_used < 3:
        raise ValidationError(
            "softball_match_needs_balls",
            "a softball match or tournament keeps at least 3 balls in play",
        )
    if clean_purpose in ("match", "tournament") and helmets_used < 2:
        raise ValidationError(
            "softball_match_needs_helmets",
            "a softball match or tournament hires at least 2 batting helmets",
        )
    _VENUE.require_used(
        players, "players", bats=bats_used, gloves=gloves_used, helmets=helmets_used
    )
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in ("match", "tournament"):
        breaks = TOURNAMENT_BREAKS if clean_purpose == "tournament" else MATCH_BREAKS
        needed = timedelta(minutes=innings * INNING_MINUTES) + breaks
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < needed:
            raise ValidationError(
                "softball_window_too_short",
                f"a {innings}-inning softball {clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on the diamond",
            )
    with store.write_transaction(conn):
        diamond = _VENUE.fetch_bookable(conn, diamond_id, customer_id, players, "players")
        if diamond["kind"] not in FORMAT_KINDS[clean_format]:
            raise ValidationError(
                "softball_format_diamond_mismatch",
                f"diamond {diamond['code']} is {diamond['kind']}; it does not "
                f"host {clean_format} softball",
            )
        expected_ball = "11-inch" if diamond["kind"] == "youth" else "12-inch"
        if clean_ball != expected_ball:
            raise ValidationError(
                "softball_ball_size_mismatch",
                f"diamond {diamond['code']} is {diamond['kind']}; it plays "
                f"the {expected_ball} ball, not {clean_ball}",
            )
        if clean_division == "mixed" and diamond["kind"] != "slow-pitch":
            raise ValidationError(
                "softball_mixed_needs_slow_pitch",
                "mixed softball is the slow-pitch game",
            )
        if clean_purpose in ("match", "tournament"):
            if not store.as_int(diamond["backstop"]):
                raise ValidationError(
                    "softball_match_needs_backstop",
                    f"diamond {diamond['code']} has no backstop for a competitive game",
                )
            if store.as_int(diamond["dugouts"]) != 2:
                raise ValidationError(
                    "softball_match_needs_dugouts",
                    f"diamond {diamond['code']} needs two dugouts for a competitive game",
                )
        if clean_purpose == "tournament" and not store.as_int(diamond["scoreboard"]):
            raise ValidationError(
                "softball_tournament_needs_scoreboard",
                f"diamond {diamond['code']} has no scoreboard for a tournament",
            )
        _VENUE.require_wind(diamond, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(diamond, starts_at, ends_at)
        _VENUE.require_held(
            diamond,
            bats=(bats_used, "bat_sets"),
            gloves=(gloves_used, "glove_pairs"),
            helmets=(helmets_used, "helmet_sets"),
            balls=(balls_used, "balls_available"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            diamond,
            venue_common.BookingShell(diamond_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            division=clean_division,
            level=clean_level,
            coach=clean_coach,
            umpire=clean_umpire,
            scorekeeper=clean_scorekeeper,
            innings=innings,
            youngest_age=youngest_age,
            ball_size=clean_ball,
            wind_knots=wind_knots,
            bats_used=bats_used,
            gloves_used=gloves_used,
            helmets_used=helmets_used,
            balls_used=balls_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def softball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="diamonds",
        venue_by={"kind": DIAMOND_KINDS, "surface": SURFACES},
        flagged={"floodlit_diamonds": "floodlit", "scoreboard_diamonds": "scoreboard"},
        venue_sums=(
            "spectator_seats",
            "dugouts",
            "bat_sets",
            "glove_pairs",
            "helmet_sets",
            "balls_available",
        ),
        booking_sums=(
            ("players", "guests"),
            "bats_used",
            "gloves_used",
            "helmets_used",
            "balls_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "ball_size": BALL_SIZES,
        },
    )
