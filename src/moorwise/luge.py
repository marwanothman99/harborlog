"""Marina luge track bookings.

Exclusive half-open track hire with refrigeration, size, format,
start-ramp, run, official, equipment, deposit and invoice gates.
Shared venue mechanics live in ``venue_bookings``; this module
carries the luge names, codes, track-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3

from moorwise import venue_bookings
from moorwise.errors import ValidationError

TRACK_KINDS = ("refrigerated", "natural")
TRACK_SIZES = ("championship", "standard", "training")
FORMATS = ("singles", "doubles", "team-relay", "start-practice")
PURPOSES = ("race", "practice", "coaching", "championship")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
START_POSITIONS = ("mens", "womens-doubles", "junior")
COMPETITIVE = ("race", "championship")
MAX_SPECTATOR_SEATS = 6000
MAX_CHANGING_ROOMS = 8
MAX_RUNS = 8
MAX_WIND_KNOTS = 15
MINIMUM_AGE = 12
SUPERVISED_AGE = 16
HELMET_AGE = 16
MASTERS_AGE = 35
MINIMUM_ATHLETES = {"singles": 2, "doubles": 2, "team-relay": 4, "start-practice": 1}
MAXIMUM_ATHLETES = {"singles": 40, "doubles": 40, "team-relay": 40, "start-practice": 24}
CAPACITY = {"championship": (40, 80), "standard": (24, 48), "training": (10, 24)}
LENGTH_M = {"championship": (1000, 1400), "standard": (800, 1100), "training": (400, 799)}
CURVES = {"championship": (12, 18), "standard": (10, 15), "training": (6, 11)}
DROP_M = {"championship": (90, 140), "standard": (60, 110), "training": (25, 75)}

_VENUE = venue_bookings.bind_venue(
    "luge",
    "track",
    5,
    hire="sled helmet glove suit boot",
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
    start_ramps: int = 3,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    start_handles: bool = False,
    finish_outrun: bool = False,
    timing_system: bool = False,
    scoreboard: bool = False,
    sleds: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    suit_sets: int = 0,
    boot_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    sled_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    suit_cents: int = 0,
    boot_cents: int = 0,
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
        locals(), "floodlit start_handles finish_outrun timing_system scoreboard"
    )
    if clean_kind == "natural" and clean_track_size == "championship":
        raise ValidationError(
            "luge_natural_track_not_championship",
            "a natural-ice luge track is a standard or training track; "
            "a championship track is refrigerated",
        )
    if clean_track_size != "training" and not finish_outrun:
        raise ValidationError(
            "luge_track_needs_finish_outrun",
            f"a {clean_track_size} luge track finishes in an uphill outrun",
        )
    if clean_track_size != "training" and not start_handles:
        raise ValidationError(
            "luge_track_needs_start_handles",
            f"a {clean_track_size} luge track starts from start handles",
        )
    if scoreboard and not timing_system:
        raise ValidationError(
            "luge_scoreboard_needs_timing",
            "a luge scoreboard shows times read off the timing system",
        )
    _VENUE.require_range(start_ramps, 1, 3, "start_ramps")
    if clean_track_size == "championship" and start_ramps < 3:
        raise ValidationError(
            "invalid_luge_start_ramps",
            "a championship luge track carries men's, women's/doubles and "
            f"junior start ramps, not {start_ramps}",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "sleds helmet_sets glove_sets suit_sets boot_sets"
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
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    starter: str = "",
    technical_delegate: str = "",
    youngest_age: int = 0,
    runs: int = 2,
    start_position: str = "mens",
    ice_prepared: bool = False,
    wind_knots: int = 0,
    sleds_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    suits_used: int = 0,
    boots_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_start_position = (
        _VENUE.clean_choices(locals(), "format purpose division level start_position")
    )
    clean_coach, clean_referee, clean_starter, clean_technical_delegate = (
        _VENUE.optional_names_from(locals(), "coach referee starter technical_delegate")
    )
    _VENUE.require_flags_from(locals(), "ice_prepared")
    if clean_format == "start-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "luge_start_practice_not_competitive",
            f"start practice is not a {clean_purpose}; declare singles, doubles or team-relay",
        )
    if clean_format == "team-relay" and clean_division != "mixed":
        raise ValidationError(
            "luge_team_relay_division",
            f"a luge team relay fields a woman, a man and a doubles pair, "
            f"not a {clean_division} team",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials_from(
        locals(), "referee starter technical_delegate:championship", purposes=COMPETITIVE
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
    if clean_format == "doubles" and athletes % 2:
        raise ValidationError(
            "invalid_luge_athletes",
            f"luge doubles fields whole pairs, not {athletes} athletes",
        )
    if clean_format == "team-relay" and athletes % 4:
        raise ValidationError(
            "invalid_luge_athletes",
            f"a luge team relay fields whole teams of four, not {athletes} athletes",
        )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, SUPERVISED_AGE, MASTERS_AGE)
    _VENUE.require_ranges_from(locals(), runs=(1, MAX_RUNS), wind_knots=(0, 60))
    if clean_purpose in COMPETITIVE and runs != 2:
        raise ValidationError(
            "invalid_luge_runs", f"a luge {clean_purpose} is two runs, not {runs}"
        )
    if clean_format == "start-practice" and runs > 6:
        raise ValidationError(
            "invalid_luge_runs", f"start practice is at most six runs, not {runs}"
        )
    if clean_division == "junior" and clean_start_position != "junior":
        raise ValidationError(
            "luge_junior_start",
            f"junior luge athletes start from the junior start, "
            f"not the {clean_start_position} start",
        )
    if clean_level == "beginner" and clean_start_position != "junior":
        raise ValidationError(
            "luge_beginner_start",
            f"beginner luge athletes start from the junior start, "
            f"not the {clean_start_position} start",
        )
    if (
        clean_purpose in COMPETITIVE
        and clean_format == "singles"
        and clean_division == "men"
        and clean_start_position != "mens"
    ):
        raise ValidationError(
            "luge_men_singles_start",
            f"men's luge singles start from the men's start, "
            f"not the {clean_start_position} start",
        )
    if (
        clean_purpose in COMPETITIVE
        and clean_format in {"singles", "doubles"}
        and clean_division in {"women", "mixed", "masters"}
        and clean_start_position != "womens-doubles"
    ):
        raise ValidationError(
            "luge_womens_doubles_start",
            f"{clean_format} in the {clean_division} division starts from the "
            f"women's/doubles start, not the {clean_start_position} start",
        )
    if clean_purpose == "championship" and clean_start_position == "junior":
        raise ValidationError(
            "luge_championship_start",
            "a luge championship does not start from the junior start",
        )
    if clean_purpose in COMPETITIVE and not ice_prepared:
        raise ValidationError(
            "luge_race_needs_prepared_ice",
            f"a luge {clean_purpose} is raced on prepared ice",
        )
    _VENUE.require_used_from(athletes, "athletes", locals(), "sleds helmets gloves suits boots")
    if clean_purpose in COMPETITIVE:
        sleds_needed = {
            "singles": athletes,
            "doubles": athletes // 2,
            "team-relay": athletes * 3 // 4,
        }[clean_format]
        if sleds_used != sleds_needed:
            raise ValidationError(
                "invalid_luge_sleds_used",
                f"{athletes} {clean_format} athletes race {sleds_needed} sled(s), "
                f"not {sleds_used}",
            )
    _VENUE.require_player_equipment(
        clean_purpose,
        athletes,
        locals(),
        purposes=COMPETITIVE,
        noun="athlete",
        helmets="wears a helmet",
        gloves="wears spiked gloves",
        suits="wears a race suit",
        boots="wears booties",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, athletes)
    _VENUE.require_window(locals(), runs * 10, f"{runs}-run {clean_format} luge", COMPETITIVE)
    with _VENUE.bookable(conn, track_id, customer_id) as track:
        size = str(track["track_size"])
        _VENUE.require_format_size(
            track,
            locals(),
            "doubles team-relay:training:doubles_needs_full_track:"
            "{format} luge needs a championship or standard track",
            "start-practice:championship:start_practice_needs_small_track:"
            "start practice is driven on standard or training ice",
        )
        _VENUE.require_championship_venue(track, clean_purpose, size, verb="raced")
        _VENUE.require_room_for(track, athletes, "athletes")
        _VENUE.require_fittings(
            track,
            clean_purpose,
            "timing_system start_handles finish_outrun",
            tournament="scoreboard",
            purposes=COMPETITIVE,
            top_purpose="championship",
        )
        _VENUE.require_outdoor(
            track,
            locals(),
            MAX_WIND_KNOTS,
            "sleds:sleds helmets:helmet_sets gloves:glove_sets suits:suit_sets boots:boot_sets",
        )
        return _VENUE.book_from(locals(), track, athletes)


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def luge_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind track_size",
        flagged="floodlit start_handles finish_outrun timing_system scoreboard",
        venue_sums="spectator_seats changing_rooms sleds helmet_sets "
        "glove_sets suit_sets boot_sets",
        booking_sums="athletes:guests runs sleds_used helmets_used "
        "gloves_used suits_used boots_used",
        booking_by="format purpose division level start_position",
    )
