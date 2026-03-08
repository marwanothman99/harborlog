"""Marina rink hockey rink bookings.

A rink is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Rinks are indoor or outdoor and championship, standard or
training sized, and the shape is held to the rink actually
built: a championship rink runs about forty-four by
twenty-two metres with a goal at each end and boards all
round, a standard rink is a little smaller, and a training
rink smaller again and may carry one goal. The length
ranges do not overlap, so a transposed size is refused
rather than recorded. Parquet is a hall floor, asphalt an
outdoor surface never laid for a championship, and only an
indoor rink records a ceiling. A booking declares its
format -- five-a-side fields at least ten players on a
championship or standard rink, four-a-side at least eight
on a standard or training rink, three-a-side at least six
on the training rink, while goalkeeper practice is a
smaller party at one goal -- its purpose, division and
level, halves and half length, and the balls, sticks, quad
skates, helmets, gloves and goalkeeper kits it will hire.
Coaching and advanced play name their coach, a match names
its referee and a tournament a distinct second referee, a
competitive game is played in front of a scoreboard inside
boards and a tournament with a penalty box, a shootout
follows tournament extra time, and the window must hold
the game clock plus breaks. Nobody under six plays,
under-twelves play shorter halves under a named coach,
every under-eighteen player is helmeted, every competitive
player carries a stick and wears skates, an unlit outdoor
rink closes at 19:00, and equipment beyond the players,
or beyond the rink's inventory, is refused whole rather
than trimmed.

The hourly rate, deposit and per-ball, per-stick,
per-skate, per-helmet, per-glove and per-goalkeeper-kit
hire prices are snapshotted at booking time; the deposit
is held outside the invoice and settled explicitly,
returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this
module carries the rink hockey names, codes, the
rink-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
SURFACES = ("parquet", "sport-court", "polished-concrete", "asphalt")
FORMATS = ("five-a-side", "four-a-side", "three-a-side", "goalkeeper-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 2000
MAX_CHANGING_ROOMS = 8
MAX_BALLS = 24
MAX_BALLS_USED = 12
MAX_KEEPER_KITS = 4
# A championship rink hockey rink runs 40..44 m by 20..22 m
# with a goal at each end; a standard rink is a little
# smaller, and a training rink smaller again. The length
# ranges do not overlap, so a transposed size is refused.
LENGTH_CM = {"championship": (4000, 4400), "standard": (3400, 3900), "training": (2000, 3000)}
WIDTH_CM = {"championship": (2000, 2200), "standard": (1700, 1900), "training": (1000, 1500)}
CAPACITY = {"championship": (20, 30), "standard": (14, 24), "training": (10, 20)}
# A raised ball in a hall needs headroom; an outdoor rink
# records no ceiling at all.
INDOOR_CEILING_CM = (500, 1200)
# Past this declared wind a hard ball on an outdoor rink
# will not run true.
MAX_WIND_KNOTS = 25
# Nobody under six plays; under-twelves play shorter halves
# under a named coach, and every under-eighteen player wears
# a helmet. Zero declares no youngest player.
MINIMUM_AGE = 6
JUNIOR_AGE = 12
HELMET_AGE = 18
MASTERS_AGE = 35
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {
    "five-a-side": 10,
    "four-a-side": 8,
    "three-a-side": 6,
    "goalkeeper-practice": 1,
}
GOALS_USED = {"five-a-side": 2, "four-a-side": 2, "three-a-side": 2, "goalkeeper-practice": 1}
HALF_MINUTES = (15, 20, 25)

_VENUE = venue_bookings.bind_venue(
    "rink_hockey",
    "rink",
    4,
    hire="ball stick skate helmet glove keeper_kit=Goalkeeper_kit_hire",
    kinds=RINK_KINDS,
    choices={
        "rink_size": RINK_SIZES,
        "surface": SURFACES,
        "format": FORMATS,
        "purpose": PURPOSES,
        "division": DIVISIONS,
    },
)


def create_rink(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    rink_size: str = "championship",
    surface: str = "parquet",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    goal_nets: bool = False,
    boards: bool = False,
    penalty_box: bool = False,
    balls_available: int = 0,
    stick_sets: int = 0,
    skate_pairs: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    stick_cents: int = 0,
    skate_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = validate.require_choices(
        kind=(kind, RINK_KINDS),
        rink_size=(rink_size, RINK_SIZES),
        surface=(surface, SURFACES),
    )
    # Parquet is a hall floor and asphalt is laid outdoors;
    # a championship is played on parquet or sport-court,
    # never on asphalt or polished concrete.
    if clean_surface == "parquet" and clean_kind != "indoor":
        raise ValidationError(
            "rink_hockey_parquet_needs_indoor",
            "a parquet rink hockey rink is an indoor rink",
        )
    if clean_surface == "asphalt" and clean_kind != "outdoor":
        raise ValidationError(
            "rink_hockey_asphalt_needs_outdoor",
            "an asphalt rink hockey rink is an outdoor rink",
        )
    if clean_size == "championship" and clean_surface not in {"parquet", "sport-court"}:
        raise ValidationError(
            "rink_hockey_championship_surface",
            f"a championship rink hockey rink is parquet or sport-court, not {clean_surface}",
        )
    _VENUE.require_kind_range(clean_size, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_size, "length_cm", length_cm, LENGTH_CM)
    _VENUE.require_kind_range(clean_size, "width_cm", width_cm, WIDTH_CM)
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_size != "training" and goals != 2:
        raise ValidationError(
            "invalid_rink_hockey_goals",
            f"a {clean_size} rink hockey rink carries 2 goals, not {goals}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_ranges(
        spectator_seats=(spectator_seats, 0, MAX_SPECTATOR_SEATS),
        changing_rooms=(changing_rooms, 0, MAX_CHANGING_ROOMS),
        balls_available=(balls_available, 0, MAX_BALLS),
        keeper_kits=(keeper_kits, 0, MAX_KEEPER_KITS),
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(
        scoreboard=scoreboard, goal_nets=goal_nets, boards=boards, penalty_box=penalty_box
    )
    # The boards keep the ball in play: a championship or
    # standard rink is boarded all round, and only a training
    # rink may be bounded by its lines alone.
    if clean_size != "training" and not boards:
        raise ValidationError(
            "rink_hockey_rink_needs_boards",
            f"a {clean_size} rink hockey rink is boarded all round",
        )
    if penalty_box and not scoreboard:
        raise ValidationError(
            "rink_hockey_penalty_box_needs_scoreboard",
            "a rink hockey penalty box is timed off a scoreboard",
        )
    _VENUE.require_inventories(
        capacity,
        stick_sets=stick_sets,
        skate_pairs=skate_pairs,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm goals spectator_seats "
        "changing_rooms floodlit scoreboard goal_nets boards penalty_box "
        "balls_available stick_sets skate_pairs helmet_sets glove_sets "
        "keeper_kits",
    )


get_rink, list_rinks, set_rink_status = _VENUE.venues()


def book_rink(
    conn: sqlite3.Connection,
    actor: str,
    *,
    rink_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "five-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 25,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    sticks_used: int = 0,
    skates_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
    )
    clean_coach, clean_referee, clean_second = _VENUE.optional_names(
        coach=coach, referee=referee, second_referee=second_referee
    )
    if clean_format == "goalkeeper-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "rink_hockey_goalkeeper_practice_not_competitive",
            f"goalkeeper practice is not a {clean_purpose}; "
            "declare five-a-side, four-a-side or three-a-side",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, second_referee=(clean_second, ("tournament",))
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if clean_division == "masters" and 0 < youngest_age < MASTERS_AGE:
        raise ValidationError(
            "rink_hockey_masters_division_age",
            f"the masters division is played from {MASTERS_AGE}; "
            f"the youngest player is {youngest_age}",
        )
    _VENUE.require_range(halves, 1, 2, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_rink_hockey_halves",
            f"a rink hockey {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 15, 25, "half_minutes")
    if half_minutes not in HALF_MINUTES:
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"a rink hockey half is 15, 20 or 25 minutes, not {half_minutes}",
        )
    # The senior five-a-side game plays twenty-five minute
    # halves, the women's game twenty, the small formats and
    # juniors shorter still.
    if (
        clean_format == "five-a-side"
        and clean_division == "men"
        and clean_purpose in {"match", "tournament"}
        and half_minutes != 25
    ):
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"a men's five-a-side {clean_purpose} plays 25 minute halves, not {half_minutes}",
        )
    if clean_division == "women" and clean_purpose in {"match", "tournament"} and half_minutes > 20:
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"a women's {clean_purpose} plays at most 20 minute halves, not {half_minutes}",
        )
    if clean_format == "four-a-side" and half_minutes > 20:
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"a four-a-side half is at most 20 minutes, not {half_minutes}",
        )
    if clean_format in {"three-a-side", "goalkeeper-practice"} and half_minutes > 15:
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"a {clean_format} half is at most 15 minutes, not {half_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and half_minutes > 15:
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"under-{JUNIOR_AGE} halves are at most 15 minutes, not {half_minutes}",
        )
    if clean_division == "junior" and half_minutes > 20:
        raise ValidationError(
            "invalid_rink_hockey_half_minutes",
            f"a junior half is at most 20 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 10, "extra_time_minutes")
    if extra_time_minutes not in {0, 5, 10}:
        raise ValidationError(
            "invalid_rink_hockey_extra_time_minutes",
            f"rink hockey extra time is 0, 5 or 10 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "rink_hockey_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_flags(penalty_shootout=penalty_shootout)
    if penalty_shootout and clean_purpose != "tournament":
        raise ValidationError(
            "rink_hockey_shootout_needs_tournament",
            f"a penalty shootout settles a tournament, not a {clean_purpose}",
        )
    if penalty_shootout and not extra_time_minutes:
        raise ValidationError(
            "rink_hockey_shootout_needs_extra_time",
            "a penalty shootout follows extra time; declare the extra time first",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if goals_used != GOALS_USED[clean_format]:
        raise ValidationError(
            "invalid_rink_hockey_goals_used",
            f"rink hockey {clean_format} uses {GOALS_USED[clean_format]} "
            f"goal(s), not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "rink_hockey_match_needs_balls",
            "a rink hockey match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    if clean_purpose in {"match", "tournament"} and keeper_kits_used < 2:
        raise ValidationError(
            "rink_hockey_match_needs_keeper_kits",
            "a rink hockey match or tournament kits both goalkeepers",
        )
    if clean_format == "goalkeeper-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "invalid_rink_hockey_keeper_kits_used",
            f"goalkeeper practice kits at most 2 goalkeepers, not {keeper_kits_used}",
        )
    _VENUE.require_used(
        players,
        "players",
        sticks=sticks_used,
        skates=skates_used,
        helmets=helmets_used,
        gloves=gloves_used,
    )
    # Every competitive player carries a stick and wears quad
    # skates, and every under-eighteen player wears a helmet.
    if clean_purpose in {"match", "tournament"} and sticks_used < players:
        raise ValidationError(
            "rink_hockey_match_needs_sticks",
            f"every player in a rink hockey {clean_purpose} carries a stick: "
            f"{sticks_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and skates_used < players:
        raise ValidationError(
            "rink_hockey_match_needs_skates",
            f"every player in a rink hockey {clean_purpose} wears skates: "
            f"{skates_used} for {players} players",
        )
    if 0 < youngest_age < HELMET_AGE and helmets_used < players:
        raise ValidationError(
            "rink_hockey_junior_needs_helmets",
            f"every under-{HELMET_AGE} rink hockey player wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    _VENUE.parse_booking_window(starts_at, ends_at)
    _VENUE.require_competitive_window(
        starts_at,
        ends_at,
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute rink hockey",
    )
    with store.write_transaction(conn):
        rink = _VENUE.fetch_bookable(conn, rink_id, customer_id, players, "players")
        size = str(rink["rink_size"])
        if clean_format == "five-a-side" and size == "training":
            raise ValidationError(
                "rink_hockey_five_needs_full_rink",
                f"rink {rink['code']} is a training rink; "
                "five-a-side needs a championship or standard rink",
            )
        if clean_format == "four-a-side" and size == "championship":
            raise ValidationError(
                "rink_hockey_four_needs_small_rink",
                f"rink {rink['code']} is a championship rink; "
                "four-a-side is played on a standard or training rink",
            )
        if clean_format == "three-a-side" and size != "training":
            raise ValidationError(
                "rink_hockey_three_needs_training_rink",
                f"rink {rink['code']} is a {size} rink; "
                "three-a-side is played on the training rink",
            )
        if goals_used > store.as_int(rink["goals"]):
            raise ValidationError(
                "rink_hockey_goals_beyond_rink",
                f"rink {rink['code']} carries {rink['goals']} goal(s), not {goals_used}",
            )
        _VENUE.require_fitting(rink, clean_purpose, "scoreboard")
        _VENUE.require_fitting(rink, clean_purpose, "boards")
        _VENUE.require_fitting(rink, clean_purpose, "penalty_box", ("tournament",))
        _VENUE.require_wind(rink, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(rink, starts_at, ends_at)
        _VENUE.require_held(
            rink,
            balls=(balls_used, "balls_available"),
            sticks=(sticks_used, "stick_sets"),
            skates=(skates_used, "skate_pairs"),
            helmets=(helmets_used, "helmet_sets"),
            gloves=(gloves_used, "glove_sets"),
            keeper_kits=(keeper_kits_used, "keeper_kits"),
        )
        return _VENUE.book_from(
            locals(),
            rink,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee second_referee:clean_second youngest_age "
            "halves half_minutes extra_time_minutes penalty_shootout "
            "goals_used wind_knots balls_used sticks_used skates_used "
            "helmets_used gloves_used keeper_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def rink_hockey_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="rinks",
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard goal_nets boards penalty_box",
        venue_sums="goals spectator_seats changing_rooms balls_available "
        "stick_sets skate_pairs helmet_sets glove_sets keeper_kits",
        booking_sums="players:guests balls_used sticks_used skates_used "
        "helmets_used gloves_used keeper_kits_used",
        booking_by="format purpose division level",
    )
