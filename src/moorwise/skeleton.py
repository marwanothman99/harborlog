"""Marina skeleton track bookings.

Exclusive half-open track hire with refrigeration, size, format,
push-start, run, official, equipment, deposit and invoice gates.
Shared venue mechanics live in ``venue_bookings``; this module
carries the skeleton names, codes, track-shape and booking gates
and the report.

A championship track is refrigerated, is pushed off in
start grooves and finishes in a braking straight, with housed
top and lower starts; a natural track is standard or training
ice. Athletes sprint with the sled, dive on head-first and
steer with their shoulders, racing singles or a mixed team of
a woman and a man over two runs in a race and four in a
championship, from the top start when competitive and from
the lower start while juniors and beginners learn the line.
Every competitive athlete races their own sled in a helmet,
gloves, a race suit and spike shoes on prepared ice.
"""

from __future__ import annotations

import sqlite3

from moorwise import venue_bookings
from moorwise.errors import ValidationError
from moorwise.venue_constants import DIVISIONS, HELMET_AGE, MASTERS_AGE
from moorwise.venue_constants import RACE_COMPETITIVE as COMPETITIVE
from moorwise.venue_constants import RACE_PURPOSES as PURPOSES

# Taxonomies re-exported for the CLI leaves.
__all__ = ["DIVISIONS", "PURPOSES"]

TRACK_KINDS = ("refrigerated", "natural")
TRACK_SIZES = ("championship", "standard", "training")
FORMATS = ("singles", "mixed-team", "push-practice")
START_POSITIONS = ("top", "lower")
MAX_SPECTATOR_SEATS = 7000
MAX_CHANGING_ROOMS = 9
MAX_RUNS = 8
MAX_WIND_KNOTS = 20
MINIMUM_AGE = 14
SUPERVISED_AGE = 18
MINIMUM_ATHLETES = {"singles": 1, "mixed-team": 2, "push-practice": 1}
MAXIMUM_ATHLETES = {"singles": 32, "mixed-team": 32, "push-practice": 24}
CAPACITY = {"championship": (32, 64), "standard": (20, 40), "training": (8, 20)}
LENGTH_M = {"championship": (1200, 1650), "standard": (900, 1250), "training": (500, 899)}
CURVES = {"championship": (15, 21), "standard": (12, 17), "training": (7, 12)}
DROP_M = {"championship": (100, 150), "standard": (70, 120), "training": (30, 85)}

_VENUE = venue_bookings.bind_venue(
    "skeleton",
    "track",
    5,
    hire="sled helmet glove suit shoe",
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
    start_grooves: bool = False,
    braking_straight: bool = False,
    timing_system: bool = False,
    scoreboard: bool = False,
    sleds: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    suit_sets: int = 0,
    shoe_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    sled_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    suit_cents: int = 0,
    shoe_cents: int = 0,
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
    _VENUE.require_flags_from(
        locals(), "floodlit start_grooves braking_straight timing_system scoreboard"
    )
    _VENUE.require_natural_track(clean_kind, clean_track_size)
    if clean_track_size != "training" and not start_grooves:
        raise ValidationError(
            "skeleton_track_needs_start_grooves",
            f"a {clean_track_size} skeleton track is pushed off in start grooves",
        )
    if clean_track_size != "training" and not braking_straight:
        raise ValidationError(
            "skeleton_track_needs_braking_straight",
            f"a {clean_track_size} skeleton track finishes in a braking straight",
        )
    _VENUE.require_scoreboard_timing(scoreboard, timing_system)
    _VENUE.require_start_houses(clean_track_size, start_houses)
    _VENUE.require_inventories_from(
        capacity, locals(), "sleds helmet_sets glove_sets suit_sets shoe_sets"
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
    format: str = "singles",
    purpose: str = "race",
    division: str = "women",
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
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_start_position = (
        _VENUE.clean_choices(locals(), "format purpose division level start_position")
    )
    clean_coach, clean_referee, clean_starter, clean_jury_president = _VENUE.optional_names_from(
        locals(), "coach referee starter jury_president"
    )
    _VENUE.require_flags_from(locals(), "ice_prepared")
    _VENUE.require_practice_format(
        clean_format,
        "push-practice",
        clean_purpose,
        COMPETITIVE,
        "skeleton_push_practice_not_competitive",
        "singles or mixed-team",
    )
    _VENUE.require_mixed_team(
        clean_format,
        clean_division,
        "skeleton_mixed_team_division",
        "fields a woman and a man",
    )
    _VENUE.require_sport_opening(
        locals(),
        athletes,
        MINIMUM_ATHLETES,
        MAXIMUM_ATHLETES,
        "referee starter jury_president:championship",
        COMPETITIVE,
        "sliding",
    )
    if clean_format == "mixed-team" and athletes % 2:
        raise ValidationError(
            "invalid_skeleton_athletes",
            f"a skeleton mixed team fields whole pairs, not {athletes} athletes",
        )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, SUPERVISED_AGE, MASTERS_AGE)
    _VENUE.require_ranges_from(locals(), runs=(1, MAX_RUNS), wind_knots=(0, 60))
    if clean_purpose == "race" and runs != 2:
        raise ValidationError("invalid_skeleton_runs", f"a skeleton race is two runs, not {runs}")
    if clean_purpose == "championship" and runs != 4:
        raise ValidationError(
            "invalid_skeleton_runs",
            f"a skeleton championship is four runs, not {runs}",
        )
    if clean_format == "push-practice" and runs > 6:
        raise ValidationError(
            "invalid_skeleton_runs",
            f"push practice is at most six runs, not {runs}",
        )
    _VENUE.require_championship_top_start(clean_purpose, clean_start_position, "is pushed off")
    if clean_division == "junior" and clean_start_position == "top":
        raise ValidationError(
            "skeleton_junior_lower_start",
            "junior skeleton athletes push off from the lower start",
        )
    if clean_level == "beginner" and clean_start_position == "top":
        raise ValidationError(
            "skeleton_beginner_lower_start",
            "beginner skeleton athletes push off from the lower start",
        )
    _VENUE.require_prepared_ice(
        clean_purpose, ice_prepared, COMPETITIVE, "is raced head-first on prepared ice"
    )
    _VENUE.require_used_from(athletes, "athletes", locals(), "sleds helmets gloves suits shoes")
    if clean_purpose in COMPETITIVE and sleds_used != athletes:
        raise ValidationError(
            "invalid_skeleton_sleds_used",
            f"every skeleton athlete races their own sled: "
            f"{sleds_used} sled(s) for {athletes} athletes",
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
        shoes="wears spike shoes",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, athletes)
    _VENUE.require_window(locals(), runs * 11, f"{runs}-run {clean_format} skeleton", COMPETITIVE)
    with _VENUE.bookable(conn, track_id, customer_id) as track:
        size = str(track["track_size"])
        _VENUE.require_format_size(
            track,
            locals(),
            "mixed-team:training:mixed_team_needs_full_track:"
            "a skeleton mixed team needs a championship or standard track",
            "push-practice:championship:push_practice_needs_small_track:"
            "push practice is driven on standard or training ice",
        )
        _VENUE.require_championship_venue(track, clean_purpose, size, verb="raced")
        _VENUE.require_room_for(track, athletes, "athletes")
        _VENUE.require_fittings(
            track,
            clean_purpose,
            "timing_system start_grooves braking_straight",
            tournament="scoreboard",
            purposes=COMPETITIVE,
            top_purpose="championship",
        )
        _VENUE.require_outdoor(
            track,
            locals(),
            MAX_WIND_KNOTS,
            "sleds:sleds helmets:helmet_sets gloves:glove_sets suits:suit_sets shoes:shoe_sets",
        )
        return _VENUE.book_from(locals(), track, athletes)


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def skeleton_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind track_size",
        flagged="floodlit start_grooves braking_straight timing_system scoreboard",
        venue_sums="spectator_seats changing_rooms length_m curves "
        "drop_m start_houses sleds helmet_sets glove_sets suit_sets "
        "shoe_sets",
        booking_sums="athletes:guests runs wind_knots sleds_used "
        "helmets_used gloves_used suits_used shoes_used",
        booking_by="format purpose division level start_position",
    )
