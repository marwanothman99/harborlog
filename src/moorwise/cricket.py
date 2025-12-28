"""Marina cricket ground bookings.

A ground is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most eight hours. Grounds are a
senior oval, a junior ground or an indoor nets hall, held to
the ground built: boundary and pitch-length ranges do not
overlap per kind, and only the hall records a ceiling and
plays on a synthetic surface. A booking declares its format
(eleven-a-side on the oval, eight-a-side on an oval or junior
ground, six-a-side anywhere, nets practice in the nets),
purpose, division, overs, innings and ball type. Coaching
names its coach, a match its umpire, a tournament two distinct
umpires and a distinct scorer and is not beginner play; a
competitive game needs two stump sets, two sightscreens
outdoors and a window holding its overs at four minutes an
over plus breaks. Tennis is the under-ten ball, synthetic the
under-fourteen ball, leather the older game -- never indoors
or for beginners, and faced in helmets. Wind stops play above
the limit, an unlit ground closes at dusk, and equipment
beyond the players or the ground's inventory is refused whole.
Rates and hire prices snapshot at booking; the deposit is
held outside the invoice and settled explicitly. Shared venue
mechanics live in ``venue_common``.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

GROUND_KINDS = ("oval", "junior", "indoor")
SURFACES = ("grass", "hybrid", "artificial", "synthetic")
FORMATS = ("eleven-a-side", "eight-a-side", "six-a-side", "nets-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
BALL_TYPES = ("leather", "synthetic", "tennis")
MAX_SPECTATOR_SEATS = 2000
MAX_INDOOR_SEATS = 500
MAX_BALLS = 36
MAX_NETS = 6
# Capacity, boundary and pitch length per kind. The boundary
# and pitch-length ranges do not overlap: the oval is the
# largest ground, the indoor hall the smallest.
CAPACITY = {"indoor": (6, 24), "junior": (12, 28), "oval": (22, 40)}
BOUNDARY_M = {"indoor": (10, 34), "junior": (35, 54), "oval": (55, 90)}
PITCH_LENGTH_CM = {"indoor": (1000, 1399), "junior": (1400, 1899), "oval": (1900, 2100)}
MINIMUM_PLAYERS = {
    "eleven-a-side": 22,
    "eight-a-side": 16,
    "six-a-side": 12,
    "nets-practice": 2,
}
# Eleven-a-side is the oval game; eight-a-side needs a junior ground.
FORMAT_KINDS = {
    "eleven-a-side": ("oval",),
    "eight-a-side": ("oval", "junior"),
    "six-a-side": GROUND_KINDS,
    "nets-practice": GROUND_KINDS,
}
# Overs per format: the long game, short games, a nets block.
FORMAT_OVERS = {
    "eleven-a-side": (20, 40, 50),
    "eight-a-side": (10, 20),
    "six-a-side": (10, 20),
    "nets-practice": (10,),
}
OVERS = (10, 20, 40, 50)
# Four minutes an over is the harbour game's over rate, plus
# breaks between innings; a tournament allows a longer
# changeover than a match.
OVER_MINUTES = 4
MATCH_BREAKS, TOURNAMENT_BREAKS = timedelta(minutes=20), timedelta(minutes=30)
# A sightscreen in a harbour wind is a sail, and past this
# declared wind it will not stay put and play stops; an
# unlit ground closes at dusk.
MAX_WIND_KNOTS = 30
# Nobody under six plays here, juniors under twelve play
# under a named coach, under-tens use the tennis ball,
# under-fourteens the synthetic ball and from fourteen the
# leather ball; zero declares no youngest player.
MINIMUM_AGE = 6
JUNIOR_AGE = 12
SYNTHETIC_AGE = 10
LEATHER_AGE = 14


_VENUE = venue_bookings.bind_venue(
    "cricket",
    "ground",
    8,
    priced_lines=(
        ("Bat hire", "bats_used", "bat_cents"),
        ("Pad hire", "pads_used", "pad_cents"),
        ("Glove hire", "gloves_used", "glove_cents"),
        ("Helmet hire", "helmets_used", "helmet_cents"),
        ("Stump hire", "stumps_used", "stump_cents"),
        ("Balls", "balls_used", "ball_cents"),
    ),
    kinds=GROUND_KINDS,
)


def create_ground(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    boundary_m: int,
    pitch_length_cm: int,
    surface: str = "grass",
    ceiling_cm: int = 0,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    pitch_covers: bool = False,
    sightscreens: int = 0,
    nets: int = 0,
    bat_sets: int = 0,
    pad_sets: int = 0,
    glove_pairs: int = 0,
    helmet_sets: int = 0,
    stump_sets: int = 0,
    balls_available: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    bat_cents: int = 0,
    pad_cents: int = 0,
    glove_cents: int = 0,
    helmet_cents: int = 0,
    stump_cents: int = 0,
    ball_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", GROUND_KINDS)
    clean_surface = validate.require_choice(surface, "surface", SURFACES)
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "boundary_m", boundary_m, BOUNDARY_M)
    _VENUE.require_kind_range(clean_kind, "pitch_length_cm", pitch_length_cm, PITCH_LENGTH_CM)
    if clean_kind == "indoor" and clean_surface != "synthetic":
        raise ValidationError(
            "cricket_indoor_surface",
            f"an indoor cricket ground is synthetic, not {clean_surface}",
        )
    if clean_kind != "indoor" and clean_surface == "synthetic":
        raise ValidationError(
            "cricket_outdoor_surface",
            f"a {clean_kind} cricket ground is not synthetic",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, 600, 1500)
    _VENUE.require_range(spectator_seats, 0, MAX_SPECTATOR_SEATS, "spectator_seats")
    if clean_kind == "indoor" and spectator_seats > MAX_INDOOR_SEATS:
        raise ValidationError(
            "cricket_indoor_seats",
            f"an indoor cricket ground seats at most {MAX_INDOOR_SEATS}, " f"not {spectator_seats}",
        )
    _VENUE.require_range(changing_rooms, 0, 8, "changing_rooms")
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(scoreboard=scoreboard, pitch_covers=pitch_covers)
    if pitch_covers and clean_kind == "indoor":
        raise ValidationError(
            "cricket_indoor_pitch_covers",
            "an indoor cricket ground carries no pitch covers",
        )
    _VENUE.require_range(sightscreens, 0, 2, "sightscreens")
    if sightscreens and clean_kind == "indoor":
        raise ValidationError(
            "cricket_indoor_sightscreens",
            "an indoor cricket ground carries no sightscreens",
        )
    _VENUE.require_range(nets, 0, MAX_NETS, "nets")
    if clean_kind == "indoor" and not nets:
        raise ValidationError(
            "cricket_indoor_needs_nets",
            "an indoor cricket ground is a nets hall and carries at least one net",
        )
    _VENUE.require_inventories(
        capacity,
        bat_sets=bat_sets,
        pad_sets=pad_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
    )
    _VENUE.require_range(stump_sets, 0, 4, "stump_sets")
    _VENUE.require_range(balls_available, 0, MAX_BALLS, "balls_available")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        prices={
            "bat_cents": bat_cents,
            "pad_cents": pad_cents,
            "glove_cents": glove_cents,
            "helmet_cents": helmet_cents,
            "stump_cents": stump_cents,
            "ball_cents": ball_cents,
        },
        kind=clean_kind,
        surface=clean_surface,
        boundary_m=boundary_m,
        pitch_length_cm=pitch_length_cm,
        ceiling_cm=ceiling_cm,
        spectator_seats=spectator_seats,
        changing_rooms=changing_rooms,
        floodlit=floodlit,
        scoreboard=scoreboard,
        pitch_covers=pitch_covers,
        sightscreens=sightscreens,
        nets=nets,
        bat_sets=bat_sets,
        pad_sets=pad_sets,
        glove_pairs=glove_pairs,
        helmet_sets=helmet_sets,
        stump_sets=stump_sets,
        balls_available=balls_available,
    )


get_ground, list_grounds, set_ground_status = _VENUE.venues()


def book_ground(
    conn: sqlite3.Connection,
    actor: str,
    *,
    ground_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "eleven-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    umpire: str = "",
    second_umpire: str = "",
    scorer: str = "",
    overs: int = 20,
    innings: int = 2,
    youngest_age: int = 0,
    ball_type: str = "leather",
    wind_knots: int = 0,
    nets_used: int = 0,
    bats_used: int = 0,
    pads_used: int = 0,
    gloves_used: int = 0,
    helmets_used: int = 0,
    stumps_used: int = 0,
    balls_used: int = 1,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_ball = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
        ball_type=(ball_type, BALL_TYPES),
    )
    clean_coach, clean_umpire, clean_second, clean_scorer = _VENUE.optional_names(
        coach=coach, umpire=umpire, second_umpire=second_umpire, scorer=scorer
    )
    competitive = clean_purpose in ("match", "tournament")
    if clean_format == "nets-practice" and competitive:
        raise ValidationError(
            "cricket_nets_not_competitive",
            "nets practice is not a match or a tournament",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_instructor("cricket", clean_coach, needed=clean_level == "advanced")
    _VENUE.require_official(clean_purpose, clean_umpire, "umpire")
    _VENUE.require_official(clean_purpose, clean_second, "second_umpire", ("tournament",))
    _VENUE.require_official(clean_purpose, clean_scorer, "scorer", ("tournament",))
    _VENUE.require_distinct_officials(clean_second, clean_umpire, "second_umpire", "umpire")
    _VENUE.require_distinct_officials(clean_scorer, clean_umpire, "scorer", "umpire")
    _VENUE.require_distinct_officials(clean_scorer, clean_second, "scorer", "second_umpire")
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_range(overs, 10, 50, "overs")
    if overs not in OVERS:
        raise ValidationError(
            "invalid_cricket_overs",
            f"a cricket game runs 10, 20, 40 or 50 overs, not {overs}",
        )
    if overs not in FORMAT_OVERS[clean_format]:
        allowed = " or ".join(str(value) for value in FORMAT_OVERS[clean_format])
        raise ValidationError(
            "cricket_format_overs",
            f"{clean_format} cricket runs {allowed} overs, not {overs}",
        )
    _VENUE.require_range(innings, 1, 2, "innings")
    if competitive and innings != 2:
        raise ValidationError(
            "cricket_competitive_innings",
            "a cricket match or tournament is two innings, one a side",
        )
    if clean_format == "nets-practice" and innings != 1:
        raise ValidationError(
            "cricket_nets_innings",
            "nets practice is one innings of practice",
        )
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_range(youngest_age, 0, 120, "youngest_age")
    _VENUE.require_youngest(youngest_age, MINIMUM_AGE)
    _VENUE.require_junior_coach(youngest_age, JUNIOR_AGE, clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if 0 < youngest_age < SYNTHETIC_AGE and clean_ball != "tennis":
        raise ValidationError(
            "cricket_young_ball_type",
            f"players under {SYNTHETIC_AGE} use the tennis ball, not {clean_ball}",
        )
    if SYNTHETIC_AGE <= youngest_age < LEATHER_AGE and clean_ball != "synthetic":
        raise ValidationError(
            "cricket_junior_ball_type",
            f"players under {LEATHER_AGE} use the synthetic ball, not {clean_ball}",
        )
    if youngest_age >= LEATHER_AGE and clean_ball != "leather":
        raise ValidationError(
            "cricket_adult_ball_type",
            f"players from {LEATHER_AGE} use the leather ball, not {clean_ball}",
        )
    if clean_level == "beginner" and clean_ball == "leather":
        raise ValidationError(
            "cricket_beginner_leather_ball",
            "beginner cricket does not use the leather ball",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(nets_used, 0, MAX_NETS, "nets_used")
    if clean_format == "nets-practice" and not nets_used:
        raise ValidationError(
            "cricket_nets_practice_needs_net",
            "nets practice hires at least one net",
        )
    if competitive and nets_used:
        raise ValidationError(
            "cricket_competitive_nets",
            "a cricket match or tournament is played on the square, not in the nets",
        )
    _VENUE.require_range(stumps_used, 0, 2, "stumps_used")
    if competitive and stumps_used != 2:
        raise ValidationError(
            "cricket_match_needs_stumps",
            "a cricket match or tournament hires both sets of stumps",
        )
    if clean_format == "nets-practice" and stumps_used > 1:
        raise ValidationError(
            "cricket_nets_stumps",
            "nets practice hires at most one set of stumps",
        )
    _VENUE.require_range(balls_used, 1, MAX_BALLS, "balls_used")
    if competitive and balls_used < 2:
        raise ValidationError(
            "cricket_match_needs_balls",
            "a cricket match or tournament keeps at least 2 balls in play",
        )
    if clean_purpose == "tournament" and balls_used < 4:
        raise ValidationError(
            "cricket_tournament_needs_balls",
            "a cricket tournament keeps at least 4 balls in play",
        )
    if clean_ball == "leather" and helmets_used < 2:
        raise ValidationError(
            "cricket_leather_needs_helmets",
            "a leather ball is faced in helmets; hire at least 2",
        )
    if competitive and bats_used < 2:
        raise ValidationError(
            "cricket_match_needs_bats",
            "a cricket match or tournament hires at least 2 bats",
        )
    if competitive and pads_used < 2:
        raise ValidationError(
            "cricket_match_needs_pads",
            "a cricket match or tournament hires at least 2 sets of pads",
        )
    _VENUE.require_used(
        players,
        "players",
        bats=bats_used,
        pads=pads_used,
        gloves=gloves_used,
        helmets=helmets_used,
    )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        innings * overs * OVER_MINUTES,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{overs}-over cricket",
    )
    with store.write_transaction(conn):
        ground = _VENUE.fetch_bookable(conn, ground_id, customer_id, players, "players")
        if ground["kind"] not in FORMAT_KINDS[clean_format]:
            raise ValidationError(
                "cricket_format_ground_mismatch",
                f"ground {ground['code']} is {ground['kind']}; it does not "
                f"host {clean_format} cricket",
            )
        if ground["kind"] == "indoor" and clean_ball == "leather":
            raise ValidationError(
                "cricket_indoor_leather_ball",
                f"ground {ground['code']} is indoors; no leather ball there",
            )
        if competitive and ground["kind"] != "indoor" and store.as_int(ground["sightscreens"]) != 2:
            raise ValidationError(
                "cricket_match_needs_sightscreens",
                f"ground {ground['code']} needs two sightscreens for a competitive game",
            )
        _VENUE.require_fitting(ground, clean_purpose, "scoreboard", ("tournament",))
        _VENUE.require_wind(ground, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(ground, starts_at, ends_at)
        _VENUE.require_held(
            ground,
            nets=(nets_used, "nets"),
            bats=(bats_used, "bat_sets"),
            pads=(pads_used, "pad_sets"),
            gloves=(gloves_used, "glove_pairs"),
            helmets=(helmets_used, "helmet_sets"),
            stumps=(stumps_used, "stump_sets"),
            balls=(balls_used, "balls_available"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            ground,
            venue_common.BookingShell(ground_id, customer_id, starts_at, ends_at, players),
            format=clean_format,
            purpose=clean_purpose,
            division=clean_division,
            level=clean_level,
            coach=clean_coach,
            umpire=clean_umpire,
            second_umpire=clean_second,
            scorer=clean_scorer,
            overs=overs,
            innings=innings,
            youngest_age=youngest_age,
            ball_type=clean_ball,
            wind_knots=wind_knots,
            nets_used=nets_used,
            bats_used=bats_used,
            pads_used=pads_used,
            gloves_used=gloves_used,
            helmets_used=helmets_used,
            stumps_used=stumps_used,
            balls_used=balls_used,
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def cricket_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="grounds",
        venue_by={"kind": GROUND_KINDS, "surface": SURFACES},
        flagged={
            "floodlit_grounds": "floodlit",
            "scoreboard_grounds": "scoreboard",
            "covered_grounds": "pitch_covers",
        },
        venue_sums=(
            "spectator_seats",
            "changing_rooms",
            "sightscreens",
            "nets",
            "bat_sets",
            "pad_sets",
            "glove_pairs",
            "helmet_sets",
            "stump_sets",
            "balls_available",
        ),
        booking_sums=(
            ("players", "guests"),
            "nets_used",
            "bats_used",
            "pads_used",
            "gloves_used",
            "helmets_used",
            "stumps_used",
            "balls_used",
        ),
        booking_by={
            "format": FORMATS,
            "purpose": PURPOSES,
            "division": DIVISIONS,
            "level": venue_common.LEVELS,
            "ball_type": BALL_TYPES,
        },
    )
