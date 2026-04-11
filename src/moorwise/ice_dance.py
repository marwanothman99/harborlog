"""Marina ice dance rink bookings.

A rink is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours, so one session ending at 18:00 and another starting at 18:00 do not clash.
Rinks are indoor or outdoor and championship, standard or training sized, and the
shape is held to the rink actually built: a championship rink is the full international
sheet, a standard rink is smaller, and a training rink smaller again, each with its own
capacity, length and width. The length ranges do not overlap, so a transposed size is
refused rather than recorded. Natural ice is an outdoor surface and synthetic ice never
carries a championship; only an indoor rink records a ceiling, and a championship or
standard rink is boarded. A booking declares its format -- a rhythm dance, a free
dance, a pattern dance, a solo dance, or technique practice -- its purpose, division
and level, the program length, performances and lifts it will skate, and the skates,
costumes, gloves and helmets it will hire. Coaching and advanced skating name their
coach, a competition names its referee and technical specialist, a championship a
distinct technical controller besides and is not beginner skating, and a competitive
session skates a declared program to declared music on resurfaced ice in front of a
judges' stand with a sound system and a resurfacer, a championship on a championship
rink with a scoreboard and a kiss-and-cry. Couple formats field couples in the mixed,
junior or masters divisions, the performances must field the dancers the format puts
on the ice, and the window must hold every program plus its changeover and breaks.
Nobody under five dances, under-fourteens dance under a named coach with no lifts for
the under-twelves, every competitive dancer wears skates and a costume, a championship
field gloves besides, an unlit outdoor rink closes at 19:00, and equipment beyond the
dancers, or beyond the rink's inventory, is refused whole rather than trimmed.

The hourly rate, deposit and per-skate, per-costume, per-glove and per-helmet hire
prices are snapshotted at booking time; the deposit is held outside the invoice and
settled explicitly, returned or forfeited, never netted against the bill. The shared
venue mechanics live in ``venue_common``; this module carries the ice dance names,
codes, the rink-shape and booking gates and the report.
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
FORMATS = ("rhythm-dance", "free-dance", "pattern-dance", "solo-dance", "technique-practice")
PURPOSES = ("competition", "practice", "coaching", "championship")
DIVISIONS = ("mixed", "women", "men", "junior", "masters")
COMPETITIVE = ("competition", "championship")
COUPLE_FORMATS = ("rhythm-dance", "free-dance", "pattern-dance")
MAX_SPECTATOR_SEATS = 3000
MAX_CHANGING_ROOMS = 8
MAX_PERFORMANCES = 24
MAX_LIFTS = 5
# A championship rink is the full international sheet, sixty
# metres by thirty; a standard rink is smaller, and a training
# rink smaller again. The length ranges do not overlap, so a
# transposed size is refused.
LENGTH_CM = {"championship": (5600, 6100), "standard": (4500, 5500), "training": (3000, 4400)}
WIDTH_CM = {"championship": (2600, 3000), "standard": (2200, 2500), "training": (1500, 2100)}
CAPACITY = {"championship": (12, 24), "standard": (8, 16), "training": (4, 12)}
# A lift in a hall needs headroom; an outdoor rink records no
# ceiling at all.
INDOOR_CEILING_CM = (600, 1500)
# Past this declared wind a costume and a music cue on an
# outdoor rink are fighting the weather, not the program.
MAX_WIND_KNOTS = 15
# Nobody under five dances; under-fourteens dance under a
# named coach and under-twelves are not lifted. Zero declares
# no youngest dancer.
MINIMUM_AGE = 5
JUNIOR_AGE = 14
HELMET_AGE = 18
MASTERS_AGE = 35
LIFT_AGE = 12
# A session window holds every program plus its changeover,
# warm-up and presentations: twenty minutes around a
# competition, thirty around a championship.
COMPETITION_BREAKS = timedelta(minutes=20)
CHAMPIONSHIP_BREAKS = timedelta(minutes=30)
CHANGEOVER_MINUTES = 2
MINIMUM_DANCERS = {
    "rhythm-dance": 2,
    "free-dance": 2,
    "pattern-dance": 2,
    "solo-dance": 1,
    "technique-practice": 1,
}
# The program each format skates: a rhythm dance holds three
# minutes, a senior free dance four, a pattern dance two, and
# a solo or technique program two to four by declaration. A
# junior free dance is the shorter program.
PROGRAM_MINUTES = {
    "rhythm-dance": (3,),
    "free-dance": (3, 4),
    "pattern-dance": (2,),
    "solo-dance": (2, 3),
    "technique-practice": (2, 3, 4),
}
# The lifts each format carries: one in the rhythm dance, up
# to three in the free dance, and none where nobody is lifted.
MAX_FORMAT_LIFTS = {
    "rhythm-dance": 1,
    "free-dance": 3,
    "pattern-dance": 0,
    "solo-dance": 0,
    "technique-practice": 3,
}

_VENUE = venue_bookings.bind_venue(
    "ice_dance",
    "rink",
    5,
    hire="skate costume glove helmet",
    kinds=RINK_KINDS,
    choices={"rink_size": RINK_SIZES},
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
    scoreboard: bool = False,
    sound_system: bool = False,
    judges_stand: bool = False,
    kiss_and_cry: bool = False,
    boards: bool = False,
    resurfacer: bool = False,
    skate_pairs: int = 0,
    costume_sets: int = 0,
    glove_sets: int = 0,
    helmet_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    skate_cents: int = 0,
    costume_cents: int = 0,
    glove_cents: int = 0,
    helmet_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    # Natural ice is frozen outdoors; a championship is never
    # decided on synthetic ice.
    if clean_surface == "natural-ice" and clean_kind != "outdoor":
        raise ValidationError(
            "ice_dance_natural_ice_needs_outdoor",
            "a natural-ice ice dance rink is an outdoor rink",
        )
    if clean_size == "championship" and clean_surface == "synthetic-ice":
        raise ValidationError(
            "ice_dance_championship_surface",
            "a championship ice dance rink is artificial-ice or " "natural-ice, not synthetic-ice",
        )
    _VENUE.require_kind_ranges(
        clean_size,
        locals(),
        capacity=CAPACITY,
        length_cm=LENGTH_CM,
        width_cm=WIDTH_CM,
    )
    _VENUE.require_venue_shell(
        locals(),
        clean_kind,
        INDOOR_CEILING_CM,
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
    )
    _VENUE.require_flags_from(
        locals(), "scoreboard sound_system judges_stand kiss_and_cry boards resurfacer"
    )
    # A championship or standard rink is boarded; the
    # kiss-and-cry waits beside the judges' stand.
    if clean_size != "training" and not boards:
        raise ValidationError(
            "ice_dance_rink_needs_boards",
            f"a {clean_size} ice dance rink is boarded",
        )
    if kiss_and_cry and not judges_stand:
        raise ValidationError(
            "ice_dance_kiss_and_cry_needs_judges_stand",
            "an ice dance kiss-and-cry waits beside a judges' stand",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "skate_pairs costume_sets glove_sets helmet_sets"
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm spectator_seats changing_rooms "
        "floodlit scoreboard sound_system judges_stand kiss_and_cry "
        "boards resurfacer skate_pairs costume_sets glove_sets helmet_sets",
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
    dancers: int,
    format: str = "free-dance",
    purpose: str = "competition",
    division: str = "mixed",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    technical_controller: str = "",
    technical_specialist: str = "",
    youngest_age: int = 0,
    program_minutes: int = 4,
    performances: int = 1,
    lifts: int = 0,
    music_declared: bool = False,
    ice_resurfaced: bool = False,
    wind_knots: int = 0,
    skates_used: int = 0,
    costumes_used: int = 0,
    gloves_used: int = 0,
    helmets_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_controller, clean_specialist = _VENUE.optional_names_from(
        locals(), "coach referee technical_controller technical_specialist"
    )
    if clean_format == "technique-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "ice_dance_technique_not_competitive",
            f"technique practice is not a {clean_purpose}; declare rhythm-dance, "
            "free-dance, pattern-dance or solo-dance",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose,
        referee=(clean_referee, COMPETITIVE),
        technical_specialist=(clean_specialist, COMPETITIVE),
        technical_controller=(clean_controller, ("championship",)),
    )
    if clean_purpose == "championship" and clean_level == "beginner":
        raise ValidationError(
            "ice_dance_beginner_championship",
            "an ice dance championship is not beginner dancing",
        )
    _VENUE.require_players(dancers, clean_format, minimum=MINIMUM_DANCERS[clean_format])
    # Couple formats field couples: an even party in the
    # mixed, junior or masters division, never a men's or
    # women's field.
    if clean_format in COUPLE_FORMATS:
        if dancers % 2:
            raise ValidationError(
                "invalid_ice_dance_dancers",
                f"ice dance {clean_format} fields couples, not {dancers} dancers",
            )
        if clean_division in {"men", "women"}:
            raise ValidationError(
                "ice_dance_couple_division",
                f"ice dance {clean_format} is danced by couples in the mixed, "
                f"junior or masters division, not {clean_division}",
            )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, JUNIOR_AGE, MASTERS_AGE)
    _VENUE.require_range(program_minutes, 2, 4, "program_minutes")
    if program_minutes not in PROGRAM_MINUTES[clean_format]:
        allowed = ", ".join(str(minutes) for minutes in PROGRAM_MINUTES[clean_format])
        raise ValidationError(
            "invalid_ice_dance_program_minutes",
            f"an ice dance {clean_format} program is {allowed} minutes, " f"not {program_minutes}",
        )
    # A junior free dance is the shorter program; the senior
    # divisions skate the full four minutes in competition.
    if clean_format == "free-dance" and clean_division == "junior" and program_minutes > 3:
        raise ValidationError(
            "invalid_ice_dance_program_minutes",
            f"a junior ice dance free dance is at most 3 minutes, not {program_minutes}",
        )
    if (
        clean_format == "free-dance"
        and clean_purpose in COMPETITIVE
        and clean_division != "junior"
        and program_minutes != 4
    ):
        raise ValidationError(
            "invalid_ice_dance_program_minutes",
            f"a senior ice dance free dance {clean_purpose} program is "
            f"4 minutes, not {program_minutes}",
        )
    _VENUE.require_range(performances, 1, MAX_PERFORMANCES, "performances")
    # The performances must field the dancers: couples in the
    # couple formats, one dancer at a time in a solo dance.
    per_performance = 2 if clean_format in COUPLE_FORMATS else 1
    if clean_purpose in COMPETITIVE and performances * per_performance < dancers:
        raise ValidationError(
            "invalid_ice_dance_performances",
            f"{performances} {clean_format} performance(s) field "
            f"{performances * per_performance} dancers, not {dancers}; "
            "declare more performances",
        )
    _VENUE.require_range(lifts, 0, MAX_LIFTS, "lifts")
    if lifts > MAX_FORMAT_LIFTS[clean_format]:
        raise ValidationError(
            "invalid_ice_dance_lifts",
            f"an ice dance {clean_format} program carries at most "
            f"{MAX_FORMAT_LIFTS[clean_format]} lift(s), not {lifts}",
        )
    if clean_purpose in COMPETITIVE and clean_format == "rhythm-dance" and lifts != 1:
        raise ValidationError(
            "invalid_ice_dance_lifts",
            f"a competitive ice dance rhythm dance carries one lift, not {lifts}",
        )
    if clean_purpose in COMPETITIVE and clean_format == "free-dance" and lifts < 2:
        raise ValidationError(
            "invalid_ice_dance_lifts",
            f"a competitive ice dance free dance carries at least two lifts, not {lifts}",
        )
    if 0 < youngest_age < LIFT_AGE and lifts:
        raise ValidationError(
            "ice_dance_junior_lifts",
            f"under-{LIFT_AGE} ice dancers are not lifted: {lifts} lift(s) declared",
        )
    _VENUE.require_flags_from(locals(), "music_declared ice_resurfaced")
    if clean_purpose in COMPETITIVE and not music_declared:
        raise ValidationError(
            "ice_dance_competition_needs_music",
            f"an ice dance {clean_purpose} skates to declared music",
        )
    if clean_purpose in COMPETITIVE and not ice_resurfaced:
        raise ValidationError(
            "ice_dance_competition_needs_resurfaced_ice",
            f"an ice dance {clean_purpose} is skated on resurfaced ice",
        )
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60))
    _VENUE.require_used_from(dancers, "dancers", locals(), "skates costumes gloves helmets")
    # Every competitive dancer wears skates and a costume; a
    # championship field wears gloves besides.
    if clean_purpose in COMPETITIVE:
        for item, phrase, used in (
            ("skates", "wears skates", skates_used),
            ("costumes", "wears a costume", costumes_used),
        ):
            if used < dancers:
                raise ValidationError(
                    f"ice_dance_competition_needs_{item}",
                    f"every dancer in an ice dance {clean_purpose} {phrase}: "
                    f"{used} for {dancers} dancers",
                )
    if clean_purpose == "championship" and gloves_used < dancers:
        raise ValidationError(
            "ice_dance_championship_needs_gloves",
            f"every dancer in an ice dance championship wears gloves: "
            f"{gloves_used} for {dancers} dancers",
        )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, dancers)
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in COMPETITIVE:
        breaks = COMPETITION_BREAKS if clean_purpose == "competition" else CHAMPIONSHIP_BREAKS
        needed = timedelta(minutes=performances * (program_minutes + CHANGEOVER_MINUTES)) + breaks
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < needed:
            raise ValidationError(
                "ice_dance_window_too_short",
                f"a {performances}-performance {program_minutes}-minute "
                f"{clean_format} ice dance {clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on rink",
            )
    with _VENUE.bookable(conn, rink_id, customer_id, dancers, "dancers") as rink:
        size = str(rink["rink_size"])
        if clean_format in {"rhythm-dance", "free-dance"} and size == "training":
            raise ValidationError(
                "ice_dance_format_needs_full_rink",
                f"rink {rink['code']} is a training rink; {clean_format} needs a "
                "championship or standard rink",
            )
        if clean_purpose == "championship" and size != "championship":
            raise ValidationError(
                "ice_dance_championship_needs_championship_rink",
                f"rink {rink['code']} is a {size} rink; an ice dance championship "
                "is danced on a championship rink",
            )
        for column in ("sound_system", "judges_stand", "resurfacer"):
            _VENUE.require_declared_fitting(
                rink,
                clean_purpose in COMPETITIVE,
                column,
                f"competition_needs_{column}",
                f"{column.replace('_', ' ')} for a {clean_purpose}",
            )
        for column in ("scoreboard", "kiss_and_cry"):
            _VENUE.require_declared_fitting(
                rink,
                clean_purpose == "championship",
                column,
                f"championship_needs_{column}",
                f"{column.replace('_', ' ')} for a championship",
            )
        _VENUE.require_outdoor(rink, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            rink,
            locals(),
            "skates:skate_pairs costumes:costume_sets gloves:glove_sets " "helmets:helmet_sets",
        )
        return _VENUE.book_from(
            locals(),
            rink,
            dancers,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee technical_controller:clean_controller "
            "technical_specialist:clean_specialist youngest_age "
            "program_minutes performances lifts music_declared "
            "ice_resurfaced wind_knots skates_used costumes_used "
            "gloves_used helmets_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def ice_dance_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard sound_system judges_stand kiss_and_cry boards resurfacer",
        venue_sums="spectator_seats changing_rooms skate_pairs costume_sets "
        "glove_sets helmet_sets",
        booking_sums="dancers:guests program_minutes performances lifts "
        "skates_used costumes_used gloves_used helmets_used",
        booking_by="format purpose division level",
    )
