"""Marina ice stock lane bookings.

Exclusive half-open lane hire (Bavarian curling) with size,
format, end, throwing-distance, target, official, equipment,
deposit and invoice gates. Shared venue mechanics live in
``venue_common``; this module carries the ice stock names,
codes, lane-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.errors import ValidationError

LANE_KINDS = ("indoor", "outdoor")
LANE_SIZES = ("championship", "standard", "training")
SURFACES = ("natural-ice", "artificial-ice", "synthetic-ice", "asphalt")
FORMATS = ("team-game", "duo-game", "target-practice")
PURPOSES = ("match", "practice", "coaching", "tournament")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
MAX_SPECTATOR_SEATS = 1000
MAX_CHANGING_ROOMS = 8
MAX_STOCKS = 36
MAX_MEASURING_KITS = 4
SHAPES = {
    "championship": ((16, 24), (3000, 3400), (300, 400), (2, 2)),
    "standard": ((12, 16), (2600, 2900), (250, 290), (2, 2)),
    "training": ((6, 12), (1800, 2500), (200, 240), (1, 2)),
}
INDOOR_CEILING_CM = (500, 1500)
MAX_WIND_KNOTS = 20
MINIMUM_AGE = 8
SUPERVISED_AGE = 14
MASTERS_AGE = 35
MATCH_BREAKS = timedelta(minutes=20)
TOURNAMENT_BREAKS = timedelta(minutes=30)
MINIMUM_PLAYERS = {"team-game": 8, "duo-game": 4, "target-practice": 1}
TARGETS_USED = {"team-game": 2, "duo-game": 2, "target-practice": 1}
END_MINUTES = (8, 10, 12, 15)
EXTRA_TIME_MINUTES = (0, 10)
THROWING_DISTANCES_CM = (1500, 2000, 2450)

_VENUE = venue_bookings.bind_venue(
    "ice_stock",
    "lane",
    4,
    hire="stock shoe glove bib measuring_kit=Measuring_kit_hire",
    kinds=LANE_KINDS,
    choices={
        "lane_size": LANE_SIZES,
        "surface": SURFACES,
        "format": FORMATS,
        "purpose": PURPOSES,
        "division": DIVISIONS,
    },
)


def create_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    lane_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    targets: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    target_markings: bool = False,
    boards: bool = False,
    resurfacer: bool = False,
    stocks_available: int = 0,
    shoe_pairs: int = 0,
    glove_sets: int = 0,
    bib_sets: int = 0,
    measuring_kits: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    stock_cents: int = 0,
    shoe_cents: int = 0,
    glove_cents: int = 0,
    bib_cents: int = 0,
    measuring_kit_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind lane_size surface")
    if clean_surface == "natural-ice" and clean_kind == "indoor":
        raise ValidationError(
            "ice_stock_natural_ice_needs_outdoor", "a natural-ice ice stock lane is an outdoor lane"
        )
    if clean_surface in {"synthetic-ice", "asphalt"} and clean_size == "championship":
        raise ValidationError(
            "ice_stock_summer_surface_needs_small_lane",
            "a synthetic-ice or asphalt ice stock lane is a standard or training lane",
        )
    capacity_range, length_range, width_range, target_range = SHAPES[clean_size]
    _VENUE.require_ranges_from(
        locals(),
        capacity=capacity_range,
        length_cm=length_range,
        width_cm=width_range,
        targets=target_range,
    )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_capped(
        locals(),
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        stocks_available=MAX_STOCKS,
        measuring_kits=MAX_MEASURING_KITS,
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags_from(locals(), "scoreboard target_markings boards resurfacer")
    if clean_size != "training" and not boards:
        raise ValidationError(
            "ice_stock_lane_needs_boards",
            f"a {clean_size} ice stock lane is boarded all round",
        )
    if resurfacer and clean_surface == "asphalt":
        raise ValidationError(
            "ice_stock_asphalt_needs_no_resurfacer",
            "an asphalt ice stock lane carries no ice resurfacer",
        )
    _VENUE.require_inventories_from(capacity, locals(), "shoe_pairs glove_sets bib_sets")
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind lane_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm targets spectator_seats "
        "changing_rooms floodlit scoreboard target_markings boards "
        "resurfacer stocks_available shoe_pairs glove_sets bib_sets measuring_kits",
    )


get_lane, list_lanes, set_lane_status = _VENUE.venues()


def book_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    lane_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    players: int,
    format: str = "team-game",
    purpose: str = "match",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    second_referee: str = "",
    youngest_age: int = 0,
    game_ends: int = 6,
    end_minutes: int = 12,
    extra_time_minutes: int = 0,
    tiebreak_end: bool = False,
    throwing_distance_cm: int = 2450,
    lane_prepared: bool = False,
    targets_used: int = 2,
    wind_knots: int = 0,
    stocks_used: int = 0,
    shoes_used: int = 0,
    gloves_used: int = 0,
    bibs_used: int = 0,
    measuring_kits_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_second = _VENUE.optional_names_from(
        locals(), "coach referee second_referee"
    )
    _VENUE.require_flags_from(locals(), "tiebreak_end lane_prepared")
    if clean_format == "target-practice" and clean_purpose in {"match", "tournament"}:
        raise ValidationError(
            "ice_stock_target_practice_not_competitive",
            f"target practice is not a {clean_purpose}; declare team-game or duo-game",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose, referee=clean_referee, second_referee=(clean_second, ("tournament",))
    )
    _VENUE.require_tournament_level(clean_purpose, clean_level)
    _VENUE.require_players(players, clean_format, minimum=MINIMUM_PLAYERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=SUPERVISED_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_masters_division(clean_division, youngest_age, MASTERS_AGE)
    _VENUE.require_segments(clean_purpose, game_ends, "game_ends", 6)
    _VENUE.require_segment_minutes(end_minutes, "end", END_MINUTES)
    competitive = clean_purpose in {"match", "tournament"}
    for bad, message in (
        (
            clean_format == "team-game" and competitive and end_minutes < 12,
            f"a team-game {clean_purpose} plays 12 or 15 minute ends",
        ),
        (
            clean_format == "duo-game" and end_minutes > 10,
            "a duo-game end is at most 10 minutes",
        ),
        (
            clean_format == "target-practice" and end_minutes > 8,
            "a target-practice end is 8 minutes",
        ),
        (
            0 < youngest_age < 12 and end_minutes > 8,
            "under-12 ends are at most 8 minutes",
        ),
        (clean_division == "junior" and end_minutes > 10, "a junior end is at most 10 minutes"),
    ):
        if bad:
            raise ValidationError("invalid_ice_stock_end_minutes", f"{message}, not {end_minutes}")
    _VENUE.require_extra_time(clean_purpose, extra_time_minutes, EXTRA_TIME_MINUTES)
    if tiebreak_end and clean_purpose != "tournament":
        raise ValidationError(
            "ice_stock_tiebreak_end_needs_tournament",
            f"a tiebreak end settles a tournament, not a {clean_purpose}",
        )
    if tiebreak_end and not extra_time_minutes:
        raise ValidationError(
            "ice_stock_tiebreak_end_needs_extra_time",
            "a tiebreak end follows declared extra time",
        )
    _VENUE.require_range(throwing_distance_cm, 1500, 2450, "throwing_distance_cm")
    if throwing_distance_cm not in THROWING_DISTANCES_CM:
        raise ValidationError(
            "invalid_ice_stock_throwing_distance_cm",
            f"the ice stock throwing distance is 1500, 2000 or 2450 cm, "
            f"not {throwing_distance_cm}",
        )
    for bad, message in (
        (
            clean_format == "team-game" and competitive and throwing_distance_cm != 2450,
            f"a team-game {clean_purpose} throws from 2450 cm",
        ),
        (
            clean_format == "duo-game" and throwing_distance_cm > 2000,
            "a duo game throws from at most 2000 cm",
        ),
        (
            clean_division == "junior" and throwing_distance_cm > 2000,
            "a junior game throws from at most 2000 cm",
        ),
        (
            0 < youngest_age < 12 and throwing_distance_cm != 1500,
            "under-12s throw from 1500 cm",
        ),
    ):
        if bad:
            raise ValidationError(
                "invalid_ice_stock_throwing_distance_cm",
                f"{message}, not {throwing_distance_cm}",
            )
    if competitive and not lane_prepared:
        raise ValidationError(
            "ice_stock_match_needs_prepared_lane",
            f"an ice stock {clean_purpose} is played on a prepared lane",
        )
    _VENUE.require_range(targets_used, 1, 2, "targets_used")
    if targets_used != TARGETS_USED[clean_format]:
        raise ValidationError(
            "invalid_ice_stock_targets_used",
            f"ice stock {clean_format} uses {TARGETS_USED[clean_format]} "
            f"target(s), not {targets_used}",
        )
    _VENUE.require_range(wind_knots, 0, 60, "wind_knots")
    _VENUE.require_range(measuring_kits_used, 0, MAX_MEASURING_KITS, "measuring_kits_used")
    if competitive and measuring_kits_used < 1:
        raise ValidationError(
            "ice_stock_match_needs_measuring_kit",
            f"an ice stock {clean_purpose} is measured with at least one measuring kit",
        )
    _VENUE.require_used_from(players, "players", locals(), "stocks shoes gloves bibs")
    _VENUE.require_player_equipment(
        clean_purpose,
        players,
        locals(),
        stocks="throws their own stock",
        shoes="wears ice shoes",
    )
    _VENUE.require_game_window(
        locals(),
        clean_purpose,
        game_ends * end_minutes + extra_time_minutes,
        MATCH_BREAKS,
        TOURNAMENT_BREAKS,
        f"{game_ends}x{end_minutes}-minute ice stock",
    )
    with _VENUE.bookable(conn, lane_id, customer_id) as lane:
        size = str(lane["lane_size"])
        wrong_lane = {
            "team-game": (
                {"training"},
                "ice_stock_format_needs_full_lane",
                "a team game needs the championship or standard lane",
            ),
            "duo-game": (
                {"championship"},
                "ice_stock_format_needs_small_lane",
                "a duo game is played on the standard or training lane",
            ),
            "target-practice": (
                {"championship", "standard"},
                "ice_stock_target_practice_needs_training",
                "target practice is played on the training lane",
            ),
        }[clean_format]
        if size in wrong_lane[0]:
            raise ValidationError(
                wrong_lane[1], f"lane {lane['code']} is a {size} lane; {wrong_lane[2]}"
            )
        _VENUE.require_room_for(lane, players, "players")
        if targets_used > store.as_int(lane["targets"]):
            raise ValidationError(
                "ice_stock_targets_beyond_lane",
                f"lane {lane['code']} carries {lane['targets']} target(s), not {targets_used}",
            )
        _VENUE.require_fittings(lane, clean_purpose, "scoreboard target_markings")
        if lane_prepared and lane["surface"] != "asphalt" and not store.as_int(lane["resurfacer"]):
            raise ValidationError(
                "ice_stock_prepared_needs_resurfacer",
                f"lane {lane['code']} has no ice resurfacer",
            )
        _VENUE.require_outdoor(lane, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            lane,
            locals(),
            "stocks:stocks_available shoes:shoe_pairs gloves:glove_sets "
            "bibs:bib_sets measuring_kits:measuring_kits",
        )
        return _VENUE.book_from(
            locals(),
            lane,
            players,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee second_referee:clean_second youngest_age "
            "game_ends end_minutes extra_time_minutes tiebreak_end "
            "throwing_distance_cm lane_prepared targets_used wind_knots "
            "stocks_used shoes_used gloves_used bibs_used measuring_kits_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def ice_stock_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind lane_size surface",
        flagged="floodlit scoreboard target_markings boards resurfacer",
        venue_sums="targets spectator_seats changing_rooms stocks_available "
        "shoe_pairs glove_sets bib_sets measuring_kits",
        booking_sums="players:guests stocks_used shoes_used gloves_used "
        "bibs_used measuring_kits_used",
        booking_by="format purpose division level",
    )
