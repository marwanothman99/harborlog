"""Marina speed skating oval bookings.

An oval is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
five hours, so one session ending at 18:00 and another starting at 18:00 do not clash.
Ovals are indoor or outdoor and championship, standard or training sized, and the shape
is held to the oval actually built: a championship oval is the full 400-metre circuit,
a standard oval is smaller, and a training oval smaller again, each with its own
capacity, length, width and lane count. The length ranges do not overlap, so a
transposed size is refused rather than recorded. Natural ice is an outdoor surface and
synthetic ice never carries a championship; only an indoor oval records a ceiling. A
booking declares its format -- long-track pair racing, short-track pack racing, a
mass start, a team pursuit, or technique practice -- its purpose, division and level,
the distance and heats it will run, the lanes it will use, and the skates, helmets,
gloves, suits and timing chips it will hire. Coaching and advanced play name their
coach, a race names its referee and timekeeper, a championship a distinct starter and
is not beginner play, and a competitive session is timed, padded and skated on
resurfaced ice, a championship in front of a scoreboard with a photo finish. The heats
must be enough for the field the format puts on the ice at once -- pairs in long-track,
packs of six in short-track and team pursuit, one mass-start field -- and the window
must hold the racing clock plus breaks. Nobody under six skates, under-fourteens skate
shorter distances under a named coach, every competitive skater wears skates, a helmet
and gloves and carries a timing chip, an unlit outdoor oval closes at 19:00, and
equipment beyond the skaters, or beyond the oval's inventory, is refused whole rather
than trimmed.

The hourly rate, deposit and per-skate, per-helmet, per-glove, per-suit and per-chip
hire prices are snapshotted at booking time; the deposit is held outside the invoice
and settled explicitly, returned or forfeited, never netted against the bill. The
shared venue mechanics live in ``venue_common``; this module carries the speed skating
names, codes, the oval-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, venue_bookings
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

OVAL_KINDS = ("indoor", "outdoor")
OVAL_SIZES = ("championship", "standard", "training")
SURFACES = ("artificial-ice", "natural-ice", "synthetic-ice")
FORMATS = ("long-track", "short-track", "mass-start", "team-pursuit", "technique-practice")
PURPOSES = ("race", "practice", "coaching", "championship")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
COMPETITIVE = ("race", "championship")
MAX_SPECTATOR_SEATS = 5000
MAX_CHANGING_ROOMS = 8
MAX_TIMING_CHIPS = 96
MAX_HEATS = 24
# A championship oval is the full 400-metre circuit, roughly
# 150 metres long by 60 wide; a standard oval is smaller, and
# a training oval smaller again. The length ranges do not
# overlap, so a transposed size is refused.
LENGTH_CM = {"championship": (14500, 16000), "standard": (12000, 14400), "training": (8000, 11900)}
WIDTH_CM = {"championship": (5500, 7000), "standard": (4500, 5400), "training": (3000, 4400)}
CAPACITY = {"championship": (24, 48), "standard": (16, 36), "training": (8, 24)}
LANES = {"championship": (2, 3), "standard": (2, 3), "training": (1, 2)}
# A raised blade in a hall needs headroom; an outdoor oval
# records no ceiling at all.
INDOOR_CEILING_CM = (800, 2000)
# Past this declared wind a skater at full stretch on an
# outdoor oval is racing the weather, not the clock.
MAX_WIND_KNOTS = 20
# Nobody under six skates; under-fourteens skate shorter
# distances under a named coach. Zero declares no youngest
# skater.
MINIMUM_AGE = 6
JUNIOR_AGE = 14
HELMET_AGE = 18
MASTERS_AGE = 35
# A session window holds the racing clock plus warm-up,
# resurfacing and presentations: twenty minutes around a
# race meeting, thirty around a championship.
RACE_BREAKS = timedelta(minutes=20)
CHAMPIONSHIP_BREAKS = timedelta(minutes=30)
MINIMUM_SKATERS = {
    "long-track": 2,
    "short-track": 4,
    "mass-start": 6,
    "team-pursuit": 6,
    "technique-practice": 1,
}
# The field each format puts on the ice in one heat: pairs
# against the clock, packs of six, one mass-start field.
SKATERS_PER_HEAT = {
    "long-track": 2,
    "short-track": 6,
    "mass-start": 36,
    "team-pursuit": 6,
    "technique-practice": 24,
}
LANES_USED = {
    "long-track": 2,
    "short-track": 1,
    "mass-start": 2,
    "team-pursuit": 2,
    "technique-practice": None,
}
DISTANCES_M = {
    "long-track": (500, 1000, 1500, 3000, 5000, 10000),
    "short-track": (500, 1000, 1500, 3000),
    "mass-start": (1600,),
    "team-pursuit": (2400, 3200),
    "technique-practice": (500, 1000, 1500, 3000, 5000),
}
# Minutes one heat of each distance holds the ice, from the
# gun to the last skater clear and the next pair called.
HEAT_MINUTES = {
    500: 2,
    1000: 3,
    1500: 4,
    1600: 4,
    2400: 5,
    3000: 6,
    3200: 6,
    5000: 9,
    10000: 16,
}

_VENUE = venue_bookings.bind_venue(
    "speed_skating",
    "oval",
    5,
    hire="skate helmet glove suit chip=Timing_chip_hire",
    kinds=OVAL_KINDS,
    choices={
        "oval_size": OVAL_SIZES,
        "surface": SURFACES,
        "format": FORMATS,
        "purpose": PURPOSES,
        "division": DIVISIONS,
    },
)


def create_oval(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    oval_size: str = "championship",
    surface: str = "artificial-ice",
    capacity: int,
    length_cm: int,
    width_cm: int,
    ceiling_cm: int = 0,
    lanes: int = 2,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    timing_system: bool = False,
    photo_finish: bool = False,
    safety_padding: bool = False,
    resurfacer: bool = False,
    skate_pairs: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    suit_sets: int = 0,
    timing_chips: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    skate_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    suit_cents: int = 0,
    chip_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind oval_size surface")
    # Natural ice is frozen outdoors; a championship is never
    # decided on synthetic ice.
    if clean_surface == "natural-ice" and clean_kind != "outdoor":
        raise ValidationError(
            "speed_skating_natural_ice_needs_outdoor",
            "a natural-ice speed skating oval is an outdoor oval",
        )
    if clean_size == "championship" and clean_surface == "synthetic-ice":
        raise ValidationError(
            "speed_skating_championship_surface",
            "a championship speed skating oval is artificial-ice or "
            "natural-ice, not synthetic-ice",
        )
    _VENUE.require_kind_ranges(
        clean_size,
        locals(),
        capacity=CAPACITY,
        length_cm=LENGTH_CM,
        width_cm=WIDTH_CM,
        lanes=LANES,
    )
    _VENUE.require_ceiling(clean_kind, ceiling_cm, *INDOOR_CEILING_CM)
    _VENUE.require_capped(
        locals(),
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        timing_chips=MAX_TIMING_CHIPS,
    )
    _VENUE.require_floodlit(clean_kind, floodlit)
    _VENUE.require_flags_from(
        locals(), "scoreboard timing_system photo_finish safety_padding resurfacer"
    )
    # A photo finish is read off the timing system; neither
    # stands alone.
    if photo_finish and not timing_system:
        raise ValidationError(
            "speed_skating_photo_finish_needs_timing",
            "a speed skating photo finish is read off a timing system",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "skate_pairs helmet_sets glove_sets suit_sets"
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind oval_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm lanes spectator_seats "
        "changing_rooms floodlit scoreboard timing_system photo_finish "
        "safety_padding resurfacer skate_pairs helmet_sets glove_sets "
        "suit_sets timing_chips",
    )


get_oval, list_ovals, set_oval_status = _VENUE.venues()


def book_oval(
    conn: sqlite3.Connection,
    actor: str,
    *,
    oval_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    skaters: int,
    format: str = "long-track",
    purpose: str = "race",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    timekeeper: str = "",
    starter: str = "",
    youngest_age: int = 0,
    distance_m: int = 1500,
    heats: int = 1,
    lanes_used: int = 2,
    ice_resurfaced: bool = False,
    wind_knots: int = 0,
    skates_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    suits_used: int = 0,
    chips_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_timekeeper, clean_starter = _VENUE.optional_names_from(
        locals(), "coach referee timekeeper starter"
    )
    if clean_format == "technique-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "speed_skating_technique_not_competitive",
            f"technique practice is not a {clean_purpose}; declare long-track, "
            "short-track, mass-start or team-pursuit",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose,
        referee=(clean_referee, COMPETITIVE),
        timekeeper=(clean_timekeeper, COMPETITIVE),
        starter=(clean_starter, ("championship",)),
    )
    if clean_purpose == "championship" and clean_level == "beginner":
        raise ValidationError(
            "speed_skating_beginner_championship",
            "a speed skating championship is not beginner skating",
        )
    _VENUE.require_players(skaters, clean_format, minimum=MINIMUM_SKATERS[clean_format])
    _VENUE.require_age(youngest_age, MINIMUM_AGE, supervised_age=JUNIOR_AGE, coach=clean_coach)
    _VENUE.require_junior_division(clean_division, youngest_age, MINIMUM_AGE)
    _VENUE.require_masters_division(clean_division, youngest_age, MASTERS_AGE)
    _VENUE.require_range(distance_m, 500, 10000, "distance_m")
    if distance_m not in DISTANCES_M[clean_format]:
        allowed = ", ".join(str(distance) for distance in DISTANCES_M[clean_format])
        raise ValidationError(
            "invalid_speed_skating_distance_m",
            f"speed skating {clean_format} is raced over {allowed} metres, not {distance_m}",
        )
    # The long distances belong to the senior divisions: the
    # women's and masters' longest race is 5000 metres, a
    # junior's 3000, and the youngest skate shorter still.
    if clean_division in {"women", "masters"} and distance_m > 5000:
        raise ValidationError(
            "invalid_speed_skating_distance_m",
            f"a {clean_division} speed skating race is at most 5000 metres, not {distance_m}",
        )
    if clean_division == "junior" and distance_m > 3000:
        raise ValidationError(
            "invalid_speed_skating_distance_m",
            f"a junior speed skating race is at most 3000 metres, not {distance_m}",
        )
    if 0 < youngest_age < 12 and distance_m > 1000:
        raise ValidationError(
            "invalid_speed_skating_distance_m",
            f"under-12 speed skaters race at most 1000 metres, not {distance_m}",
        )
    if 0 < youngest_age < JUNIOR_AGE and distance_m > 1500:
        raise ValidationError(
            "invalid_speed_skating_distance_m",
            f"under-{JUNIOR_AGE} speed skaters race at most 1500 metres, not {distance_m}",
        )
    _VENUE.require_range(heats, 1, MAX_HEATS, "heats")
    # The heats must field the skaters the format puts on the
    # ice at once; a mass start is one field, never heats.
    per_heat = SKATERS_PER_HEAT[clean_format]
    if clean_format == "mass-start" and heats != 1:
        raise ValidationError(
            "invalid_speed_skating_heats",
            f"a mass start is one field, not {heats} heats",
        )
    if clean_purpose in COMPETITIVE and heats * per_heat < skaters:
        raise ValidationError(
            "invalid_speed_skating_heats",
            f"{heats} {clean_format} heat(s) field {heats * per_heat} skaters, "
            f"not {skaters}; declare more heats",
        )
    _VENUE.require_range(lanes_used, 1, 3, "lanes_used")
    expected_lanes = LANES_USED[clean_format]
    if expected_lanes is not None and lanes_used != expected_lanes:
        raise ValidationError(
            "invalid_speed_skating_lanes_used",
            f"speed skating {clean_format} uses {expected_lanes} lane(s), not {lanes_used}",
        )
    _VENUE.require_flags_from(locals(), "ice_resurfaced")
    if clean_purpose in COMPETITIVE and not ice_resurfaced:
        raise ValidationError(
            "speed_skating_race_needs_resurfaced_ice",
            f"a speed skating {clean_purpose} is skated on resurfaced ice",
        )
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60))
    _VENUE.require_used_from(skaters, "skaters", locals(), "skates helmets gloves suits chips")
    # Every competitive skater wears skates, a helmet and
    # gloves and carries a timing chip; a championship field
    # races in suits.
    if clean_purpose in COMPETITIVE:
        for item, phrase in (
            ("skates", "wears skates"),
            ("helmets", "wears a helmet"),
            ("gloves", "wears gloves"),
            ("chips", "carries a timing chip"),
        ):
            used = {
                "skates": skates_used,
                "helmets": helmets_used,
                "gloves": gloves_used,
                "chips": chips_used,
            }[item]
            if used < skaters:
                raise ValidationError(
                    f"speed_skating_race_needs_{item}",
                    f"every skater in a speed skating {clean_purpose} {phrase}: "
                    f"{used} for {skaters} skaters",
                )
    if clean_purpose == "championship" and suits_used < skaters:
        raise ValidationError(
            "speed_skating_championship_needs_suits",
            f"every skater in a speed skating championship races in a suit: "
            f"{suits_used} for {skaters} skaters",
        )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, skaters)
    _VENUE.parse_booking_window(starts_at, ends_at)
    if clean_purpose in COMPETITIVE:
        breaks = RACE_BREAKS if clean_purpose == "race" else CHAMPIONSHIP_BREAKS
        needed = timedelta(minutes=heats * HEAT_MINUTES[distance_m]) + breaks
        window = parse_datetime(ends_at, "ends_at") - parse_datetime(starts_at, "starts_at")
        if window < needed:
            raise ValidationError(
                "speed_skating_window_too_short",
                f"a {heats}-heat {distance_m}-metre {clean_format} speed skating "
                f"{clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on oval",
            )
    with _VENUE.bookable(conn, oval_id, customer_id, skaters, "skaters") as oval:
        size = str(oval["oval_size"])
        if clean_format in {"long-track", "mass-start", "team-pursuit"} and size == "training":
            raise ValidationError(
                "speed_skating_format_needs_full_oval",
                f"oval {oval['code']} is a training oval; {clean_format} needs a "
                "championship or standard oval",
            )
        if clean_format == "short-track" and size == "championship":
            raise ValidationError(
                "speed_skating_short_track_needs_small_oval",
                f"oval {oval['code']} is a championship oval; short-track is "
                "skated on a standard or training oval",
            )
        if lanes_used > store.as_int(oval["lanes"]):
            raise ValidationError(
                "speed_skating_lanes_beyond_oval",
                f"oval {oval['code']} carries {oval['lanes']} lane(s), not {lanes_used}",
            )
        for column in ("timing_system", "safety_padding", "resurfacer"):
            _VENUE.require_declared_fitting(
                oval,
                clean_purpose in COMPETITIVE,
                column,
                f"race_needs_{column}",
                f"{column.replace('_', ' ')} for a {clean_purpose}",
            )
        for column in ("scoreboard", "photo_finish"):
            _VENUE.require_declared_fitting(
                oval,
                clean_purpose == "championship",
                column,
                f"championship_needs_{column}",
                f"{column.replace('_', ' ')} for a championship",
            )
        _VENUE.require_outdoor(oval, locals(), MAX_WIND_KNOTS)
        _VENUE.require_held_from(
            oval,
            locals(),
            "skates:skate_pairs helmets:helmet_sets gloves:glove_sets "
            "suits:suit_sets chips:timing_chips",
        )
        return _VENUE.book_from(
            locals(),
            oval,
            skaters,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee timekeeper:clean_timekeeper "
            "starter:clean_starter youngest_age distance_m heats lanes_used "
            "ice_resurfaced wind_knots skates_used helmets_used gloves_used "
            "suits_used chips_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def speed_skating_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind oval_size surface",
        flagged="floodlit scoreboard timing_system photo_finish safety_padding resurfacer",
        venue_sums="lanes spectator_seats changing_rooms skate_pairs "
        "helmet_sets glove_sets suit_sets timing_chips",
        booking_sums="skaters:guests heats lanes_used skates_used "
        "helmets_used gloves_used suits_used chips_used",
        booking_by="format purpose division level",
    )
