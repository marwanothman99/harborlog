"""Marina bobsleigh track bookings.

Exclusive half-open track hire with refrigeration, size, crew
format, run, official, equipment, deposit and invoice gates.
Shared venue mechanics live in ``venue_bookings``; this module
carries the bobsleigh names, codes, track-shape and booking
gates and the report.
"""

from __future__ import annotations

import sqlite3

from moorwise import venue_bookings
from moorwise.errors import ValidationError

TRACK_KINDS = ("refrigerated", "natural")
TRACK_SIZES = ("championship", "standard", "training")
FORMATS = ("two-man", "two-woman", "four-man", "monobob", "driving-practice")
PURPOSES = ("race", "practice", "coaching", "championship")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
START_POSITIONS = ("top", "middle", "lower")
COMPETITIVE = ("race", "championship")
MAX_SPECTATOR_SEATS = 8000
MAX_CHANGING_ROOMS = 10
MAX_RUNS = 8
MAX_WIND_KNOTS = 20
MINIMUM_AGE = 14
SUPERVISED_AGE = 18
HELMET_AGE = 18
MASTERS_AGE = 35
CREW_SIZE = {"two-man": 2, "two-woman": 2, "four-man": 4, "monobob": 1}
MINIMUM_ATHLETES = {
    "two-man": 2,
    "two-woman": 2,
    "four-man": 4,
    "monobob": 1,
    "driving-practice": 1,
}
MAXIMUM_ATHLETES = {
    "two-man": 32,
    "two-woman": 32,
    "four-man": 32,
    "monobob": 24,
    "driving-practice": 32,
}
CAPACITY = {"championship": (48, 96), "standard": (32, 64), "training": (12, 32)}
LENGTH_M = {"championship": (1300, 1600), "standard": (1000, 1299), "training": (600, 999)}
CURVES = {"championship": (14, 20), "standard": (10, 15), "training": (6, 11)}
DROP_M = {"championship": (100, 160), "standard": (70, 120), "training": (30, 80)}

_VENUE = venue_bookings.bind_venue(
    "bobsleigh",
    "track",
    6,
    hire="sled helmet glove suit spike_shoe",
    kinds=TRACK_KINDS,
    choices={"track_size": TRACK_SIZES, "start_position": START_POSITIONS},
    sport_choices=((), FORMATS, PURPOSES, DIVISIONS),
)


def create_track(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "refrigerated",
    track_size: str = "championship",
    capacity: int,
    length_m: int,
    curves: int,
    drop_m: int,
    start_houses: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    braking_straight: bool = False,
    timing_system: bool = False,
    scoreboard: bool = False,
    sleds: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    suit_sets: int = 0,
    spike_shoe_pairs: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    sled_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    suit_cents: int = 0,
    spike_shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_track_size = _VENUE.clean_choices(locals(), "kind track_size")
    _VENUE.require_kind_ranges(
        clean_track_size,
        locals(),
        capacity=CAPACITY,
        length_m=LENGTH_M,
        curves=CURVES,
        drop_m=DROP_M,
    )
    _VENUE.require_capped(
        locals(), spectator_seats=MAX_SPECTATOR_SEATS, changing_rooms=MAX_CHANGING_ROOMS
    )
    _VENUE.require_flags_from(locals(), "floodlit braking_straight timing_system scoreboard")
    if clean_kind == "natural" and clean_track_size == "championship":
        raise ValidationError(
            "bobsleigh_natural_track_not_championship",
            "a natural-ice bobsleigh track is a standard or training track; "
            "a championship track is refrigerated",
        )
    if clean_track_size != "training" and not braking_straight:
        raise ValidationError(
            "bobsleigh_track_needs_braking_straight",
            f"a {clean_track_size} bobsleigh track finishes in a braking straight",
        )
    if scoreboard and not timing_system:
        raise ValidationError(
            "bobsleigh_scoreboard_needs_timing",
            "a bobsleigh scoreboard shows times read off the timing system",
        )
    _VENUE.require_range(start_houses, 1, 3, "start_houses")
    if clean_track_size == "championship" and start_houses < 2:
        raise ValidationError(
            "invalid_bobsleigh_start_houses",
            f"a championship bobsleigh track carries at least 2 start houses, "
            f"not {start_houses}",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "sleds helmet_sets glove_sets suit_sets spike_shoe_pairs"
    )
    return _VENUE.create_from(locals())


get_track, list_tracks, set_track_status = _VENUE.venues()


def book_track(
    conn: sqlite3.Connection,
    actor: str,
    *,
    track_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    athletes: int,
    format: str = "four-man",
    purpose: str = "race",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    starter: str = "",
    jury_president: str = "",
    youngest_age: int = 0,
    runs: int = 2,
    start_position: str = "top",
    ice_prepared: bool = False,
    wind_knots: int = 0,
    sleds_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    suits_used: int = 0,
    spike_shoes_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_start_position = (
        _VENUE.clean_choices(locals(), "format purpose division level start_position")
    )
    clean_coach, clean_referee, clean_starter, clean_jury_president = _VENUE.optional_names_from(
        locals(), "coach referee starter jury_president"
    )
    _VENUE.require_flags_from(locals(), "ice_prepared")
    if clean_format == "driving-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "bobsleigh_driving_practice_not_competitive",
            f"driving practice is not a {clean_purpose}; declare a crew format",
        )
    if clean_format in {"two-woman", "monobob"} and clean_division not in {
        "women",
        "junior",
        "masters",
    }:
        raise ValidationError(
            "bobsleigh_women_format_division",
            f"{clean_format} bobsleigh is not raced in the {clean_division} division",
        )
    if clean_format == "two-man" and clean_division == "women":
        raise ValidationError(
            "bobsleigh_two_man_division",
            "two-man bobsleigh is not raced in the women division; declare two-woman",
        )
    if clean_format == "four-man" and clean_division in {"women", "junior"}:
        raise ValidationError(
            "bobsleigh_four_man_division",
            f"four-man bobsleigh is not raced in the {clean_division} division",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials_from(
        locals(), "referee starter jury_president:championship", purposes=COMPETITIVE
    )
    _VENUE.require_tournament_level(
        clean_purpose, clean_level, code="beginner_championship", top="championship", noun="sliding"
    )
    _VENUE.require_players(
        athletes,
        clean_format,
        minimum=MINIMUM_ATHLETES[clean_format],
        maximum=MAXIMUM_ATHLETES[clean_format],
    )
    if clean_format in CREW_SIZE and athletes % CREW_SIZE[clean_format]:
        raise ValidationError(
            "invalid_bobsleigh_athletes",
            f"{clean_format} bobsleigh fields whole crews of "
            f"{CREW_SIZE[clean_format]}, not {athletes} athletes",
        )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, SUPERVISED_AGE, MASTERS_AGE)
    _VENUE.require_ranges_from(locals(), runs=(1, MAX_RUNS), wind_knots=(0, 60))
    if clean_purpose == "race" and runs != 2:
        raise ValidationError("invalid_bobsleigh_runs", f"a bobsleigh race is two runs, not {runs}")
    if clean_purpose == "championship" and runs != 4:
        raise ValidationError(
            "invalid_bobsleigh_runs", f"a bobsleigh championship is four runs, not {runs}"
        )
    if clean_format == "driving-practice" and runs > 4:
        raise ValidationError(
            "invalid_bobsleigh_runs", f"driving practice is at most four runs, not {runs}"
        )
    if clean_purpose == "championship" and clean_start_position != "top":
        raise ValidationError(
            "bobsleigh_championship_needs_top_start",
            f"a bobsleigh championship starts from the top start, "
            f"not the {clean_start_position} start",
        )
    if (
        clean_format == "four-man"
        and clean_purpose in COMPETITIVE
        and clean_start_position != "top"
    ):
        raise ValidationError(
            "bobsleigh_four_man_needs_top_start",
            f"a four-man {clean_purpose} starts from the top start, "
            f"not the {clean_start_position} start",
        )
    if clean_division == "junior" and clean_start_position == "top":
        raise ValidationError(
            "bobsleigh_junior_lower_start",
            "junior bobsleigh crews start from the middle or lower start",
        )
    if clean_level == "beginner" and clean_start_position == "top":
        raise ValidationError(
            "bobsleigh_beginner_lower_start",
            "beginner bobsleigh crews start from the middle or lower start",
        )
    if clean_purpose in COMPETITIVE and not ice_prepared:
        raise ValidationError(
            "bobsleigh_race_needs_prepared_ice",
            f"a bobsleigh {clean_purpose} is raced on prepared ice",
        )
    _VENUE.require_used_from(
        athletes, "athletes", locals(), "sleds helmets gloves suits spike_shoes"
    )
    if clean_purpose in COMPETITIVE:
        crews = athletes // CREW_SIZE[clean_format]
        if sleds_used != crews:
            raise ValidationError(
                "invalid_bobsleigh_sleds_used",
                f"{athletes} {clean_format} athletes race {crews} sled(s), " f"not {sleds_used}",
            )
    _VENUE.require_player_equipment(
        clean_purpose,
        athletes,
        locals(),
        purposes=COMPETITIVE,
        noun="athlete",
        helmets="wears a helmet",
        gloves="wears gloves",
        suits="wears a race suit",
        spike_shoes="wears spike shoes",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, athletes)
    _VENUE.require_window(locals(), runs * 12, f"{runs}-run {clean_format} bobsleigh", COMPETITIVE)
    with _VENUE.bookable(conn, track_id, customer_id) as track:
        size = str(track["track_size"])
        _VENUE.require_format_size(
            track,
            locals(),
            "four-man:training:four_man_needs_full_track:"
            "four-man bobsleigh needs a championship or standard track",
            "driving-practice:championship:driving_practice_needs_small_track:"
            "driving practice is driven on standard or training ice",
        )
        _VENUE.require_championship_venue(track, clean_purpose, size, verb="raced")
        _VENUE.require_room_for(track, athletes, "athletes")
        _VENUE.require_fittings(
            track,
            clean_purpose,
            "timing_system braking_straight",
            tournament="scoreboard",
            purposes=COMPETITIVE,
            top_purpose="championship",
        )
        _VENUE.require_outdoor(
            track,
            locals(),
            MAX_WIND_KNOTS,
            "sleds:sleds helmets:helmet_sets gloves:glove_sets suits:suit_sets "
            "spike_shoes:spike_shoe_pairs",
        )
        return _VENUE.book_from(locals(), track, athletes)


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def bobsleigh_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind track_size",
        flagged="floodlit braking_straight timing_system scoreboard",
        venue_sums="spectator_seats changing_rooms sleds helmet_sets "
        "glove_sets suit_sets spike_shoe_pairs",
        booking_sums="athletes:guests runs sleds_used helmets_used "
        "gloves_used suits_used spike_shoes_used",
        booking_by="format purpose division level start_position",
    )
