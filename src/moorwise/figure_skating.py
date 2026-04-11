"""Marina figure skating rink bookings.

Exclusive half-open rink hire with size, format, segment,
official, equipment, deposit and invoice gates. Shared venue
mechanics live in ``venue_common``; this module carries the
figure skating names, codes, rink-shape and booking gates and
the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import venue_bookings
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

RINK_KINDS = ("indoor", "outdoor")
RINK_SIZES = ("championship", "standard", "training")
SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
FORMATS = ("singles", "pairs", "ice-dance", "synchronized", "technique-practice")
PURPOSES = ("competition", "practice", "coaching", "championship")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
SEGMENTS = ("short-program", "free-skate", "rhythm-dance", "free-dance", "exhibition")
COMPETITIVE = ("competition", "championship")
MAX_SPECTATOR_SEATS = 5000
MAX_CHANGING_ROOMS = 8
MAX_ROUTINES = 24
INDOOR_CEILING_CM = (600, 1500)
MAX_WIND_KNOTS = 15
MINIMUM_AGE = 5
SUPERVISED_AGE = 14
HELMET_AGE = 14
MASTERS_AGE = 35
MINIMUM_SKATERS = {
    "singles": 1,
    "pairs": 2,
    "ice-dance": 2,
    "synchronized": 8,
    "technique-practice": 1,
}
MAXIMUM_SKATERS = {
    "singles": 24,
    "pairs": 24,
    "ice-dance": 24,
    "synchronized": 20,
    "technique-practice": 24,
}
SKATERS_PER_ROUTINE = {"singles": 1, "pairs": 2, "ice-dance": 2}
LENGTH_CM = {"championship": (5800, 6100), "standard": (5000, 5700), "training": (3600, 4900)}
WIDTH_CM = {"championship": (2800, 3000), "standard": (2400, 2700), "training": (1800, 2300)}
CAPACITY = {"championship": (24, 40), "standard": (16, 32), "training": (8, 20)}

_VENUE = venue_bookings.bind_venue(
    "figure_skating",
    "rink",
    5,
    hire="skate helmet glove costume",
    kinds=RINK_KINDS,
    choices={"rink_size": RINK_SIZES, "segment": SEGMENTS},
    surfaces=SURFACES,
    formats=FORMATS,
    purposes=PURPOSES,
    divisions=DIVISIONS,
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
    boards: bool = False,
    scoreboard: bool = False,
    music_system: bool = False,
    judging_stand: bool = False,
    resurfacer: bool = False,
    skate_pairs: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    costume_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    skate_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    costume_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    if clean_surface == "natural-ice" and clean_kind != "outdoor":
        raise ValidationError(
            "figure_skating_natural_ice_needs_outdoor",
            "a natural-ice figure skating rink is an outdoor rink",
        )
    if clean_surface == "synthetic-ice" and clean_size == "championship":
        raise ValidationError(
            "figure_skating_synthetic_ice_needs_small_rink",
            "a synthetic-ice figure skating rink is a standard or training rink",
        )
    _VENUE.require_kind_ranges(
        clean_size, locals(), capacity=CAPACITY, length_cm=LENGTH_CM, width_cm=WIDTH_CM
    )
    _VENUE.require_venue_shell(
        locals(),
        clean_kind,
        INDOOR_CEILING_CM,
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
    )
    _VENUE.require_flags_from(locals(), "boards scoreboard music_system judging_stand resurfacer")
    if clean_size != "training" and not boards:
        raise ValidationError(
            "figure_skating_rink_needs_boards",
            f"a {clean_size} figure skating rink is skated inside boards",
        )
    if judging_stand and not music_system:
        raise ValidationError(
            "figure_skating_judging_stand_needs_music",
            "a figure skating judging stand judges programs skated to music",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "skate_pairs helmet_sets glove_sets costume_sets"
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm spectator_seats changing_rooms "
        "floodlit boards scoreboard music_system judging_stand resurfacer "
        "skate_pairs helmet_sets glove_sets costume_sets",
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
    skaters: int,
    format: str = "singles",
    purpose: str = "competition",
    division: str = "women",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    judge: str = "",
    technical_specialist: str = "",
    youngest_age: int = 0,
    segment: str = "free-skate",
    routines: int = 1,
    program_minutes: int = 4,
    ice_resurfaced: bool = False,
    music_cleared: bool = False,
    wind_knots: int = 0,
    skates_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    costumes_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level, clean_segment = _VENUE.clean_choices(
        locals(), "format purpose division level segment"
    )
    clean_coach, clean_referee, clean_judge, clean_specialist = _VENUE.optional_names_from(
        locals(), "coach referee judge technical_specialist"
    )
    _VENUE.require_flags_from(locals(), "ice_resurfaced music_cleared")
    if clean_format == "technique-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "figure_skating_technique_not_competitive",
            f"technique practice is not a {clean_purpose}; declare singles, "
            "pairs, ice-dance or synchronized",
        )
    if clean_format in {"pairs", "ice-dance"} and clean_division not in {
        "mixed",
        "junior",
        "masters",
    }:
        raise ValidationError(
            "figure_skating_partnered_division",
            f"{clean_format} is not skated in the {clean_division} division",
        )
    if clean_format == "synchronized" and clean_division == "men":
        raise ValidationError(
            "figure_skating_synchronized_division",
            "synchronized skating is not skated in the men division",
        )
    if clean_format == "ice-dance" and clean_segment not in {
        "rhythm-dance",
        "free-dance",
        "exhibition",
    }:
        raise ValidationError(
            "figure_skating_ice_dance_segment",
            f"ice-dance skates a rhythm dance or free dance, not a {clean_segment}",
        )
    if clean_format != "ice-dance" and clean_segment in {"rhythm-dance", "free-dance"}:
        raise ValidationError(
            "figure_skating_dance_segment",
            f"{clean_format} does not skate a {clean_segment}",
        )
    if clean_segment == "exhibition" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "figure_skating_exhibition_not_competitive",
            f"an exhibition program is not a {clean_purpose}",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose,
        referee=(clean_referee, COMPETITIVE),
        judge=(clean_judge, COMPETITIVE),
        technical_specialist=(clean_specialist, ("championship",)),
    )
    if clean_purpose == "championship" and clean_level == "beginner":
        raise ValidationError(
            "figure_skating_beginner_championship",
            "a figure skating championship is not beginner skating",
        )
    _VENUE.require_players(
        skaters,
        clean_format,
        minimum=MINIMUM_SKATERS[clean_format],
        maximum=MAXIMUM_SKATERS[clean_format],
    )
    if clean_format in {"pairs", "ice-dance"} and skaters % 2:
        raise ValidationError(
            "invalid_figure_skating_skaters",
            f"{clean_format} fields whole partnerships, not {skaters} skaters",
        )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, SUPERVISED_AGE, MASTERS_AGE)
    _VENUE.require_ranges_from(
        locals(), routines=(1, MAX_ROUTINES), program_minutes=(2, 5), wind_knots=(0, 60)
    )
    if clean_segment in {"short-program", "rhythm-dance"} and program_minutes > 3:
        raise ValidationError(
            "invalid_figure_skating_program_minutes",
            f"a {clean_segment} is at most 3 minutes, not {program_minutes}",
        )
    if clean_segment in {"free-skate", "free-dance"} and program_minutes < 3:
        raise ValidationError(
            "invalid_figure_skating_program_minutes",
            f"a {clean_segment} is at least 3 minutes, not {program_minutes}",
        )
    if clean_segment == "exhibition" and program_minutes > 4:
        raise ValidationError(
            "invalid_figure_skating_program_minutes",
            f"an exhibition program is at most 4 minutes, not {program_minutes}",
        )
    if clean_division == "junior" and program_minutes > 4:
        raise ValidationError(
            "invalid_figure_skating_program_minutes",
            f"a junior program is at most 4 minutes, not {program_minutes}",
        )
    if clean_format == "synchronized" and clean_segment == "free-skate" and program_minutes < 4:
        raise ValidationError(
            "invalid_figure_skating_program_minutes",
            f"a synchronized free skate is at least 4 minutes, not {program_minutes}",
        )
    if (
        clean_purpose in COMPETITIVE
        and clean_segment in {"free-skate", "free-dance"}
        and clean_division != "junior"
        and clean_format != "synchronized"
        and program_minutes != 4
    ):
        raise ValidationError(
            "invalid_figure_skating_program_minutes",
            f"a senior {clean_segment} is 4 minutes, not {program_minutes}",
        )
    if clean_format == "synchronized" and routines > 2:
        raise ValidationError(
            "invalid_figure_skating_routines",
            f"a synchronized team skates at most 2 routines, not {routines}",
        )
    if clean_purpose in COMPETITIVE and clean_format in SKATERS_PER_ROUTINE:
        per_routine = SKATERS_PER_ROUTINE[clean_format]
        if routines * per_routine < skaters:
            raise ValidationError(
                "invalid_figure_skating_routines",
                f"{routines} {clean_format} routine(s) field "
                f"{routines * per_routine} skaters, not {skaters}; declare more routines",
            )
    if clean_purpose in COMPETITIVE and not music_cleared:
        raise ValidationError(
            "figure_skating_competition_needs_music",
            f"a figure skating {clean_purpose} skates to cleared music",
        )
    if clean_purpose in COMPETITIVE and not ice_resurfaced:
        raise ValidationError(
            "figure_skating_competition_needs_resurfaced_ice",
            f"a figure skating {clean_purpose} is skated on resurfaced ice",
        )
    _VENUE.require_used_from(skaters, "skaters", locals(), "skates helmets gloves costumes")
    if clean_purpose in COMPETITIVE and skates_used < skaters:
        raise ValidationError(
            "figure_skating_competition_needs_skates",
            f"every skater in a figure skating {clean_purpose} wears skates: "
            f"{skates_used} for {skaters} skaters",
        )
    if clean_purpose in COMPETITIVE and costumes_used < skaters:
        raise ValidationError(
            "figure_skating_competition_needs_costumes",
            f"every skater in a figure skating {clean_purpose} wears a costume: "
            f"{costumes_used} for {skaters} skaters",
        )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, skaters)
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in COMPETITIVE:
        breaks = timedelta(minutes=20 if clean_purpose == "competition" else 30)
        needed = timedelta(minutes=routines * program_minutes) + breaks
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < needed:
            raise ValidationError(
                "figure_skating_window_too_short",
                f"a {routines}-routine {clean_segment} figure skating "
                f"{clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on rink",
            )
    with _VENUE.bookable(conn, rink_id, customer_id) as rink:
        size = str(rink["rink_size"])
        if clean_format == "synchronized" and size == "training":
            raise ValidationError(
                "figure_skating_synchronized_needs_full_rink",
                f"rink {rink['code']} is a training rink; synchronized skating "
                "needs a championship or standard rink",
            )
        if clean_format == "technique-practice" and size == "championship":
            raise ValidationError(
                "figure_skating_technique_needs_small_rink",
                f"rink {rink['code']} is a championship rink; technique practice "
                "is skated on standard or training ice",
            )
        if clean_purpose == "championship" and size != "championship":
            raise ValidationError(
                "figure_skating_championship_needs_championship_rink",
                f"rink {rink['code']} is a {size} rink; a championship is "
                "skated on a championship rink",
            )
        _VENUE.require_room_for(rink, skaters, "skaters")
        for column in ("boards", "music_system", "judging_stand", "resurfacer"):
            _VENUE.require_declared_fitting(
                rink,
                clean_purpose in COMPETITIVE,
                column,
                f"competition_needs_{column}",
                f"{column.replace('_', ' ')} for a {clean_purpose}",
            )
        _VENUE.require_declared_fitting(
            rink,
            clean_purpose == "championship",
            "scoreboard",
            "championship_needs_scoreboard",
            "scoreboard for a championship",
        )
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            rink,
            locals(),
            "skates:skate_pairs helmets:helmet_sets gloves:glove_sets " "costumes:costume_sets",
        )
        return _VENUE.book_from(
            locals(),
            rink,
            skaters,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee judge:clean_judge "
            "technical_specialist:clean_specialist youngest_age "
            "segment:clean_segment routines program_minutes ice_resurfaced "
            "music_cleared wind_knots skates_used helmets_used gloves_used "
            "costumes_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def figure_skating_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit boards scoreboard music_system judging_stand resurfacer",
        venue_sums="spectator_seats changing_rooms skate_pairs "
        "helmet_sets glove_sets costume_sets",
        booking_sums="skaters:guests routines program_minutes skates_used "
        "helmets_used gloves_used costumes_used",
        booking_by="format purpose division level segment",
    )
