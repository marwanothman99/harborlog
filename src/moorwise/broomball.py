"""Marina broomball rink bookings.

A rink is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Broomball is the ice game played in rubber-soled shoes
rather than skates, sweeping a ball with a broom-headed
stick toward a hockey goal: six a side including the
goalkeeper on the full sheet, four a side on the small
sheet, every player helmeted. Rinks are indoor or outdoor
and full, small or training sized, and the shape is held to
the rink actually built: a full sheet is a hockey rink
about sixty-one by twenty-six metres with a goal at each
end and boards all round, a small sheet is cut down for the
four-a-side game, and a training sheet smaller again and
may carry one goal. The length ranges do not overlap, so a
transposed size is refused rather than recorded. Natural
ice freezes only outdoors, synthetic ice is a training
surface never laid for the full game, and only an indoor
rink records a ceiling. A booking declares its format --
six-a-side fields at least twelve players on a full or
small sheet, four-a-side at least eight on a small or
training sheet, goalkeeper practice a smaller party at one
goal -- its purpose, division and level, halves and half
length, whether the ice is resurfaced before play, and the
balls, brooms, shoes, helmets, bibs and goalkeeper kits it
will hire. Coaching and advanced play name their coach, a
match names its referee and a tournament a distinct second
referee, a competitive game is played in front of a
scoreboard inside boards with goal nets on resurfaced ice
and a tournament with a penalty box, a shootout follows
tournament extra time, and the window must hold the game
clock plus breaks. Nobody under six plays, under-twelves
play shorter halves under a named coach, every competitive
player carries a broom, wears broomball shoes and a helmet,
an unlit outdoor rink closes at 19:00, and equipment
beyond the players, or beyond the rink's inventory, is
refused whole rather than trimmed.

The hourly rate, deposit and per-ball, per-broom, per-shoe,
per-helmet, per-bib and per-goalkeeper-kit hire prices are
snapshotted at booking time; the deposit is held outside
the invoice and settled explicitly, returned or forfeited,
never netted against the bill. The shared venue mechanics
live in ``venue_common``; this module carries the broomball
names, codes, the rink-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("full", "small", "training")
SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
FORMATS = ("six-a-side", "four-a-side", "goalkeeper-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 2000
MAX_CHANGING_ROOMS = 8
MAX_BALLS = 24
MAX_BALLS_USED = 12
MAX_KEEPER_KITS = 4
# A full broomball sheet is a hockey rink, 56..61 m by
# 26..30 m, with a goal at each end; a small sheet is cut
# down for four-a-side and a training sheet further still.
# The length ranges do not overlap, so a transposed size is
# refused rather than recorded.
LENGTH_CM = {"full": (5600, 6100), "small": (4000, 5000), "training": (2500, 3500)}
WIDTH_CM = {"full": (2600, 3000), "small": (2000, 2500), "training": (1200, 1800)}
CAPACITY = {"full": (24, 36), "small": (16, 28), "training": (10, 18)}
# A lofted ball in a hall needs headroom; an outdoor rink
# records no ceiling at all.
INDOOR_CEILING_CM = (600, 1500)
# Past this declared wind a ball on outdoor ice will not run
# true and footing in shoes goes with it.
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
MINIMUM_PLAYERS = {"six-a-side": 12, "four-a-side": 8, "goalkeeper-practice": 1}
GOALS_USED = {"six-a-side": 2, "four-a-side": 2, "goalkeeper-practice": 1}
HALF_MINUTES = (12, 15, 18, 20)
EXTRA_TIME_MINUTES = (0, 5, 10)

_VENUE = venue_bookings.bind_venue(
    "broomball",
    "rink",
    4,
    hire="ball broom shoe helmet bib keeper_kit=Goalkeeper_kit_hire",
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
    rink_size: str = "full",
    surface: str = "artificial-ice",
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
    resurfacer: bool = False,
    balls_available: int = 0,
    broom_sets: int = 0,
    shoe_pairs: int = 0,
    helmet_sets: int = 0,
    bib_sets: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    broom_cents: int = 0,
    shoe_cents: int = 0,
    helmet_cents: int = 0,
    bib_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    # Natural ice freezes only outdoors, and synthetic ice is
    # a training surface: the full game is played on real
    # ice, artificial or natural.
    if clean_surface == "natural-ice" and clean_kind != "outdoor":
        raise ValidationError(
            "broomball_natural_ice_needs_outdoor",
            "a natural-ice broomball rink is an outdoor rink",
        )
    if clean_surface == "synthetic-ice" and clean_size == "full":
        raise ValidationError(
            "broomball_synthetic_ice_needs_smaller_rink",
            "a synthetic-ice broomball rink is a small or training rink, not a full rink",
        )
    _VENUE.require_kind_ranges(
        clean_size, locals(), capacity=CAPACITY, length_cm=LENGTH_CM, width_cm=WIDTH_CM
    )
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_size != "training" and goals != 2:
        raise ValidationError(
            "invalid_broomball_goals",
            f"a {clean_size} broomball rink carries 2 goals, not {goals}",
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
        scoreboard=scoreboard,
        goal_nets=goal_nets,
        boards=boards,
        penalty_box=penalty_box,
        resurfacer=resurfacer,
    )
    # The boards keep the ball in play: a full or small sheet
    # is boarded all round, and only a training sheet may be
    # bounded by its lines alone.
    if clean_size != "training" and not boards:
        raise ValidationError(
            "broomball_rink_needs_boards",
            f"a {clean_size} broomball rink is boarded all round",
        )
    if penalty_box and not scoreboard:
        raise ValidationError(
            "broomball_penalty_box_needs_scoreboard",
            "a broomball penalty box is timed off a scoreboard",
        )
    _VENUE.require_inventories(
        capacity,
        broom_sets=broom_sets,
        shoe_pairs=shoe_pairs,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm goals spectator_seats "
        "changing_rooms floodlit scoreboard goal_nets boards penalty_box "
        "resurfacer balls_available broom_sets shoe_pairs helmet_sets "
        "bib_sets keeper_kits",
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
    format: str = "six-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 18,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    ice_resurfaced: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    brooms_used: int = 0,
    shoes_used: int = 0,
    helmets_used: int = 0,
    bibs_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_second = _VENUE.optional_names(
        coach=coach, referee=referee, second_referee=second_referee
    )
    if clean_format == "goalkeeper-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "broomball_goalkeeper_practice_not_competitive",
            f"goalkeeper practice is not a {clean_purpose}; " "declare six-a-side or four-a-side",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, second_referee=(clean_second, ("tournament",))
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    if clean_division == "masters" and 0 < youngest_age < MASTERS_AGE:
        raise ValidationError(
            "broomball_masters_division_age",
            f"the masters division is played from {MASTERS_AGE}; "
            f"the youngest player is {youngest_age}",
        )
    _VENUE.require_range(halves, 1, 2, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_broomball_halves",
            f"a broomball {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 12, 20, "half_minutes")
    if half_minutes not in HALF_MINUTES:
        raise ValidationError(
            "invalid_broomball_half_minutes",
            f"a broomball half is 12, 15, 18 or 20 minutes, not {half_minutes}",
        )
    # The senior six-a-side game plays eighteen-minute
    # halves; the women's and junior games, the small format
    # and goalkeeper practice play shorter ones.
    if (
        clean_format == "six-a-side"
        and clean_division in {"men", "mixed", "masters"}
        and clean_purpose in {"match", "tournament"}
        and half_minutes != 18
    ):
        raise ValidationError(
            "invalid_broomball_half_minutes",
            f"a six-a-side {clean_purpose} plays 18 minute halves, not {half_minutes}",
        )
    if clean_division in {"women", "junior"} and half_minutes > 15:
        raise ValidationError(
            "invalid_broomball_half_minutes",
            f"a {clean_division} half is at most 15 minutes, not {half_minutes}",
        )
    if clean_format == "four-a-side" and half_minutes > 15:
        raise ValidationError(
            "invalid_broomball_half_minutes",
            f"a four-a-side half is at most 15 minutes, not {half_minutes}",
        )
    if clean_format == "goalkeeper-practice" and half_minutes > 12:
        raise ValidationError(
            "invalid_broomball_half_minutes",
            f"a goalkeeper-practice half is at most 12 minutes, not {half_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and half_minutes > 12:
        raise ValidationError(
            "invalid_broomball_half_minutes",
            f"under-{JUNIOR_AGE} halves are at most 12 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 10, "extra_time_minutes")
    if extra_time_minutes not in EXTRA_TIME_MINUTES:
        raise ValidationError(
            "invalid_broomball_extra_time_minutes",
            f"broomball extra time is 0, 5 or 10 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "broomball_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    _VENUE.require_flags(penalty_shootout=penalty_shootout, ice_resurfaced=ice_resurfaced)
    if penalty_shootout and clean_purpose != "tournament":
        raise ValidationError(
            "broomball_shootout_needs_tournament",
            f"a penalty shootout settles a tournament, not a {clean_purpose}",
        )
    if penalty_shootout and not extra_time_minutes:
        raise ValidationError(
            "broomball_shootout_needs_extra_time",
            "a penalty shootout follows extra time; declare the extra time first",
        )
    # A competitive game is played on fresh ice: the sheet is
    # resurfaced before the first half, never left cut up.
    if clean_purpose in {"match", "tournament"} and not ice_resurfaced:
        raise ValidationError(
            "broomball_match_needs_resurfaced_ice",
            f"a broomball {clean_purpose} is played on resurfaced ice",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if goals_used != GOALS_USED[clean_format]:
        raise ValidationError(
            "invalid_broomball_goals_used",
            f"broomball {clean_format} uses {GOALS_USED[clean_format]} "
            f"goal(s), not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "broomball_match_needs_balls",
            "a broomball match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    if clean_purpose in {"match", "tournament"} and keeper_kits_used < 2:
        raise ValidationError(
            "broomball_match_needs_keeper_kits",
            "a broomball match or tournament kits both goalkeepers",
        )
    if clean_format == "goalkeeper-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "invalid_broomball_keeper_kits_used",
            f"goalkeeper practice kits at most 2 goalkeepers, not {keeper_kits_used}",
        )
    _VENUE.require_used(
        players,
        "players",
        brooms=brooms_used,
        shoes=shoes_used,
        helmets=helmets_used,
        bibs=bibs_used,
    )
    # Every competitive player carries a broom, wears
    # broomball shoes on the ice and a helmet; nobody plays
    # a match in street shoes or bareheaded.
    if clean_purpose in {"match", "tournament"} and brooms_used < players:
        raise ValidationError(
            "broomball_match_needs_brooms",
            f"every player in a broomball {clean_purpose} carries a broom: "
            f"{brooms_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and shoes_used < players:
        raise ValidationError(
            "broomball_match_needs_shoes",
            f"every player in a broomball {clean_purpose} wears broomball shoes: "
            f"{shoes_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and helmets_used < players:
        raise ValidationError(
            "broomball_match_needs_helmets",
            f"every player in a broomball {clean_purpose} wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    if 0 < youngest_age < HELMET_AGE and helmets_used < players:
        raise ValidationError(
            "broomball_junior_needs_helmets",
            f"every under-{HELMET_AGE} broomball player wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    _VENUE.require_game_window(
        locals(),
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute broomball",
    )
    with _VENUE.bookable(conn, rink_id, customer_id, players, "players") as rink:
        size = str(rink["rink_size"])
        if clean_format == "six-a-side" and size == "training":
            raise ValidationError(
                "broomball_six_needs_full_rink",
                f"rink {rink['code']} is a training rink; " "six-a-side needs a full or small rink",
            )
        if clean_format == "four-a-side" and size == "full":
            raise ValidationError(
                "broomball_four_needs_small_rink",
                f"rink {rink['code']} is a full rink; "
                "four-a-side is played on a small or training rink",
            )
        if goals_used > store.as_int(rink["goals"]):
            raise ValidationError(
                "broomball_goals_beyond_rink",
                f"rink {rink['code']} carries {rink['goals']} goal(s), not {goals_used}",
            )
        _VENUE.require_fittings(
            rink, clean_purpose, "scoreboard goal_nets boards", tournament="penalty_box"
        )
        if ice_resurfaced and not store.as_int(rink["resurfacer"]):
            raise ValidationError(
                "broomball_resurfaced_needs_resurfacer",
                f"rink {rink['code']} has no resurfacer for the declared ice",
            )
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held(
            rink,
            balls=(balls_used, "balls_available"),
            brooms=(brooms_used, "broom_sets"),
            shoes=(shoes_used, "shoe_pairs"),
            helmets=(helmets_used, "helmet_sets"),
            bibs=(bibs_used, "bib_sets"),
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
            "ice_resurfaced goals_used wind_knots balls_used brooms_used "
            "shoes_used helmets_used bibs_used keeper_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def broomball_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard goal_nets boards penalty_box resurfacer",
        venue_sums="goals spectator_seats changing_rooms balls_available "
        "broom_sets shoe_pairs helmet_sets bib_sets keeper_kits",
        booking_sums="players:guests balls_used brooms_used shoes_used "
        "helmets_used bibs_used keeper_kits_used",
        booking_by="format purpose division level",
    )
