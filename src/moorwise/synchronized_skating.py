"""Marina synchronized skating rink bookings.

A rink is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours, so one session ending at 18:00 and another starting at 18:00 do not clash.
Rinks are indoor or outdoor and championship, standard or training sized, each with
its own capacity, length and width; the length ranges do not overlap, so a transposed
size is refused rather than recorded. Natural ice is an outdoor surface and synthetic
ice never carries a championship; only an indoor rink records a ceiling. A booking
declares its format -- a free skate, a short program, an exhibition, or elements
practice -- its purpose, division and level, the elements, lifts, program length and
runs it will skate, and the skates, costumes and gloves it will hire. Coaching and
advanced play name their coach, a competition names its referee and technical
controller, a championship a distinct music operator and is not beginner play, and a
competitive program is skated to declared music on resurfaced ice behind boards, a
championship in front of a scoreboard and a judges' stand. Lifts belong to the senior
and junior free skate and exhibition, never to a novice team or a short program. The
window must hold every run of the program plus its reset and breaks. Nobody under
eight skates, under-fourteens skate under a named coach, every competitive skater
wears skates and a costume, an unlit outdoor rink closes at 19:00, and equipment
beyond the skaters, or beyond the rink's inventory, is refused whole rather than
trimmed.

The hourly rate, deposit and per-skate, per-costume and per-glove hire prices are
snapshotted at booking time; the deposit is held outside the invoice and settled
explicitly, returned or forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the synchronized skating
names, codes, the rink-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3

from moorwise import venue_bookings
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
FORMATS = ("free-skate", "short-program", "exhibition", "elements-practice")
PURPOSES = ("competition", "practice", "coaching", "championship")
DIVISIONS = ("senior", "junior", "novice", "masters")
COMPETITIVE = ("competition", "championship")
MAX_SPECTATOR_SEATS = 3000
MAX_CHANGING_ROOMS = 8
MAX_RUNS = 12
MAX_LIFTS = 4
LENGTH_CM = {"championship": (5600, 6100), "standard": (4500, 5500), "training": (3000, 4400)}
WIDTH_CM = {"championship": (2600, 3000), "standard": (2200, 2500), "training": (1500, 2100)}
CAPACITY = {"championship": (24, 32), "standard": (16, 24), "training": (8, 16)}
INDOOR_CEILING_CM = (600, 1500)
# Past this declared wind a lifted skater and a declared
# program's music are fighting the weather outdoors.
MAX_WIND_KNOTS = 15
MINIMUM_AGE = 8
JUNIOR_AGE = 14
MASTERS_AGE = 35
# A session window holds each run plus five minutes to reset
# the formation, and warm-up, resurfacing and presentations:
# twenty minutes around a competition, thirty around a
# championship.
MINIMUM_SKATERS = {
    "free-skate": 12,
    "short-program": 12,
    "exhibition": 8,
    "elements-practice": 4,
}
MAXIMUM_SKATERS = {
    "free-skate": 16,
    "short-program": 16,
    "exhibition": 24,
    "elements-practice": 24,
}
ELEMENTS = {
    "free-skate": (8, 12),
    "short-program": (5, 7),
    "exhibition": (1, 12),
    "elements-practice": (1, 8),
}
PROGRAM_MINUTES = {
    "free-skate": (4, 5),
    "short-program": (2, 3),
    "exhibition": (2, 5),
    "elements-practice": (1, 5),
}

_VENUE = venue_bookings.bind_venue(
    "synchronized_skating",
    "rink",
    5,
    hire="skate costume glove",
    kinds=RINK_KINDS,
    choices={"rink_size": RINK_SIZES},
    sport_choices=(SURFACES, FORMATS, PURPOSES, DIVISIONS),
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
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    music_system: bool = False,
    judges_stand: bool = False,
    boards: bool = False,
    resurfacer: bool = False,
    skate_pairs: int = 0,
    costume_sets: int = 0,
    glove_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    skate_cents: int = 0,
    costume_cents: int = 0,
    glove_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    _VENUE.require_ice_surface(locals(), synthetic_code="championship_surface")
    _VENUE.require_dimensions(locals(), clean_size, CAPACITY, LENGTH_CM, WIDTH_CM)
    _VENUE.require_venue_shell(locals(), INDOOR_CEILING_CM, MAX_SPECTATOR_SEATS, MAX_CHANGING_ROOMS)
    _VENUE.require_flags_from(locals(), "scoreboard music_system judges_stand boards resurfacer")
    # A judges' stand overlooks a declared program; it is
    # built around the music system that plays it.
    if judges_stand and not music_system:
        raise ValidationError(
            "synchronized_skating_judges_stand_needs_music",
            "a synchronized skating judges' stand is built around a music system",
        )
    _VENUE.require_inventories_from(capacity, locals(), "skate_pairs costume_sets glove_sets")
    return _VENUE.create_from(locals())


get_rink, list_rinks, set_rink_status = _VENUE.venues()


def book_rink(
    conn: sqlite3.Connection,
    actor: str,
    *,
    rink_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    skaters: int,
    format: str = "free-skate",
    purpose: str = "competition",
    division: str = "senior",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    technical_controller: str = "",
    music_operator: str = "",
    youngest_age: int = 0,
    elements: int = 10,
    lifts: int = 0,
    program_minutes: int = 4,
    program_runs: int = 1,
    music_declared: bool = False,
    ice_resurfaced: bool = False,
    wind_knots: int = 0,
    skates_used: int = 0,
    costumes_used: int = 0,
    gloves_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_controller, clean_operator = _VENUE.optional_names_from(
        locals(), "coach referee technical_controller music_operator"
    )
    if clean_format == "elements-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "synchronized_skating_elements_not_competitive",
            f"elements practice is not a {clean_purpose}; declare free-skate, "
            "short-program or exhibition",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials_from(
        locals(), "referee technical_controller music_operator:championship", purposes=COMPETITIVE
    )
    _VENUE.require_tournament_level(
        clean_purpose, clean_level, code="beginner_championship", top="championship", noun="skating"
    )
    if clean_purpose in COMPETITIVE and clean_level == "beginner" and clean_division != "novice":
        raise ValidationError(
            "synchronized_skating_beginner_division",
            "a beginner synchronized skating team competes as novice, " f"not {clean_division}",
        )
    _VENUE.require_players(
        skaters,
        clean_format,
        minimum=MINIMUM_SKATERS[clean_format],
        maximum=MAXIMUM_SKATERS[clean_format],
    )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, JUNIOR_AGE, MASTERS_AGE)
    if clean_division == "novice" and youngest_age >= 18:
        raise ValidationError(
            "synchronized_skating_novice_division_age",
            f"a novice synchronized skating team's youngest skater is under 18, "
            f"not {youngest_age}",
        )
    if clean_division == "senior" and clean_purpose in COMPETITIVE and 0 < youngest_age < 15:
        raise ValidationError(
            "synchronized_skating_senior_division_age",
            f"a senior synchronized skating team competes from 15; "
            f"the youngest skater is {youngest_age}",
        )
    low, high = ELEMENTS[clean_format]
    _VENUE.require_range(elements, low, high, "elements")
    low, high = PROGRAM_MINUTES[clean_format]
    _VENUE.require_range(program_minutes, low, high, "program_minutes")
    _VENUE.require_range(program_runs, 1, MAX_RUNS, "program_runs")
    if clean_purpose == "championship" and program_runs < 2:
        raise ValidationError(
            "invalid_synchronized_skating_program_runs",
            "a synchronized skating championship skates the program at least twice",
        )
    _VENUE.require_range(lifts, 0, MAX_LIFTS, "lifts")
    if lifts and clean_format in {"short-program", "elements-practice"}:
        raise ValidationError(
            "synchronized_skating_lifts_format",
            f"synchronized skating lifts belong to the free skate and exhibition, "
            f"not {clean_format}",
        )
    if lifts and clean_division in {"novice", "masters"}:
        raise ValidationError(
            "synchronized_skating_lifts_division",
            f"a {clean_division} synchronized skating team does not lift",
        )
    if lifts and 0 < youngest_age < 13:
        raise ValidationError(
            "synchronized_skating_lifts_age",
            f"synchronized skating lifts need every skater at least 13; "
            f"the youngest is {youngest_age}",
        )
    _VENUE.require_flags_from(locals(), "music_declared ice_resurfaced")
    _VENUE.require_music(clean_purpose, music_declared, COMPETITIVE, "is skated to declared music")
    _VENUE.require_resurfaced_ice(clean_purpose, ice_resurfaced, COMPETITIVE, "skated")
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60))
    _VENUE.require_used_from(skaters, "skaters", locals(), "skates costumes gloves")
    _VENUE.require_player_equipment(
        clean_purpose,
        skaters,
        locals(),
        purposes=COMPETITIVE,
        noun="skater",
        skates="wears skates",
        costumes="wears a costume",
    )
    _VENUE.require_player_equipment(
        clean_purpose,
        skaters,
        locals(),
        purposes=("championship",),
        noun="skater",
        gloves="wears gloves",
    )
    _VENUE.require_window(
        locals(),
        program_runs * (program_minutes + 5),
        f"{program_runs}-run {program_minutes}-minute {clean_format} synchronized skating",
        COMPETITIVE,
    )
    with _VENUE.bookable(conn, rink_id, customer_id, skaters, "skaters") as rink:
        size = str(rink["rink_size"])
        _VENUE.require_format_size(
            rink,
            locals(),
            "free-skate short-program:training:format_needs_full_rink:"
            "{format} needs a championship or standard rink",
        )
        _VENUE.require_championship_venue(rink, clean_purpose, size)
        _VENUE.require_fittings(
            rink,
            clean_purpose,
            "music_system boards resurfacer",
            tournament="scoreboard judges_stand",
            purposes=COMPETITIVE,
            top_purpose="championship",
        )
        _VENUE.require_outdoor(
            rink,
            locals(),
            MAX_WIND_KNOTS,
            "skates:skate_pairs costumes:costume_sets gloves:glove_sets",
        )
        return _VENUE.book_from(locals(), rink, skaters)


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def synchronized_skating_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard music_system judges_stand boards resurfacer",
        venue_sums="spectator_seats changing_rooms skate_pairs costume_sets glove_sets",
        booking_sums="skaters:guests elements lifts program_runs "
        "skates_used costumes_used gloves_used",
        booking_by="format purpose division level",
    )
