"""Marina roller hockey rink bookings.

A rink is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
four hours, so one game ending at 18:00 and another starting at 18:00 do not clash.
Roller hockey is played on inline skates with a puck, not the ball and quad skates of
rink hockey. Rinks are indoor or outdoor and championship, standard or training sized,
and the shape is held to the rink actually built: a championship rink runs fifty to
sixty metres by twenty-five to thirty with a goal at each end and boards all round, a
standard rink is smaller, and a training rink smaller again and may carry one goal. The
length ranges do not overlap, so a transposed size is refused rather than recorded.
Asphalt and acrylic are outdoor surfaces, and a championship is played on sport-court or
polished concrete; only an indoor rink records a ceiling. A booking declares its format
-- four-a-side fields at least ten players (four skaters and a goalie a side) on a
championship or standard rink, three-a-side at least eight on a standard or training
rink, two-a-side at least six on the training rink, while goalie practice is a smaller
party at one goal -- its purpose, division and level, periods and period length, whether
body checking is declared, and the pucks, sticks, inline skates, helmets, gloves, shin
guards and goalkeeper kits it will hire. Coaching and advanced play name their coach, a
match names its referee and a tournament a distinct linesman, a competitive game is
played in front of a scoreboard inside boards and a tournament with a penalty box, body
checking belongs only to senior four-a-side competitive play, a shootout follows
tournament extra time, and the window must hold the game clock plus breaks. Nobody under
seven plays, under-fourteens play shorter periods under a named coach, every competitive
player carries a stick and wears skates, a helmet and shin guards, an unlit outdoor rink
closes at 19:00, and equipment beyond the players, or beyond the rink's inventory, is
refused whole rather than trimmed.

The hourly rate, deposit and per-puck, per-stick, per-skate, per-helmet, per-glove, per-
shin-guard and per-goalkeeper-kit hire prices are snapshotted at booking time; the
deposit is held outside the invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in ``venue_common``; this
module carries the roller hockey names, codes, the rink-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
SURFACES = ("sport-court", "polished-concrete", "asphalt", "acrylic")
FORMATS = ("four-a-side", "three-a-side", "two-a-side", "goalie-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 2000
MAX_CHANGING_ROOMS = 8
MAX_PUCKS = 36
MAX_PUCKS_USED = 12
MAX_KEEPER_KITS = 4
# A championship roller hockey rink runs 50..60 m by
# 25..30 m with a goal at each end; a standard rink is
# smaller, and a training rink smaller again. The length
# ranges do not overlap, so a transposed size is refused.
LENGTH_CM = {"championship": (5000, 6000), "standard": (4000, 4900), "training": (2500, 3900)}
WIDTH_CM = {"championship": (2500, 3000), "standard": (2000, 2400), "training": (1200, 1900)}
CAPACITY = {"championship": (20, 30), "standard": (16, 24), "training": (10, 20)}
# A raised puck in a hall needs headroom; an outdoor rink
# records no ceiling at all.
INDOOR_CEILING_CM = (600, 1500)
# Past this declared wind a light puck on an outdoor rink
# will not run true.
MAX_WIND_KNOTS = 20
# Nobody under seven plays; under-fourteens play shorter
# periods under a named coach, and body checking is senior
# play only. Zero declares no youngest player.
MINIMUM_AGE = 7
JUNIOR_AGE = 14
CHECKING_AGE = 18
MASTERS_AGE = 35
# A game window holds the game clock plus breaks and
# warm-up: twenty minutes around a match, thirty around a
# tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {
    "four-a-side": 10,
    "three-a-side": 8,
    "two-a-side": 6,
    "goalie-practice": 1,
}
GOALS_USED = {"four-a-side": 2, "three-a-side": 2, "two-a-side": 2, "goalie-practice": 1}
PERIOD_MINUTES = (12, 15, 20)

_VENUE = venue_bookings.bind_venue(
    "roller_hockey",
    "rink",
    4,
    hire="puck stick skate helmet glove shin_guard keeper_kit=Goalkeeper_kit_hire",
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
    surface: str = "sport-court",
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
    pucks_available: int = 0,
    stick_sets: int = 0,
    skate_pairs: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    shin_guard_sets: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    puck_cents: int = 0,
    stick_cents: int = 0,
    skate_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    shin_guard_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    # Asphalt and acrylic are laid outdoors; a championship
    # is played on sport-court or polished concrete.
    if clean_surface in {"asphalt", "acrylic"} and clean_kind != "outdoor":
        raise ValidationError(
            f"roller_hockey_{clean_surface}_needs_outdoor",
            f"an {clean_surface} roller hockey rink is an outdoor rink",
        )
    if clean_size == "championship" and clean_surface not in {"sport-court", "polished-concrete"}:
        raise ValidationError(
            "roller_hockey_championship_surface",
            f"a championship roller hockey rink is sport-court or "
            f"polished-concrete, not {clean_surface}",
        )
    _VENUE.require_kind_ranges(
        clean_size, locals(), capacity=CAPACITY, length_cm=LENGTH_CM, width_cm=WIDTH_CM
    )
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_size != "training" and goals != 2:
        raise ValidationError(
            "invalid_roller_hockey_goals",
            f"a {clean_size} roller hockey rink carries 2 goals, not {goals}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_ranges(
        spectator_seats=(spectator_seats, 0, MAX_SPECTATOR_SEATS),
        changing_rooms=(changing_rooms, 0, MAX_CHANGING_ROOMS),
        pucks_available=(pucks_available, 0, MAX_PUCKS),
        keeper_kits=(keeper_kits, 0, MAX_KEEPER_KITS),
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(
        scoreboard=scoreboard, goal_nets=goal_nets, boards=boards, penalty_box=penalty_box
    )
    # The boards keep the puck in play: a championship or
    # standard rink is boarded all round, and only a training
    # rink may be bounded by its lines alone.
    if clean_size != "training" and not boards:
        raise ValidationError(
            "roller_hockey_rink_needs_boards",
            f"a {clean_size} roller hockey rink is boarded all round",
        )
    if penalty_box and not scoreboard:
        raise ValidationError(
            "roller_hockey_penalty_box_needs_scoreboard",
            "a roller hockey penalty box is timed off a scoreboard",
        )
    _VENUE.require_inventories(
        capacity,
        stick_sets=stick_sets,
        skate_pairs=skate_pairs,
        helmet_sets=helmet_sets,
        glove_sets=glove_sets,
        shin_guard_sets=shin_guard_sets,
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm goals spectator_seats "
        "changing_rooms floodlit scoreboard goal_nets boards penalty_box "
        "pucks_available stick_sets skate_pairs helmet_sets glove_sets "
        "shin_guard_sets keeper_kits",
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
    format: str = "four-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    linesman: str = "",
    youngest_age: int = 0,
    periods: int = 3,
    period_minutes: int = 20,
    body_checking: bool = False,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    pucks_used: int = 1,
    sticks_used: int = 0,
    skates_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    shin_guards_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_linesman = _VENUE.optional_names(
        coach=coach, referee=referee, linesman=linesman
    )
    if clean_format == "goalie-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "roller_hockey_goalie_practice_not_competitive",
            f"goalie practice is not a {clean_purpose}; "
            "declare four-a-side, three-a-side or two-a-side",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, linesman=(clean_linesman, ("tournament",))
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if clean_division == "masters" and 0 < youngest_age < MASTERS_AGE:
        raise ValidationError(
            "roller_hockey_masters_division_age",
            f"the masters division is played from {MASTERS_AGE}; "
            f"the youngest player is {youngest_age}",
        )
    _VENUE.require_range(periods, 1, 3, "periods")
    if clean_purpose in {"match", "tournament"} and periods != 3:
        raise ValidationError(
            "invalid_roller_hockey_periods",
            f"a roller hockey {clean_purpose} is three periods, not {periods}",
        )
    _VENUE.require_range(period_minutes, 12, 20, "period_minutes")
    if period_minutes not in PERIOD_MINUTES:
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"a roller hockey period is 12, 15 or 20 minutes, not {period_minutes}",
        )
    # The senior men's four-a-side game plays twenty-minute
    # periods, the women's game fifteen, the small formats and
    # juniors shorter still.
    if (
        clean_format == "four-a-side"
        and clean_division == "men"
        and clean_purpose in {"match", "tournament"}
        and period_minutes != 20
    ):
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"a men's four-a-side {clean_purpose} plays 20 minute periods, not {period_minutes}",
        )
    if (
        clean_division == "women"
        and clean_purpose in {"match", "tournament"}
        and period_minutes > 15
    ):
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"a women's {clean_purpose} plays at most 15 minute periods, not {period_minutes}",
        )
    if clean_format == "three-a-side" and period_minutes > 15:
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"a three-a-side period is at most 15 minutes, not {period_minutes}",
        )
    if clean_format in {"two-a-side", "goalie-practice"} and period_minutes > 12:
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"a {clean_format} period is at most 12 minutes, not {period_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and period_minutes > 12:
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"under-{JUNIOR_AGE} periods are at most 12 minutes, not {period_minutes}",
        )
    if clean_division == "junior" and period_minutes > 15:
        raise ValidationError(
            "invalid_roller_hockey_period_minutes",
            f"a junior period is at most 15 minutes, not {period_minutes}",
        )
    _VENUE.require_flags(body_checking=body_checking)
    if body_checking and (
        clean_format != "four-a-side"
        or clean_purpose not in {"match", "tournament"}
        or clean_division not in {"men", "mixed"}
        or clean_level == "beginner"
        or 0 < youngest_age < CHECKING_AGE
    ):
        raise ValidationError(
            "roller_hockey_body_checking_not_allowed",
            "body checking belongs only to senior men's or mixed "
            "four-a-side competitive play above beginner level",
        )
    _VENUE.require_range(extra_time_minutes, 0, 5, "extra_time_minutes")
    if extra_time_minutes not in {0, 5}:
        raise ValidationError(
            "invalid_roller_hockey_extra_time_minutes",
            f"roller hockey extra time is 0 or 5 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "roller_hockey_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_flags(penalty_shootout=penalty_shootout)
    if penalty_shootout and clean_purpose != "tournament":
        raise ValidationError(
            "roller_hockey_shootout_needs_tournament",
            f"a penalty shootout settles a tournament, not a {clean_purpose}",
        )
    if penalty_shootout and not extra_time_minutes:
        raise ValidationError(
            "roller_hockey_shootout_needs_extra_time",
            "a penalty shootout follows extra time; declare the extra time first",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if goals_used != GOALS_USED[clean_format]:
        raise ValidationError(
            "invalid_roller_hockey_goals_used",
            f"roller hockey {clean_format} uses {GOALS_USED[clean_format]} "
            f"goal(s), not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(pucks_used, 1, MAX_PUCKS_USED, "pucks_used")
    if clean_purpose in {"match", "tournament"} and pucks_used < 3:
        raise ValidationError(
            "roller_hockey_match_needs_pucks",
            "a roller hockey match or tournament keeps at least 3 pucks in play",
        )
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    if clean_purpose in {"match", "tournament"} and keeper_kits_used < 2:
        raise ValidationError(
            "roller_hockey_match_needs_keeper_kits",
            "a roller hockey match or tournament kits both goalkeepers",
        )
    if clean_format == "goalie-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "invalid_roller_hockey_keeper_kits_used",
            f"goalie practice kits at most 2 goalies, not {keeper_kits_used}",
        )
    _VENUE.require_used(
        players,
        "players",
        sticks=sticks_used,
        skates=skates_used,
        helmets=helmets_used,
        gloves=gloves_used,
        shin_guards=shin_guards_used,
    )
    # Every competitive player carries a stick and wears
    # inline skates, a helmet and shin guards.
    if clean_purpose in {"match", "tournament"} and sticks_used < players:
        raise ValidationError(
            "roller_hockey_match_needs_sticks",
            f"every player in a roller hockey {clean_purpose} carries a stick: "
            f"{sticks_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and skates_used < players:
        raise ValidationError(
            "roller_hockey_match_needs_skates",
            f"every player in a roller hockey {clean_purpose} wears skates: "
            f"{skates_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and helmets_used < players:
        raise ValidationError(
            "roller_hockey_match_needs_helmets",
            f"every player in a roller hockey {clean_purpose} wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and shin_guards_used < players:
        raise ValidationError(
            "roller_hockey_match_needs_shin_guards",
            f"every player in a roller hockey {clean_purpose} wears shin guards: "
            f"{shin_guards_used} for {players} players",
        )
    if 0 < youngest_age < CHECKING_AGE and helmets_used < players:
        raise ValidationError(
            "roller_hockey_junior_needs_helmets",
            f"every under-{CHECKING_AGE} roller hockey player wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    _VENUE.require_game_window(
        locals(),
        clean_purpose,
        periods * period_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{periods}x{period_minutes}-minute roller hockey",
    )
    with _VENUE.bookable(conn, rink_id, customer_id, players, "players") as rink:
        size = str(rink["rink_size"])
        if clean_format == "four-a-side" and size == "training":
            raise ValidationError(
                "roller_hockey_four_needs_full_rink",
                f"rink {rink['code']} is a training rink; "
                "four-a-side needs a championship or standard rink",
            )
        if clean_format == "three-a-side" and size == "championship":
            raise ValidationError(
                "roller_hockey_three_needs_small_rink",
                f"rink {rink['code']} is a championship rink; "
                "three-a-side is played on a standard or training rink",
            )
        if clean_format == "two-a-side" and size != "training":
            raise ValidationError(
                "roller_hockey_two_needs_training_rink",
                f"rink {rink['code']} is a {size} rink; "
                "two-a-side is played on the training rink",
            )
        if goals_used > store.as_int(rink["goals"]):
            raise ValidationError(
                "roller_hockey_goals_beyond_rink",
                f"rink {rink['code']} carries {rink['goals']} goal(s), not {goals_used}",
            )
        _VENUE.require_fittings(rink, clean_purpose, "scoreboard boards", tournament="penalty_box")
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held(
            rink,
            pucks=(pucks_used, "pucks_available"),
            sticks=(sticks_used, "stick_sets"),
            skates=(skates_used, "skate_pairs"),
            helmets=(helmets_used, "helmet_sets"),
            gloves=(gloves_used, "glove_sets"),
            shin_guards=(shin_guards_used, "shin_guard_sets"),
            keeper_kits=(keeper_kits_used, "keeper_kits"),
        )
        return _VENUE.book_from(
            locals(),
            rink,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee linesman:clean_linesman youngest_age "
            "periods period_minutes body_checking extra_time_minutes "
            "penalty_shootout "
            "goals_used wind_knots pucks_used sticks_used skates_used "
            "helmets_used gloves_used shin_guards_used keeper_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def roller_hockey_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard goal_nets boards penalty_box",
        venue_sums="goals spectator_seats changing_rooms pucks_available "
        "stick_sets skate_pairs helmet_sets glove_sets shin_guard_sets "
        "keeper_kits",
        booking_sums="players:guests pucks_used sticks_used skates_used "
        "helmets_used gloves_used shin_guards_used keeper_kits_used",
        booking_by="format purpose division level",
    )
