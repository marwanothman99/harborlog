"""Marina ringette rink bookings.

Exclusive half-open rink hire with size, format, half,
shot-clock, free-play-line, official, equipment, deposit
and invoice gates. Shared venue mechanics live in
``venue_common``; this module carries the ringette names,
codes, rink-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
SURFACES = ("natural-ice", "artificial-ice", "synthetic-ice")
FORMATS = ("six-a-side", "four-a-side", "goalkeeper-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 2000
MAX_CHANGING_ROOMS = 8
MAX_PENALTY_BOXES = 2
MAX_RINGS = 36
MAX_RINGS_USED = 12
MAX_KEEPER_KITS = 4
SHAPES = {
    "championship": ((24, 36), (5600, 6400), (2400, 2800), (2, 2)),
    "standard": ((16, 28), (4400, 5500), (2000, 2300), (2, 2)),
    "training": ((8, 20), (3000, 4300), (1500, 1900), (1, 2)),
}
INDOOR_CEILING_CM = (600, 1500)
MAX_WIND_KNOTS = 25
MINIMUM_AGE = 6
JUNIOR_AGE = 12
HELMET_AGE = 18
MASTERS_AGE = 35
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"six-a-side": 12, "four-a-side": 8, "goalkeeper-practice": 1}
GOALS_USED = {"six-a-side": 2, "four-a-side": 2, "goalkeeper-practice": 1}
HALF_MINUTES = (15, 18, 20, 25)
EXTRA_TIME_MINUTES = (0, 5, 10)
SHOT_CLOCK_SECONDS = 30

_VENUE = venue_bookings.bind_venue(
    "ringette",
    "rink",
    4,
    hire="ring stick skate helmet glove bib keeper_kit=Goalkeeper_kit_hire",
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
    shot_clock: bool = False,
    goal_nets: bool = False,
    boards: bool = False,
    free_play_lines: bool = False,
    resurfacer: bool = False,
    rings_available: int = 0,
    stick_sets: int = 0,
    skate_pairs: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    bib_sets: int = 0,
    keeper_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ring_cents: int = 0,
    stick_cents: int = 0,
    skate_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    bib_cents: int = 0,
    keeper_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    if clean_surface == "natural-ice" and clean_kind == "indoor":
        raise ValidationError(
            "ringette_natural_ice_needs_outdoor", "a natural-ice ringette rink is an outdoor rink"
        )
    if clean_surface == "synthetic-ice" and clean_size == "championship":
        raise ValidationError(
            "ringette_synthetic_ice_needs_small_rink",
            "a synthetic-ice ringette rink is a standard or training rink",
        )
    capacity_range, length_range, width_range, goal_range = SHAPES[clean_size]
    _VENUE.require_ranges_from(
        locals(),
        capacity=capacity_range,
        length_cm=length_range,
        width_cm=width_range,
        goals=goal_range,
    )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_capped(
        locals(),
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        penalty_boxes=MAX_PENALTY_BOXES,
        rings_available=MAX_RINGS,
        keeper_kits=MAX_KEEPER_KITS,
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags_from(
        locals(), "scoreboard shot_clock goal_nets boards free_play_lines resurfacer"
    )
    if clean_size != "training" and not boards:
        raise ValidationError(
            "ringette_rink_needs_boards",
            f"a {clean_size} ringette rink is boarded all round",
        )
    for fitted, error_code, message in (
        (
            shot_clock,
            "ringette_shot_clock_needs_scoreboard",
            "a ringette shot clock is timed from a scoreboard",
        ),
        (
            bool(penalty_boxes),
            "ringette_penalty_boxes_need_scoreboard",
            "ringette penalty boxes are timed from a scoreboard",
        ),
    ):
        if fitted and not scoreboard:
            raise ValidationError(error_code, message)
    _VENUE.require_inventories_from(
        capacity, locals(), "stick_sets skate_pairs helmet_sets glove_sets bib_sets"
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm goals spectator_seats "
        "changing_rooms penalty_boxes floodlit scoreboard shot_clock "
        "goal_nets boards free_play_lines resurfacer rings_available "
        "stick_sets skate_pairs helmet_sets glove_sets bib_sets keeper_kits",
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
    division: str = "women",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    halves: int = 2,
    half_minutes: int = 20,
    extra_time_minutes: int = 0,
    penalty_shootout: bool = False,
    shot_clock_seconds: int = SHOT_CLOCK_SECONDS,
    free_play_lines: bool = False,
    sin_bin: bool = False,
    ice_resurfaced: bool = False,
    goals_used: int = 2,
    wind_knots: int = 0,
    rings_used: int = 1,
    sticks_used: int = 0,
    skates_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    bibs_used: int = 0,
    keeper_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_second = _VENUE.optional_names_from(
        locals(), "coach referee second_referee"
    )
    _VENUE.require_flags_from(locals(), "penalty_shootout free_play_lines sin_bin ice_resurfaced")
    if clean_format == "goalkeeper-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "ringette_goalkeeper_practice_not_competitive",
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
    competitive = clean_purpose in {"match", "tournament"}
    for bad, message in (
        (
            clean_format == "six-a-side"
            and competitive
            and not 0 < youngest_age < JUNIOR_AGE
            and half_minutes < 20,
            f"a six-a-side {clean_purpose} plays 20 or 25 minute halves",
        ),
        (
            clean_format == "four-a-side" and half_minutes > 18,
            "a four-a-side half is at most 18 minutes",
        ),
        (
            clean_format == "goalkeeper-practice" and half_minutes > 15,
            "a goalkeeper-practice half is 15 minutes",
        ),
        (
            0 < youngest_age < JUNIOR_AGE and half_minutes > 15,
            f"under-{JUNIOR_AGE} halves are at most 15 minutes",
        ),
        (clean_division == "junior" and half_minutes > 18, "a junior half is at most 18 minutes"),
    ):
        if bad:
            raise ValidationError("invalid_ringette_half_minutes", f"{message}, not {half_minutes}")
    _VENUE.require_extra_time(clean_purpose, extra_time_minutes, EXTRA_TIME_MINUTES)
    _VENUE.require_shootout(clean_purpose, penalty_shootout, extra_time_minutes)
    _VENUE.require_range(shot_clock_seconds, 0, SHOT_CLOCK_SECONDS, "shot_clock_seconds")
    if shot_clock_seconds not in {0, SHOT_CLOCK_SECONDS}:
        raise ValidationError(
            "invalid_ringette_shot_clock_seconds",
            f"the ringette shot clock is {SHOT_CLOCK_SECONDS} seconds "
            f"or none, not {shot_clock_seconds}",
        )
    for bad, error_code, message in (
        (
            competitive and shot_clock_seconds != SHOT_CLOCK_SECONDS,
            "ringette_match_needs_shot_clock",
            f"a ringette {clean_purpose} is played to the "
            f"{SHOT_CLOCK_SECONDS}-second shot clock",
        ),
        (
            competitive and not free_play_lines,
            "ringette_match_needs_free_play_lines",
            f"a ringette {clean_purpose} is played over marked free-play lines",
        ),
        (
            sin_bin and not competitive,
            "ringette_sin_bin_competitive",
            f"a sin bin is served in a match or tournament, not a {clean_purpose}",
        ),
        (
            competitive and not ice_resurfaced,
            "ringette_match_needs_resurfaced_ice",
            f"a ringette {clean_purpose} is played on resurfaced ice",
        ),
    ):
        if bad:
            raise ValidationError(error_code, message)
    _VENUE.require_range(goals_used, 1, 2, "goals_used")
    _VENUE.require_goals_used(clean_format, goals_used, GOALS_USED[clean_format])
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60), rings_used=(1, MAX_RINGS_USED))
    _VENUE.require_match_balls(clean_purpose, rings_used, item="rings")
    _VENUE.require_range(keeper_kits_used, 0, MAX_KEEPER_KITS, "keeper_kits_used")
    _VENUE.require_keeper_kits(clean_purpose, clean_format, keeper_kits_used, "goalkeeper-practice")
    _VENUE.require_used_from(players, "players", locals(), "sticks skates helmets gloves bibs")
    if clean_purpose in {"match", "tournament"}:
        for used, error_code, verb in (
            (sticks_used, "ringette_match_needs_sticks", "carries a stick"),
            (skates_used, "ringette_match_needs_skates", "skates"),
            (helmets_used, "ringette_match_needs_helmets", "wears a helmet"),
        ):
            if used < players:
                raise ValidationError(
                    error_code,
                    f"every player in a ringette {clean_purpose} {verb}: "
                    f"{used} for {players} players",
                )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, players)
    _VENUE.require_game_window(
        locals(),
        clean_purpose,
        halves * half_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{halves}x{half_minutes}-minute ringette",
    )
    with _VENUE.bookable(conn, rink_id, customer_id) as rink:
        size = str(rink["rink_size"])
        wrong_ice = {
            "six-a-side": (
                {"training"},
                "ringette_format_needs_full_ice",
                "six-a-side needs the championship or standard ice",
            ),
            "four-a-side": (
                {"championship"},
                "ringette_format_needs_small_ice",
                "four-a-side is played on the standard or training ice",
            ),
            "goalkeeper-practice": (
                {"championship", "standard"},
                "ringette_goalkeeper_practice_needs_training",
                "goalkeeper practice is played on the training ice",
            ),
        }[clean_format]
        if size in wrong_ice[0]:
            raise ValidationError(
                wrong_ice[1], f"rink {rink['code']} is a {size} rink; {wrong_ice[2]}"
            )
        _VENUE.require_room_for(rink, players, "players")
        if goals_used > store.as_int(rink["goals"]):
            raise ValidationError(
                "ringette_goals_beyond_rink",
                f"rink {rink['code']} carries {rink['goals']} goal(s), not {goals_used}",
            )
        _VENUE.require_fittings(rink, clean_purpose, "scoreboard goal_nets")
        for asked, column, error_code, message in (
            (
                bool(shot_clock_seconds),
                "shot_clock",
                "ringette_shot_clock_beyond_rink",
                "has no shot clock",
            ),
            (
                free_play_lines,
                "free_play_lines",
                "ringette_free_play_lines_beyond_rink",
                "has no marked free-play lines",
            ),
            (
                ice_resurfaced,
                "resurfacer",
                "ringette_resurfaced_needs_resurfacer",
                "has no ice resurfacer",
            ),
            (
                sin_bin,
                "penalty_boxes",
                "ringette_sin_bin_needs_penalty_box",
                "has no penalty box for a sin bin",
            ),
        ):
            if asked and not store.as_int(rink[column]):
                raise ValidationError(error_code, f"rink {rink['code']} {message}")
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            rink,
            locals(),
            "rings:rings_available sticks:stick_sets skates:skate_pairs helmets:helmet_sets "
            "gloves:glove_sets bibs:bib_sets keeper_kits:keeper_kits",
        )
        return _VENUE.book_from(
            locals(),
            rink,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee second_referee:clean_second youngest_age "
            "halves half_minutes extra_time_minutes penalty_shootout "
            "shot_clock_seconds free_play_lines sin_bin ice_resurfaced "
            "goals_used wind_knots rings_used sticks_used skates_used "
            "helmets_used gloves_used bibs_used keeper_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def ringette_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard shot_clock goal_nets boards " "free_play_lines resurfacer",
        venue_sums="goals spectator_seats changing_rooms penalty_boxes "
        "rings_available stick_sets skate_pairs helmet_sets glove_sets "
        "bib_sets keeper_kits",
        booking_sums="players:guests rings_used sticks_used skates_used "
        "helmets_used gloves_used bibs_used keeper_kits_used",
        booking_by="format purpose division level",
    )
