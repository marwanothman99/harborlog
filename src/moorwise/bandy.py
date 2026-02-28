"""Marina bandy rink bookings.

A rink is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most five hours, so one game
ending at 18:00 and another starting at 18:00 do not clash.
Rinks are outdoor, indoor or rink-bandy sized, and the shape
is held to the ice actually built: an outdoor bandy rink is
a football-sized sheet of ice, an indoor arena is a shorter
roofed sheet and the only rink that records a ceiling, and
a rink-bandy sheet is smaller again and boarded all round.
The length ranges do not overlap, so a transposed kind is
refused rather than recorded. A booking declares its format
-- eleven-a-side fields at least twenty-two players on the
outdoor or indoor ice, seven-a-side at least fourteen on
the same ice, rink bandy twelve to sixteen on the small
boarded sheet, while skills practice is a smaller party at
one or two goals -- its purpose, division and level, halves
and half length, and the balls, sticks, helmets, bibs,
skates and goalkeeper kits it will hire. Coaching and
advanced play name their coach, a match names its referee
and a tournament a distinct linesman, a competitive game is
played on resurfaced ice in front of a scoreboard with
netted goals, a sin bin needs a penalty box to sit in, and
penalty strokes follow tournament extra time rather than
replacing it. The window must hold the game clock plus
breaks. Nobody under eight plays, under-fourteens play
shorter halves under a named coach, every competitive
player is helmeted and every outfield player carries a
stick while the two goalkeepers play without one, an unlit
outdoor rink closes at 19:00, and equipment beyond the
players, or beyond the rink's inventory, is refused whole
rather than trimmed.

The hourly rate, deposit and per-ball, per-stick,
per-helmet, per-bib, per-skate and per-goalkeeper-kit hire
prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
bandy names, codes, the rink-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

RINK_KINDS = ("outdoor", "indoor", "rink")
SURFACES = ("natural-ice", "artificial-ice", "synthetic-ice")
FORMATS = ("eleven-a-side", "seven-a-side", "rink-bandy", "skills-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior")
MAX_SPECTATOR_SEATS = 2000
MAX_CHANGING_ROOMS = 8
MAX_PENALTY_BOXES = 2
MAX_BALLS = 36
MAX_BALLS_USED = 12
MAX_KEEPER_KITS = 4
# An outdoor bandy rink runs 95..110 m by 60..65 m with a
# goal at each end; an indoor arena is a shorter roofed
# sheet, and a rink-bandy sheet smaller again. The length
# ranges do not overlap, so a transposed kind is refused.
LENGTH_CM = {"outdoor": (9500, 11000), "indoor": (7500, 9400), "rink": (4000, 6500)}
WIDTH_CM = {"outdoor": (6000, 6500), "indoor": (4500, 5900), "rink": (2500, 4400)}
CAPACITY = {"outdoor": (22, 36), "indoor": (22, 32), "rink": (12, 20)}
# A raised ball in an arena needs headroom; an outdoor or
# rink sheet records no ceiling at all.
INDOOR_CEILING_CM = (600, 1500)
# Past this declared wind a light ball will not run true
# on open ice.
MAX_WIND_KNOTS = 25
# Nobody under eight plays; under-fourteens play shorter
# halves under a named coach, and every under-eighteen
# player wears a helmet. Zero declares no youngest player.
MINIMUM_AGE = 8
JUNIOR_AGE = 14
HELMET_AGE = 18
# A game window holds the game clock plus breaks and
# resurfacing: twenty minutes around a match, thirty
# around a tournament.
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {
    "eleven-a-side": 22,
    "seven-a-side": 14,
    "rink-bandy": 12,
    "skills-practice": 1,
}
MAXIMUM_PLAYERS = {"rink-bandy": 16}
HALF_MINUTES = (20, 25, 30, 35, 40, 45)

_VENUE = venue_bookings.bind_venue(
    "bandy",
    "rink",
    5,
    hire="ball stick helmet bib skate keeper_kit=Goalkeeper_kit_hire",
    kinds=RINK_KINDS,
    venue_table="bandy_rinks",
    choices={"surface": SURFACES, "format": FORMATS, "purpose": PURPOSES, "division": DIVISIONS},
)


def create_rink(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    surface: str = "artificial-ice",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    goals: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    penalty_boxes: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    goal_nets: bool = False,
    boards: bool = False,
    resurfacer: bool = False,
    balls_available: int = 0,
    stick_sets: int = 0,
    helmet_sets: int = 0,
    bib_sets: int = 0,
    skate_pairs: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ball_cents: int = 0,
    stick_cents: int = 0,
    helmet_cents: int = 0,
    bib_cents: int = 0,
    skate_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_surface = validate.require_choices(
        kind=(kind, RINK_KINDS), surface=(surface, SURFACES)
    )
    # Natural ice is frozen outdoors; synthetic ice is laid
    # under a roof or on the small sheet, never across a
    # full outdoor rink.
    if clean_surface == "natural-ice" and clean_kind == "indoor":
        raise ValidationError(
            "bandy_natural_ice_needs_outdoor",
            "a natural-ice bandy rink is an outdoor or rink sheet",
        )
    if clean_surface == "synthetic-ice" and clean_kind == "outdoor":
        raise ValidationError(
            "bandy_synthetic_ice_needs_small_rink",
            "a synthetic-ice bandy rink is an indoor or rink sheet",
        )
    _VENUE.require_kind_range(clean_kind, "capacity", capacity, CAPACITY)
    _VENUE.require_kind_range(clean_kind, "length_cm", length_cm, LENGTH_CM)
    _VENUE.require_kind_range(clean_kind, "width_cm", width_cm, WIDTH_CM)
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_kind != "rink" and goals != 2:
        raise ValidationError(
            "invalid_bandy_goals",
            f"an {clean_kind} bandy rink carries 2 goals, not {goals}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_ranges(
        spectator_seats=(spectator_seats, 0, MAX_SPECTATOR_SEATS),
        changing_rooms=(changing_rooms, 0, MAX_CHANGING_ROOMS),
        penalty_boxes=(penalty_boxes, 0, MAX_PENALTY_BOXES),
        balls_available=(balls_available, 0, MAX_BALLS),
        keeper_kits=(keeper_kits, 0, MAX_KEEPER_KITS),
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags(
        scoreboard=scoreboard, goal_nets=goal_nets, boards=boards, resurfacer=resurfacer
    )
    # The small sheet keeps the ball in play with boards all
    # round; a rink-bandy rink without them is not built.
    if clean_kind == "rink" and not boards:
        raise ValidationError(
            "bandy_rink_needs_boards",
            "a rink-bandy rink is boarded all round",
        )
    _VENUE.require_inventories(
        capacity,
        stick_sets=stick_sets,
        helmet_sets=helmet_sets,
        bib_sets=bib_sets,
        skate_pairs=skate_pairs,
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind surface:clean_surface length_cm width_cm "
        "ceiling_cm goals spectator_seats changing_rooms penalty_boxes "
        "floodlit scoreboard goal_nets boards resurfacer balls_available "
        "stick_sets helmet_sets bib_sets skate_pairs keeper_kits",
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
    format: str = "eleven-a-side",
    purpose: str = "match",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    linesman: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 45,
    extra_time_minutes: int = 0,
    penalty_strokes: bool = False,
    sin_bin: bool = False,
    ice_resurfaced: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    balls_used: int = 1,
    sticks_used: int = 0,
    helmets_used: int = 0,
    bibs_used: int = 0,
    skates_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = validate.require_choices(
        format=(format, FORMATS),
        purpose=(purpose, PURPOSES),
        division=(division, DIVISIONS),
        level=(level, venue_common.LEVELS),
    )
    clean_coach, clean_referee, clean_linesman = _VENUE.optional_names(
        coach=coach, referee=referee, linesman=linesman
    )
    _VENUE.require_flags(
        penalty_strokes=penalty_strokes, sin_bin=sin_bin, ice_resurfaced=ice_resurfaced
    )
    if clean_format == "skills-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "bandy_skills_practice_not_competitive",
            f"skills practice is not a {clean_purpose}; "
            "declare eleven-a-side, seven-a-side or rink-bandy",
        )
    _VENUE.require_coaching_coach(clean_purpose, clean_coach)
    _VENUE.require_advanced_coach(clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, linesman=(clean_linesman, ("tournament",))
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(
        players,
        clean_format,
        minimum=MINIMUM_PLAYERS[clean_format],
        maximum=MAXIMUM_PLAYERS.get(clean_format),
    )
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_range(halves, 1, 2, "halves")
    if clean_purpose in {"match", "tournament"} and halves != 2:
        raise ValidationError(
            "invalid_bandy_halves",
            f"a bandy {clean_purpose} is two halves, not {halves}",
        )
    _VENUE.require_range(half_minutes, 20, 45, "half_minutes")
    if half_minutes not in HALF_MINUTES:
        raise ValidationError(
            "invalid_bandy_half_minutes",
            f"a bandy half is 20, 25, 30, 35, 40 or 45 minutes, not {half_minutes}",
        )
    # The senior eleven-a-side game plays long halves, the
    # women's game forty, seven-a-side, rink bandy and
    # juniors shorter.
    if (
        clean_format == "eleven-a-side"
        and clean_purpose in {"match", "tournament"}
        and half_minutes < 40
    ):
        raise ValidationError(
            "invalid_bandy_half_minutes",
            f"an eleven-a-side {clean_purpose} plays 40 or 45 minute "
            f"halves, not {half_minutes}",
        )
    if clean_division == "women" and clean_purpose in {"match", "tournament"} and half_minutes > 40:
        raise ValidationError(
            "invalid_bandy_half_minutes",
            f"a women's {clean_purpose} plays at most 40 minute " f"halves, not {half_minutes}",
        )
    if clean_format in {"seven-a-side", "rink-bandy"} and half_minutes > 30:
        raise ValidationError(
            "invalid_bandy_half_minutes",
            f"a {clean_format} half is at most 30 minutes, not {half_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and half_minutes > 25:
        raise ValidationError(
            "invalid_bandy_half_minutes",
            f"under-{JUNIOR_AGE} halves are at most 25 minutes, not {half_minutes}",
        )
    if clean_division == "junior" and half_minutes > 30:
        raise ValidationError(
            "invalid_bandy_half_minutes",
            f"a junior half is at most 30 minutes, not {half_minutes}",
        )
    _VENUE.require_range(extra_time_minutes, 0, 20, "extra_time_minutes")
    if extra_time_minutes not in {0, 10, 20}:
        raise ValidationError(
            "invalid_bandy_extra_time_minutes",
            f"bandy extra time is 0, 10 or 20 minutes, not {extra_time_minutes}",
        )
    if extra_time_minutes and clean_purpose != "tournament":
        raise ValidationError(
            "bandy_extra_time_needs_tournament",
            f"extra time is played in a tournament, not a {clean_purpose}",
        )
    # Penalty strokes settle a tournament tie after extra
    # time, never instead of it and never in a friendly.
    if penalty_strokes and clean_purpose != "tournament":
        raise ValidationError(
            "bandy_penalty_strokes_need_tournament",
            f"penalty strokes settle a tournament, not a {clean_purpose}",
        )
    if penalty_strokes and not extra_time_minutes:
        raise ValidationError(
            "bandy_penalty_strokes_need_extra_time",
            "penalty strokes follow declared extra time",
        )
    # A timed suspension is served in a competitive game,
    # in a penalty box the rink actually carries.
    if sin_bin and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "bandy_sin_bin_competitive",
            f"a sin bin is served in a match or tournament, not a {clean_purpose}",
        )
    if clean_purpose in {"match", "tournament"} and not ice_resurfaced:
        raise ValidationError(
            "bandy_match_needs_resurfaced_ice",
            f"a bandy {clean_purpose} is played on resurfaced ice",
        )
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    if clean_format != "skills-practice" and goals_used != 2:
        raise ValidationError(
            "invalid_bandy_goals_used",
            f"bandy {clean_format} uses 2 goals, not {goals_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(balls_used, 1, MAX_BALLS_USED, "balls_used")
    if clean_purpose in {"match", "tournament"} and balls_used < 2:
        raise ValidationError(
            "bandy_match_needs_balls",
            "a bandy match or tournament keeps at least 2 balls in play",
        )
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    if clean_purpose in {"match", "tournament"} and keeper_kits_used < 2:
        raise ValidationError(
            "bandy_match_needs_keeper_kits",
            "a bandy match or tournament kits both goalkeepers",
        )
    if clean_format == "skills-practice" and keeper_kits_used > 2:
        raise ValidationError(
            "invalid_bandy_keeper_kits_used",
            f"skills practice kits at most 2 goalkeepers, not {keeper_kits_used}",
        )
    _VENUE.require_used(
        players,
        "players",
        sticks=sticks_used,
        helmets=helmets_used,
        bibs=bibs_used,
        skates=skates_used,
    )
    # Every outfield player carries a stick and the two
    # goalkeepers play without one, and every competitive
    # player is helmeted on the ice.
    if clean_purpose in {"match", "tournament"} and sticks_used != players - 2:
        raise ValidationError(
            "bandy_match_needs_sticks",
            f"every outfield player in a bandy {clean_purpose} carries a "
            f"stick and the goalkeepers play without one: "
            f"{sticks_used} for {players} players",
        )
    if clean_purpose in {"match", "tournament"} and helmets_used < players:
        raise ValidationError(
            "bandy_match_needs_helmets",
            f"every player in a bandy {clean_purpose} wears a helmet: "
            f"{helmets_used} for {players} players",
        )
    if 0 < youngest_age < HELMET_AGE and helmets_used < players:
        raise ValidationError(
            "bandy_junior_needs_helmets",
            f"every under-{HELMET_AGE} bandy player wears a helmet: "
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
        f"{halves}x{half_minutes}-minute bandy",
    )
    with store.write_transaction(conn):
        rink = _VENUE.fetch_bookable(conn, rink_id, customer_id)
        kind = str(rink["kind"])
        if clean_format in {"eleven-a-side", "seven-a-side"} and kind == "rink":
            raise ValidationError(
                "bandy_format_needs_full_ice",
                f"rink {rink['code']} is a rink-bandy sheet; "
                f"{clean_format} needs the outdoor or indoor ice",
            )
        if clean_format == "rink-bandy" and kind != "rink":
            raise ValidationError(
                "bandy_rink_bandy_needs_rink",
                f"rink {rink['code']} is an {kind} rink; "
                "rink bandy is played on the small boarded sheet",
            )
        _VENUE.require_room_for(rink, players, "players")
        if goals_used > store.as_int(rink["goals"]):
            raise ValidationError(
                "bandy_goals_beyond_rink",
                f"rink {rink['code']} carries {rink['goals']} goal(s), " f"not {goals_used}",
            )
        _VENUE.require_fitting(rink, clean_purpose, "scoreboard")
        _VENUE.require_fitting(rink, clean_purpose, "goal_nets")
        if ice_resurfaced and not store.as_int(rink["resurfacer"]):
            raise ValidationError(
                "bandy_resurfaced_needs_resurfacer",
                f"rink {rink['code']} has no ice resurfacer",
            )
        if sin_bin and not store.as_int(rink["penalty_boxes"]):
            raise ValidationError(
                "bandy_sin_bin_needs_penalty_box",
                f"rink {rink['code']} has no penalty box for a sin bin",
            )
        _VENUE.require_wind(rink, wind_knots, MAX_WIND_KNOTS)
        _VENUE.require_daylight(rink, starts_at, ends_at)
        _VENUE.require_held(
            rink,
            balls=(balls_used, "balls_available"),
            sticks=(sticks_used, "stick_sets"),
            helmets=(helmets_used, "helmet_sets"),
            bibs=(bibs_used, "bib_sets"),
            skates=(skates_used, "skate_pairs"),
            keeper_kits=(keeper_kits_used, "keeper_kits"),
        )
        return _VENUE.book_from(
            locals(),
            rink,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee linesman:clean_linesman youngest_age halves "
            "half_minutes extra_time_minutes penalty_strokes sin_bin "
            "ice_resurfaced goals_used wind_knots balls_used sticks_used "
            "helmets_used bibs_used skates_used keeper_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def bandy_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        count="rinks",
        venue_by="kind surface",
        flagged="floodlit scoreboard goal_nets boards resurfacer",
        venue_sums="goals spectator_seats changing_rooms penalty_boxes "
        "balls_available stick_sets helmet_sets bib_sets skate_pairs keeper_kits",
        booking_sums="players:guests balls_used sticks_used helmets_used "
        "bibs_used skates_used keeper_kits_used",
        booking_by="format purpose division level",
    )
