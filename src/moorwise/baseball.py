"""Marina baseball diamond bookings.

A diamond is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most five hours, so one game
ending at 20:00 and another starting at 20:00 do not clash.
Diamonds are built for regulation, intermediate or youth
play, and the kind is held to the diamond actually built:
capacity, base, mound and fence distances sit in
non-overlapping ranges per kind, so a youth diamond cannot
be recorded with a regulation mound. A booking declares its
format -- nine-a-side fields eighteen players, batting and
pitching practice smaller parties -- its purpose, division,
innings, bat material and the bats, gloves, helmets, catcher
kits, balls and pitching machines it will hire. Coaching
names its coach, a match names its umpire, a tournament
names its umpire and a distinct base umpire and is not
beginner play, and a competitive game runs the innings its
diamond was built for (six youth, seven intermediate, nine
regulation) in a window that holds them plus breaks, behind
a backstop with two dugouts. Regulation competitive play is
wood-bat only, a designated hitter is an intermediate or
regulation competitive rule, a mercy rule belongs to a
competitive game, juniors declare a pitch limit held to
their age, and a pitching machine is batting-practice
equipment that needs a cage to stand in. Outdoors the wind
is declared and play stops above the limit, an unlit
diamond closes at dusk, and equipment beyond the players,
or beyond the diamond's inventory, is refused whole rather
than trimmed.

The hourly rate, deposit and per-bat, per-glove, per-helmet,
per-catcher-kit, per-ball and per-machine hire prices are
snapshotted at booking time; the deposit is held outside
the invoice and settled explicitly, returned or forfeited,
never netted against the bill. The shared venue mechanics
live in ``venue_common``; this module carries the baseball
names, codes, the diamond-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

DIAMOND_KINDS = ("regulation", "intermediate", "youth")
SURFACES = ("grass", "turf", "clay")
FORMATS = ("nine-a-side", "batting-practice", "pitching-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
BAT_MATERIALS = ("wood", "composite", "aluminium")
MAX_SPECTATOR_SEATS = 2000
MAX_BALLS = 48
MAX_CATCHER_KITS = 4
MAX_MACHINES = 2
# Capacity, base, mound and fence distances per kind, in
# non-overlapping ranges: a youth diamond is the smallest,
# regulation the largest, intermediate between them.
CAPACITY = {"youth": (18, 24), "intermediate": (25, 32), "regulation": (33, 44)}
BASE_DISTANCE_M = {"youth": (18, 19), "intermediate": (21, 23), "regulation": (27, 28)}
MOUND_DISTANCE_M = {"youth": (13, 14), "intermediate": (15, 17), "regulation": (18, 19)}
FENCE_DISTANCE_M = {"youth": (55, 70), "intermediate": (71, 90), "regulation": (91, 125)}
MINIMUM_PLAYERS = {"nine-a-side": 18, "batting-practice": 2, "pitching-practice": 2}
# The innings a competitive game runs on each diamond.
KIND_INNINGS = {"youth": 6, "intermediate": 7, "regulation": 9}
INNINGS = (6, 7, 9)
# A fly ball carries in a harbour wind, but past this
# declared wind balls will not stay fair and play stops;
# an unlit diamond closes at dusk.
MAX_WIND_KNOTS = 25
# Nobody under eight plays here, juniors under thirteen play
# under a named coach, and a junior pitcher declares a pitch
# limit: at most 75 pitches under thirteen, 95 under
# eighteen; zero declares no youngest player or no limit.
MINIMUM_AGE = 8
JUNIOR_AGE = 13
PITCH_LIMITS = ((13, 75), (18, 95))
MAX_PITCH_LIMIT = 120
# A mercy rule ends a lopsided competitive game early; the
# declared run margin is one of these, or zero for none.
MERCY_RULE_RUNS = (0, 8, 10, 12, 15)
# A competitive inning is allowed twenty minutes, plus
# breaks between them; a tournament allows longer
# changeovers than a match.
INNING_MINUTES = 20
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=20), timedelta(minutes=30)


_VENUE = venue_bookings.bind_venue(
    "baseball",
    "diamond",
    5,
    priced_lines=(
        ("Bat hire", "bats_used", "bat_cents"),
        ("Glove hire", "gloves_used", "glove_cents"),
        ("Helmet hire", "helmets_used", "helmet_cents"),
        ("Catcher kit hire", "catcher_kits_used", "catcher_cents"),
        ("Balls", "balls_used", "ball_cents"),
        ("Pitching machine hire", "machines_used", "machine_cents"),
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
    mound_distance_m: int,
    fence_distance_m: int,
    surface: str = "grass",
    spectator_seats: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    backstop: bool = False,
    dugouts: int = 2,
    bullpens: int = 0,
    batting_cages: int = 0,
    bat_sets: int = 0,
    glove_pairs: int = 0,
    helmet_sets: int = 0,
    catcher_kits: int = 0,
    pitching_machines: int = 0,
    balls_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    bat_cents: int = 0,
    glove_cents: int = 0,
    helmet_cents: int = 0,
    catcher_cents: int = 0,
    ball_cents: int = 0,
    machine_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", DIAMOND_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "base_distance_m", base_distance_m, BASE_DISTANCE_M)
    _VENUE.require_kind_range(clean_kind, "mound_distance_m", mound_distance_m, MOUND_DISTANCE_M)
    _VENUE.require_kind_range(clean_kind, "fence_distance_m", fence_distance_m, FENCE_DISTANCE_M)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    _VENUE.require_flags(floodlit=floodlit, scoreboard=scoreboard, backstop=backstop)
    _VENUE.require_ranges(
        dugouts=(dugouts, 0, 2),
        bullpens=(bullpens, 0, 2),
        batting_cages=(batting_cages, 0, 4),
        catcher_kits=(catcher_kits, 0, MAX_CATCHER_KITS),
        pitching_machines=(pitching_machines, 0, MAX_MACHINES),
        balls_available=(balls_available, 0, MAX_BALLS),
    )
    _VENUE.require_inventories(
        capacity, bat_sets=bat_sets, glove_pairs=glove_pairs, helmet_sets=helmet_sets
    )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "bat_cents": bat_cents,
            "glove_cents": glove_cents,
            "helmet_cents": helmet_cents,
            "catcher_cents": catcher_cents,
            "ball_cents": ball_cents,
            "machine_cents": machine_cents,
        },
        kind=clean_kind,
        surface=clean_surface,
        base_distance_m=base_distance_m,
        mound_distance_m=mound_distance_m,
        fence_distance_m=fence_distance_m,
        spectator_seats=spectator_seats,
        floodlit=floodlit,
        scoreboard=scoreboard,
        backstop=backstop,
        dugouts=dugouts,
        bullpens=bullpens,
        batting_cages=batting_cages,
        bat_sets=bat_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
        catcher_kits=catcher_kits,
        pitching_machines=pitching_machines,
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
    format: str = "nine-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    base_umpire: str = "",
    innings: int = 9,
    youngest_age: int = 0,
    pitch_limit: int = 0,
    bat_material: str = "wood",
    designated_hitter: bool = False,
    mercy_rule_runs: int = 0,
    wind_knots: int = 0,
    bats_used: int = 0,
    gloves_used: int = 0,
    helmets_used: int = 0,
    catcher_kits_used: int = 0,
    balls_used: int = 1,
    machines_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_bat = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
        bat_material=(bat_material, BAT_MATERIALS),
    )
    clean_coach, clean_umpire, clean_base_umpire = _VENUE.optional_names(
        coach=coach, umpire=umpire, base_umpire=base_umpire
    )
    competitive = clean_purpose in ("match", "tournament")
    if clean_format != "nine-a-side" and competitive:
        raise ValidationError(
            "baseball_practice_not_competitive",
            f"{clean_format} is not a match or a tournament",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_instructor("baseball", clean_coach, needed=clean_level == "advanced")
    _VENUE.require_official(clean_purpose, clean_umpire, "umpire")
    _VENUE.require_official(clean_purpose, clean_base_umpire, "base_umpire", ("tournament",))
    _VENUE.require_distinct_officials(clean_base_umpire, clean_umpire, "base_umpire", "umpire")
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_range(innings, 6, 9, "innings")
    if innings not in INNINGS:
        raise ValidationError(
            "invalid_baseball_innings",
            f"a baseball game runs 6, 7 or 9 innings, not {innings}",
        )
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE)
    _VENUE.require_junior_coach(youngest_age, JUNIOR_AGE, clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_range(pitch_limit, 0, MAX_PITCH_LIMIT, "pitch_limit")
    for age_cap, limit_cap in PITCH_LIMITS:
        if 0 < youngest_age < age_cap and not 1 <= pitch_limit <= limit_cap:
            raise ValidationError(
                "baseball_pitch_limit",
                f"a pitcher under {age_cap} declares a pitch limit of "
                f"1..{limit_cap}, not {pitch_limit}",
            )
    _VENUE.require_flags(designated_hitter=designated_hitter)
    if designated_hitter and not competitive:
        raise ValidationError(
            "baseball_designated_hitter_not_competitive",
            "a designated hitter is a competitive-game rule",
        )
    _VENUE.require_range(mercy_rule_runs, 0, 15, "mercy_rule_runs")
    if mercy_rule_runs not in MERCY_RULE_RUNS:
        raise ValidationError(
            "invalid_baseball_mercy_rule_runs",
            f"a mercy rule margin is 8, 10, 12 or 15 runs, not {mercy_rule_runs}",
        )
    if mercy_rule_runs and not competitive:
        raise ValidationError(
            "baseball_mercy_rule_not_competitive",
            "a mercy rule belongs to a competitive game",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    if clean_purpose == "match" and balls_used < 6:
        raise ValidationError(
            "baseball_match_needs_balls",
            "a baseball match keeps at least 6 balls in play",
        )
    if clean_purpose == "tournament" and balls_used < 12:
        raise ValidationError(
            "baseball_tournament_needs_balls",
            "a baseball tournament keeps at least 12 balls in play",
        )
    if competitive and helmets_used < 2:
        raise ValidationError(
            "baseball_match_needs_helmets",
            "a competitive baseball game hires at least 2 batting helmets",
        )
    if competitive and catcher_kits_used < 2:
        raise ValidationError(
            "baseball_match_needs_catcher_kits",
            "a competitive baseball game hires at least 2 catcher kits",
        )
    _VENUE.require_range(catcher_kits_used, 0, MAX_CATCHER_KITS, "catcher_kits_used")
    _VENUE.require_range(machines_used, 0, MAX_MACHINES, "machines_used")
    if machines_used and clean_format != "batting-practice":
        raise ValidationError(
            "baseball_machine_needs_batting_practice",
            "a pitching machine is batting-practice equipment",
        )
    _VENUE.require_used(
        players,
        "players",
        bats=bats_used,
        gloves=gloves_used,
        helmets=helmets_used,
        catcher_kits=catcher_kits_used,
    )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        innings * INNING_MINUTES,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{innings}-inning baseball",
    )
    with store.write_transaction(conn):
        diamond = _VENUE.fetch_bookable(conn, diamond_id, customer_id, players, "players")
        kind = str(diamond["kind"])
        if kind == "youth" and clean_division != "junior":
            raise ValidationError(
                "baseball_youth_needs_junior_division",
                f"diamond {diamond['code']} is a youth diamond; " "it hosts the junior division",
            )
        if kind == "regulation" and clean_division == "junior":
            raise ValidationError(
                "baseball_junior_needs_smaller_diamond",
                f"diamond {diamond['code']} is a regulation diamond; "
                "juniors play intermediate or youth",
            )
        if competitive and innings != KIND_INNINGS[kind]:
            raise ValidationError(
                "baseball_innings_diamond_mismatch",
                f"diamond {diamond['code']} is {kind}; a competitive game "
                f"there runs {KIND_INNINGS[kind]} innings, not {innings}",
            )
        if competitive and kind == "regulation" and clean_bat != "wood":
            raise ValidationError(
                "baseball_regulation_needs_wood_bats",
                "regulation competitive baseball is wood-bat only",
            )
        if clean_purpose == "tournament" and kind == "intermediate" and clean_bat == "aluminium":
            raise ValidationError(
                "baseball_tournament_bat_material",
                "an intermediate tournament plays wood or composite bats",
            )
        if designated_hitter and kind == "youth":
            raise ValidationError(
                "baseball_designated_hitter_needs_bigger_diamond",
                "a designated hitter is an intermediate or regulation rule",
            )
        if competitive:
            if not store.as_int(diamond["backstop"]):
                raise ValidationError(
                    "baseball_match_needs_backstop",
                    f"diamond {diamond['code']} has no backstop for a competitive game",
                )
            if store.as_int(diamond["dugouts"]) != 2:
                raise ValidationError(
                    "baseball_match_needs_dugouts",
                    f"diamond {diamond['code']} needs two dugouts for a competitive game",
                )
        if clean_format == "pitching-practice" and not store.as_int(diamond["bullpens"]):
            raise ValidationError(
                "baseball_pitching_practice_needs_bullpen",
                f"diamond {diamond['code']} has no bullpen for pitching practice",
            )
        if clean_purpose == "tournament" and not store.as_int(diamond["bullpens"]):
            raise ValidationError(
                "baseball_tournament_needs_bullpen",
                f"diamond {diamond['code']} has no bullpen for a tournament",
            )
        _VENUE.require_fitting(diamond, clean_purpose, "scoreboard", ("tournament",))
        _VENUE.require_wind(diamond, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(diamond, starts_at, ends_at)
        if machines_used > store.as_int(diamond["batting_cages"]):
            raise ValidationError(
                "baseball_machines_exceed_cages",
                f"diamond {diamond['code']} has {diamond['batting_cages']} "
                "batting cage(s) for the machines hired",
            )
        _VENUE.require_held(
            diamond,
            bats=(bats_used, "bat_sets"),
            gloves=(gloves_used, "glove_pairs"),
            helmets=(helmets_used, "helmet_sets"),
            catcher_kits=(catcher_kits_used, "catcher_kits"),
            balls=(balls_used, "balls_available"),
            machines=(machines_used, "pitching_machines"),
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
            base_umpire=clean_base_umpire,
            innings=innings,
            youngest_age=youngest_age,
            pitch_limit=pitch_limit,
            bat_material=clean_bat,
            designated_hitter=designated_hitter,
            mercy_rule_runs=mercy_rule_runs,
            wind_knots=wind_knots,
            bats_used=bats_used,
            gloves_used=gloves_used,
            helmets_used=helmets_used,
            catcher_kits_used=catcher_kits_used,
            balls_used=balls_used,
            machines_used=machines_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def baseball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="diamonds",
        venue_by={"kind": DIAMOND_KINDS, "surface": SURFACES},
        flagged={
            "floodlit_diamonds": "floodlit",
            "scoreboard_diamonds": "scoreboard",
            "backstop_diamonds": "backstop",
        },
        venue_sums=(
            "spectator_seats",
            "dugouts",
            "bullpens",
            "batting_cages",
            "bat_sets",
            "glove_pairs",
            "helmet_sets",
            "catcher_kits",
            "pitching_machines",
            "balls_available",
        ),
        booking_sums=(
            ("players", "guests"),
            "bats_used",
            "gloves_used",
            "helmets_used",
            "catcher_kits_used",
            "balls_used",
            "machines_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "bat_material": BAT_MATERIALS,
        },
    )
