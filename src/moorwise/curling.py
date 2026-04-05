"""Marina curling sheet bookings.

Exclusive half-open sheet hire with size, format, end, official,
equipment, deposit and invoice gates. Shared venue mechanics live
in ``venue_common``; this module carries the curling names, codes,
sheet-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.errors import ValidationError

SHEET_KINDS = ("indoor", "outdoor")
SHEET_SIZES = ("championship", "standard", "training")
SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
FORMATS = ("four-a-side", "mixed-doubles", "delivery-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 2000
MAX_CHANGING_ROOMS = 8
MAX_STONES = 32
INDOOR_CEILING_CM = (500, 1500)
MAX_WIND_KNOTS = 20
MINIMUM_AGE = 6
JUNIOR_AGE = 12
HELMET_AGE = 12
MASTERS_AGE = 35
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"four-a-side": 8, "mixed-doubles": 4, "delivery-practice": 1}
MAXIMUM_PLAYERS = {"mixed-doubles": 4}
END_MINUTES = (12, 15, 18)
COMPETITIVE_STONES = {"four-a-side": 16, "mixed-doubles": 12}
LENGTH_CM = {"championship": (4400, 4600), "standard": (3600, 4300), "training": (2400, 3500)}
WIDTH_CM = {"championship": (440, 520), "standard": (380, 430), "training": (300, 370)}
CAPACITY = {"championship": (16, 24), "standard": (12, 20), "training": (8, 16)}

_VENUE = venue_bookings.bind_venue(
    "curling",
    "sheet",
    5,
    hire="stone broom shoe slider gripper stabilizer helmet",
    kinds=SHEET_KINDS,
    venue_table="curling_sheets",
    choices={
        "sheet_size": SHEET_SIZES,
        "surface": SURFACES,
        "format": FORMATS,
        "purpose": PURPOSES,
        "division": DIVISIONS,
    },
)


def create_sheet(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    sheet_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    houses: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    pebbler: bool = False,
    hacks: bool = False,
    stones_available: int = 0,
    broom_sets: int = 0,
    shoe_pairs: int = 0,
    slider_sets: int = 0,
    gripper_sets: int = 0,
    stabilizer_sets: int = 0,
    helmet_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    stone_cents: int = 0,
    broom_cents: int = 0,
    shoe_cents: int = 0,
    slider_cents: int = 0,
    gripper_cents: int = 0,
    stabilizer_cents: int = 0,
    helmet_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(
        locals(), "kind sheet_size surface"
    )
    if clean_surface == "natural-ice" and clean_kind == "indoor":
        raise ValidationError(
            "curling_natural_ice_needs_outdoor",
            "a natural-ice curling sheet is an outdoor sheet",
        )
    if clean_surface == "synthetic-ice" and clean_size == "championship":
        raise ValidationError(
            "curling_synthetic_ice_needs_small_sheet",
            "a synthetic-ice curling sheet is a standard or training sheet",
        )
    _VENUE.require_kind_ranges(
        clean_size, locals(), capacity=CAPACITY, length_cm=LENGTH_CM, width_cm=WIDTH_CM
    )
    _VENUE.require_range(houses, 1, 2, "houses")
    if clean_size != "training" and houses != 2:
        raise ValidationError(
            "invalid_curling_houses",
            f"a {clean_size} curling sheet carries 2 houses, not {houses}",
        )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_capped(
        locals(),
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        stones_available=MAX_STONES,
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags_from(locals(), "scoreboard pebbler hacks")
    if clean_size != "training" and not hacks:
        raise ValidationError(
            "curling_sheet_needs_hacks",
            f"a {clean_size} curling sheet is played from hacks at both ends",
        )
    _VENUE.require_inventories_from(
        capacity,
        locals(),
        "broom_sets shoe_pairs slider_sets gripper_sets stabilizer_sets helmet_sets",
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind sheet_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm houses spectator_seats "
        "changing_rooms floodlit scoreboard pebbler hacks stones_available "
        "broom_sets shoe_pairs slider_sets gripper_sets stabilizer_sets helmet_sets",
    )


get_sheet, list_sheets, set_sheet_status = _VENUE.venues()


def book_sheet(
    conn: sqlite3.Connection,
    actor: str,
    *,
    sheet_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "four-a-side",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    umpire: str = "",
    youngest_age: int = 0,
    game_ends: int = 8,
    end_minutes: int = 15,
    extra_ends: int = 0,
    draw_shot: bool = False,
    ice_prepared: bool = False,
    houses_used: int = 2,
    wind_knots: int = 0,
    stones_used: int = 16,
    brooms_used: int = 0,
    shoes_used: int = 0,
    sliders_used: int = 0,
    grippers_used: int = 0,
    stabilizers_used: int = 0,
    helmets_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_umpire = _VENUE.optional_names_from(
        locals(), "coach referee umpire"
    )
    _VENUE.require_flags_from(locals(), "draw_shot ice_prepared")
    if clean_format == "delivery-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "curling_delivery_practice_not_competitive",
            f"delivery practice is not a {clean_purpose}; " "declare four-a-side or mixed-doubles",
        )
    if clean_format == "mixed-doubles" and clean_division not in {"mixed", "junior", "masters"}:
        raise ValidationError(
            "curling_mixed_doubles_division",
            f"mixed doubles is not played in the {clean_division} division",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, umpire=(clean_umpire, ("tournament",))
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
    _VENUE.require_range(game_ends, 1, 10, "ends")
    if clean_purpose in {"match", "tournament"} and game_ends not in {8, 10}:
        raise ValidationError(
            "invalid_curling_ends",
            f"a curling {clean_purpose} is eight or ten ends, not {game_ends}",
        )
    if (
        clean_format == "mixed-doubles"
        and clean_purpose in {"match", "tournament"}
        and game_ends != 8
    ):
        raise ValidationError(
            "invalid_curling_ends",
            f"a mixed-doubles {clean_purpose} is eight ends, not {game_ends}",
        )
    if clean_division == "junior" and game_ends > 8:
        raise ValidationError(
            "invalid_curling_ends",
            f"a junior game is at most eight ends, not {game_ends}",
        )
    if 0 < youngest_age < JUNIOR_AGE and game_ends > 6:
        raise ValidationError(
            "invalid_curling_ends",
            f"an under-{JUNIOR_AGE} game is at most six ends, not {game_ends}",
        )
    _VENUE.require_segment_minutes(end_minutes, "end", END_MINUTES)
    if (
        clean_format == "four-a-side"
        and clean_purpose in {"match", "tournament"}
        and clean_division != "junior"
        and end_minutes < 15
    ):
        raise ValidationError(
            "invalid_curling_end_minutes",
            f"a four-a-side {clean_purpose} end is at least 15 minutes, not {end_minutes}",
        )
    if clean_format == "mixed-doubles" and end_minutes > 15:
        raise ValidationError(
            "invalid_curling_end_minutes",
            f"a mixed-doubles end is at most 15 minutes, not {end_minutes}",
        )
    if clean_division == "junior" and end_minutes > 15:
        raise ValidationError(
            "invalid_curling_end_minutes",
            f"a junior end is at most 15 minutes, not {end_minutes}",
        )
    if 0 < youngest_age < JUNIOR_AGE and end_minutes > 12:
        raise ValidationError(
            "invalid_curling_end_minutes",
            f"an under-{JUNIOR_AGE} end is at most 12 minutes, not {end_minutes}",
        )
    _VENUE.require_range(extra_ends, 0, 1, "extra_ends")
    if extra_ends and clean_purpose != "tournament":
        raise ValidationError(
            "curling_extra_end_needs_tournament",
            f"an extra end settles a tournament, not a {clean_purpose}",
        )
    if draw_shot and clean_purpose != "tournament":
        raise ValidationError(
            "curling_draw_shot_needs_tournament",
            f"a draw shot settles a tournament, not a {clean_purpose}",
        )
    if draw_shot and not extra_ends:
        raise ValidationError(
            "curling_draw_shot_needs_extra_end",
            "a draw shot follows a declared extra end",
        )
    if clean_purpose in {"match", "tournament"} and not ice_prepared:
        raise ValidationError(
            "curling_match_needs_prepared_ice",
            f"a curling {clean_purpose} is played on prepared, pebbled ice",
        )
    _VENUE.require_range(houses_used, 1, 2, "houses_used")
    _VENUE.require_goals_used(
        clean_format, houses_used, 1 if clean_format == "delivery-practice" else 2, noun="house(s)"
    )
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60), stones_used=(1, MAX_STONES))
    if clean_purpose in {"match", "tournament"} and stones_used != COMPETITIVE_STONES[clean_format]:
        raise ValidationError(
            "invalid_curling_stones_used",
            f"a {clean_format} {clean_purpose} plays "
            f"{COMPETITIVE_STONES[clean_format]} stones, not {stones_used}",
        )
    _VENUE.require_used_from(
        players, "players", locals(), "brooms shoes sliders grippers stabilizers helmets"
    )
    _VENUE.require_player_equipment(
        clean_purpose,
        players,
        locals(),
        brooms="carries a broom",
        shoes="wears curling shoes",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, players)
    _VENUE.require_game_window(
        locals(),
        clean_purpose,
        (game_ends + extra_ends) * end_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{game_ends}-end curling",
    )
    with _VENUE.bookable(conn, sheet_id, customer_id) as sheet:
        size = str(sheet["sheet_size"])
        if clean_format == "four-a-side" and size == "training":
            raise ValidationError(
                "curling_format_needs_full_sheet",
                f"sheet {sheet['code']} is a training sheet; "
                "four-a-side needs championship or standard ice",
            )
        if clean_format == "delivery-practice" and size == "championship":
            raise ValidationError(
                "curling_delivery_practice_needs_small_sheet",
                f"sheet {sheet['code']} is a championship sheet; "
                "delivery practice is played on standard or training ice",
            )
        _VENUE.require_room_for(sheet, players, "players")
        if houses_used > store.as_int(sheet["houses"]):
            raise ValidationError(
                "curling_houses_beyond_sheet",
                f"sheet {sheet['code']} carries {sheet['houses']} house(s), not {houses_used}",
            )
        _VENUE.require_fittings(sheet, clean_purpose, "scoreboard hacks")
        _VENUE.require_declared_fitting(
            sheet, ice_prepared, "pebbler", "prepared_ice_needs_pebbler", "pebbler"
        )
        _VENUE.require_outdoor(sheet, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            sheet,
            locals(),
            "stones:stones_available brooms:broom_sets shoes:shoe_pairs "
            "sliders:slider_sets grippers:gripper_sets "
            "stabilizers:stabilizer_sets helmets:helmet_sets",
        )
        return _VENUE.book_from(
            locals(),
            sheet,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee umpire:clean_umpire youngest_age "
            "ends:game_ends end_minutes extra_ends draw_shot ice_prepared houses_used "
            "wind_knots stones_used brooms_used shoes_used sliders_used "
            "grippers_used stabilizers_used helmets_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def curling_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind sheet_size surface",
        flagged="floodlit scoreboard pebbler hacks",
        venue_sums="houses spectator_seats changing_rooms stones_available "
        "broom_sets shoe_pairs slider_sets gripper_sets stabilizer_sets helmet_sets",
        booking_sums="players:guests stones_used brooms_used shoes_used "
        "sliders_used grippers_used stabilizers_used helmets_used",
        booking_by="format purpose division level",
    )
