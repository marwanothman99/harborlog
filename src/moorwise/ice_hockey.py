"""Marina ice hockey rink bookings.

Exclusive half-open rink hire with size, format, period, checking,
official, equipment, deposit and invoice gates. Shared venue mechanics
live in ``venue_common``; this module carries the ice hockey names,
codes, rink-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
FORMATS = ("six-a-side", "three-on-three", "goalie-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 5000
MAX_CHANGING_ROOMS = 8
MAX_PENALTY_BOXES = 2
MAX_PUCKS = 48
MAX_PUCKS_USED = 24
MAX_KEEPER_KITS = 4
LENGTH_CM = {"championship": (5600, 6100), "standard": (4500, 5500), "training": (3000, 4400)}
WIDTH_CM = {"championship": (2600, 3000), "standard": (2200, 2500), "training": (1500, 2100)}
CAPACITY = {"championship": (24, 40), "standard": (18, 32), "training": (10, 24)}
INDOOR_CEILING_CM = (600, 1500)
MAX_WIND_KNOTS = 25
MINIMUM_AGE = 6
JUNIOR_AGE = 12
CHECKING_AGE = 18
HELMET_AGE = 18
MASTERS_AGE = 35
MATCH_BREAKS = timedelta(minutes=30)
TOURNAMENT_BREAKS = timedelta(minutes=40)
MINIMUM_PLAYERS = {"six-a-side": 12, "three-on-three": 6, "goalie-practice": 1}
MAXIMUM_PLAYERS = {"three-on-three": 18}
PERIOD_MINUTES = (12, 15, 20)

_VENUE = venue_bookings.bind_venue(
    "ice_hockey",
    "rink",
    5,
    hire="puck stick helmet glove skate pad keeper_kit=Goalkeeper_kit_hire",
    kinds=RINK_KINDS,
    venue_table="ice_hockey_rinks",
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
    glass: bool = False,
    resurfacer: bool = False,
    pucks_available: int = 0,
    stick_sets: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    skate_pairs: int = 0,
    pad_sets: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    puck_cents: int = 0,
    stick_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    skate_cents: int = 0,
    pad_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    if clean_surface == "natural-ice" and clean_kind == "indoor":
        raise ValidationError(
            "ice_hockey_natural_ice_needs_outdoor",
            "a natural-ice hockey rink is an outdoor sheet",
        )
    if clean_surface == "synthetic-ice" and clean_size == "championship":
        raise ValidationError(
            "ice_hockey_synthetic_ice_needs_small_rink",
            "a synthetic-ice hockey rink is a standard or training sheet",
        )
    _VENUE.require_kind_ranges(
        clean_size, locals(), capacity=CAPACITY, length_cm=LENGTH_CM, width_cm=WIDTH_CM
    )
    _VENUE.require_range(goals, 1, 2, "goals")
    if clean_size != "training" and goals != 2:
        raise ValidationError(
            "invalid_ice_hockey_goals",
            f"a {clean_size} ice hockey rink carries 2 goals, not {goals}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_capped(
        locals(),
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        penalty_boxes=MAX_PENALTY_BOXES,
        pucks_available=MAX_PUCKS,
        keeper_kits=MAX_KEEPER_KITS,
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags_from(locals(), "scoreboard goal_nets boards glass resurfacer")
    if clean_size != "training" and not boards:
        raise ValidationError(
            "ice_hockey_rink_needs_boards",
            f"a {clean_size} ice hockey rink is boarded all round",
        )
    if glass and not boards:
        raise ValidationError(
            "ice_hockey_glass_needs_boards",
            "rink glass stands on boards",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "stick_sets helmet_sets glove_sets skate_pairs pad_sets"
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm goals spectator_seats "
        "changing_rooms penalty_boxes floodlit scoreboard goal_nets "
        "boards glass resurfacer pucks_available stick_sets helmet_sets "
        "glove_sets skate_pairs pad_sets keeper_kits",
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
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    linesman: str = "",
    youngest_age: int = 0,
    periods: int = 3,
    period_minutes: int = 20,
    overtime_minutes: int = 0,
    penalty_shootout: bool = False,
    body_checking: bool = False,
    ice_resurfaced: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    pucks_used: int = 1,
    sticks_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    skates_used: int = 0,
    pads_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_linesman = _VENUE.optional_names_from(
        locals(), "coach referee linesman"
    )
    _VENUE.require_flags_from(locals(), "penalty_shootout body_checking ice_resurfaced")
    if clean_format == "goalie-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "ice_hockey_goalie_practice_not_competitive",
            f"goalie practice is not a {clean_purpose}; " "declare six-a-side or three-on-three",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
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
    _VENUE.require_masters_division(clean_division, youngest_age, MASTERS_AGE)
    _VENUE.require_segments(clean_purpose, periods, "periods", 3)
    _VENUE.require_segment_minutes(period_minutes, "period", PERIOD_MINUTES)
    if (
        clean_format == "six-a-side"
        and clean_purpose in {"match", "tournament"}
        and clean_division != "junior"
        and period_minutes != 20
    ):
        raise ValidationError(
            "invalid_ice_hockey_period_minutes",
            f"a six-a-side {clean_purpose} plays 20 minute " f"periods, not {period_minutes}",
        )
    if clean_format == "three-on-three" and period_minutes > 15:
        raise ValidationError(
            "invalid_ice_hockey_period_minutes",
            f"a three-on-three period is at most 15 minutes, not {period_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and period_minutes > 12:
        raise ValidationError(
            "invalid_ice_hockey_period_minutes",
            f"under-{JUNIOR_AGE} periods are at most 12 minutes, not {period_minutes}",
        )
    if clean_division == "junior" and period_minutes > 15:
        raise ValidationError(
            "invalid_ice_hockey_period_minutes",
            f"a junior period is at most 15 minutes, not {period_minutes}",
        )
    _VENUE.require_extra_time(clean_purpose, overtime_minutes, (0, 5, 10), kind="overtime")
    _VENUE.require_shootout(clean_purpose, penalty_shootout, overtime_minutes, kind="overtime")
    if body_checking and clean_purpose not in {"match", "tournament"}:
        raise ValidationError(
            "ice_hockey_checking_competitive",
            f"body checking is played in a match or tournament, not a {clean_purpose}",
        )
    if body_checking and clean_division in {"women", "junior"}:
        raise ValidationError(
            "ice_hockey_checking_division",
            f"the {clean_division} game is played without body checking",
        )
    if body_checking and 0 < youngest_age < CHECKING_AGE:
        raise ValidationError(
            "ice_hockey_checking_age",
            f"under-{CHECKING_AGE} players play without body checking",
        )
    _VENUE.require_resurfaced_ice(clean_purpose, ice_resurfaced)
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    _VENUE.require_goals_used(
        clean_format, goals_used, 1 if clean_format == "goalie-practice" else 2
    )
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60), pucks_used=(1, MAX_PUCKS_USED))
    _VENUE.require_match_balls(clean_purpose, pucks_used, 3, item="pucks")
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    _VENUE.require_keeper_kits(clean_purpose, clean_format, keeper_kits_used, "goalie-practice")
    _VENUE.require_used_from(players, "players", locals(), "sticks helmets gloves skates pads")
    _VENUE.require_player_equipment(
        clean_purpose,
        players,
        locals(),
        sticks="carries a stick",
        skates="wears skates",
        helmets="wears a helmet",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, players)
    _VENUE.require_game_window(
        locals(),
        clean_purpose,
        periods * period_minutes + overtime_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{periods}x{period_minutes}-minute ice hockey",
    )
    with _VENUE.bookable(conn, rink_id, customer_id) as rink:
        size = str(rink["rink_size"])
        if clean_format == "six-a-side" and size == "training":
            raise ValidationError(
                "ice_hockey_format_needs_full_ice",
                f"rink {rink['code']} is a training sheet; "
                "six-a-side needs championship or standard ice",
            )
        if clean_format == "three-on-three" and size == "championship":
            raise ValidationError(
                "ice_hockey_three_on_three_needs_small_ice",
                f"rink {rink['code']} is a championship rink; "
                "three-on-three is played on standard or training ice",
            )
        _VENUE.require_room_for(rink, players, "players")
        if goals_used > store.as_int(rink["goals"]):
            raise ValidationError(
                "ice_hockey_goals_beyond_rink",
                f"rink {rink['code']} carries {rink['goals']} goal(s), " f"not {goals_used}",
            )
        _VENUE.require_fittings(rink, clean_purpose, "scoreboard goal_nets")
        _VENUE.require_declared_fitting(
            rink,
            ice_resurfaced,
            "resurfacer",
            "resurfaced_needs_resurfacer",
            "ice resurfacer",
        )
        _VENUE.require_declared_fitting(
            rink,
            body_checking,
            "boards",
            "checking_needs_boards",
            "boards for body checking",
        )
        _VENUE.require_declared_fitting(
            rink, body_checking, "glass", "checking_needs_glass", "glass for body checking"
        )
        _VENUE.require_declared_fitting(
            rink,
            body_checking,
            "penalty_boxes",
            "checking_needs_penalty_box",
            "penalty box for body checking",
        )
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            rink,
            locals(),
            "pucks:pucks_available sticks:stick_sets helmets:helmet_sets gloves:glove_sets "
            "skates:skate_pairs pads:pad_sets keeper_kits:keeper_kits",
        )
        return _VENUE.book_from(
            locals(),
            rink,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee linesman:clean_linesman youngest_age "
            "periods period_minutes overtime_minutes penalty_shootout "
            "body_checking ice_resurfaced goals_used wind_knots pucks_used "
            "sticks_used helmets_used gloves_used skates_used pads_used "
            "keeper_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def ice_hockey_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard goal_nets boards glass resurfacer",
        venue_sums="goals spectator_seats changing_rooms penalty_boxes "
        "pucks_available stick_sets helmet_sets glove_sets skate_pairs "
        "pad_sets keeper_kits",
        booking_sums="players:guests pucks_used sticks_used helmets_used "
        "gloves_used skates_used pads_used keeper_kits_used",
        booking_by="format purpose division level",
    )
