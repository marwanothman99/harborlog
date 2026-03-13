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
    _VENUE.require_capped(
        locals(),
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        balls_available=MAX_BALLS,
        keeper_kits=MAX_KEEPER_KITS,
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags_from(locals(), "scoreboard goal_nets boards penalty_box resurfacer")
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
    _VENUE.require_inventories_from(
        capacity, locals(), "broom_sets shoe_pairs helmet_sets bib_sets"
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
    clean_coach, clean_referee, clean_second = _VENUE.optional_names_from(
        locals(), "coach referee second_referee"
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
    _VENUE.require_masters_division(clean_division, youngest_age, MASTERS_AGE)
    _VENUE.require_segments(clean_purpose, halves, "halves", 2)
    _VENUE.require_segment_minutes(half_minutes, "half", HALF_MINUTES)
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
    _VENUE.require_extra_time(clean_purpose, extra_time_minutes, EXTRA_TIME_MINUTES)
    _VENUE.require_flags_from(locals(), "penalty_shootout ice_resurfaced")
    _VENUE.require_shootout(clean_purpose, penalty_shootout, extra_time_minutes)
    # A competitive game is played on fresh ice: the sheet is
    # resurfaced before the first half, never left cut up.
    _VENUE.require_resurfaced_ice(clean_purpose, ice_resurfaced)
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    _VENUE.require_goals_used(clean_format, goals_used, GOALS_USED[clean_format])
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60), balls_used=(1, MAX_BALLS_USED))
    _VENUE.require_match_balls(clean_purpose, balls_used)
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    _VENUE.require_keeper_kits(clean_purpose, clean_format, keeper_kits_used, "goalkeeper-practice")
    _VENUE.require_used_from(players, "players", locals(), "brooms shoes helmets bibs")
    # Every competitive player carries a broom, wears
    # broomball shoes on the ice and a helmet; nobody plays
    # a match in street shoes or bareheaded.
    _VENUE.require_player_equipment(
        clean_purpose,
        players,
        locals(),
        brooms="carries a broom",
        shoes="wears broomball shoes",
        helmets="wears a helmet",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, players)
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
        _VENUE.require_declared_fitting(
            rink,
            ice_resurfaced,
            "resurfacer",
            "resurfaced_needs_resurfacer",
            "resurfacer for the declared ice",
        )
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            rink,
            locals(),
            "balls:balls_available brooms:broom_sets shoes:shoe_pairs helmets:helmet_sets "
            "bibs:bib_sets keeper_kits:keeper_kits",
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
