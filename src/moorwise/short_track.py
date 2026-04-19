"""Marina short track rink bookings.

A rink is hired exclusively for a half-open window ``[starts_at, ends_at)`` of at most
four hours, so one session ending at 18:00 and another starting at 18:00 do not clash.
Rinks are indoor or outdoor and championship, standard or training sized, and the
shape is held to the rink actually built: a championship rink is the full hockey sheet
carrying the 111-metre circuit, a standard rink is smaller, and a training rink smaller
again, each with its own capacity, length, width and track length. The length ranges
do not overlap, so a transposed size is refused rather than recorded. Natural ice is
an outdoor surface and synthetic ice never carries a championship; only an indoor rink
records a ceiling. A booking declares its format -- individual pack racing, a relay, a
mixed relay, or technique practice -- its purpose, division and level, the distance
and heats it will run, and the skates, helmets, gloves, suits, neck guards and timing
chips it will hire. Coaching and advanced play name their coach, a race names its
referee and starter, a championship a distinct timekeeper and is not beginner play,
and a competitive session is padded and skated on resurfaced ice, a championship on a
championship rink in front of a scoreboard with timing and a photo finish. The heats
must be enough for the field the format puts on the ice at once -- packs of six in
individual racing, two relay teams of four -- and the window must hold the racing
clock plus breaks. Nobody under six skates, under-fourteens skate shorter distances
under a named coach, every competitive skater wears skates, a helmet, gloves and a
neck guard and carries a timing chip, an unlit outdoor rink closes at 19:00, and
equipment beyond the skaters, or beyond the rink's inventory, is refused whole rather
than trimmed.

The hourly rate, deposit and per-skate, per-helmet, per-glove, per-suit, per-neck-guard
and per-chip hire prices are snapshotted at booking time; the deposit is held outside
the invoice and settled explicitly, returned or forfeited, never netted against the
bill. The shared venue mechanics live in ``venue_common``; this module carries the
short track names, codes, the rink-shape and booking gates and the report.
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
FORMATS = ("individual", "relay", "mixed-relay", "technique-practice")
PURPOSES = ("race", "practice", "coaching", "championship")
DIVISIONS = ("men", "women", "mixed", "junior", "masters")
COMPETITIVE = ("race", "championship")
MAX_SPECTATOR_SEATS = 3000
MAX_CHANGING_ROOMS = 8
MAX_TIMING_CHIPS = 72
MAX_HEATS = 24
# A championship rink is the full 60-by-30-metre hockey sheet
# carrying the 111-metre circuit; a standard rink is smaller,
# and a training rink smaller again on a shorter circuit. The
# length ranges do not overlap, so a transposed size is
# refused.
LENGTH_CM = {"championship": (5800, 6100), "standard": (5000, 5700), "training": (3500, 4900)}
WIDTH_CM = {"championship": (2800, 3000), "standard": (2400, 2700), "training": (1800, 2300)}
CAPACITY = {"championship": (24, 36), "standard": (16, 28), "training": (8, 20)}
TRACK_M = {"championship": (111, 111), "standard": (100, 111), "training": (85, 100)}
# A raised blade in a hall needs headroom; an outdoor rink
# records no ceiling at all.
INDOOR_CEILING_CM = (500, 1500)
# Past this declared wind a skater at full stretch on an
# outdoor rink is racing the weather, not the clock.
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
    "individual": 4,
    "relay": 8,
    "mixed-relay": 8,
    "technique-practice": 1,
}
# The field each format puts on the ice in one heat: packs of
# six against each other, two relay teams of four.
SKATERS_PER_HEAT = {
    "individual": 6,
    "relay": 8,
    "mixed-relay": 8,
    "technique-practice": 20,
}
DISTANCES_M = {
    "individual": (500, 1000, 1500, 3000),
    "relay": (3000, 5000),
    "mixed-relay": (2000,),
    "technique-practice": (500, 1000, 1500),
}
# Minutes one heat of each distance holds the ice, from the
# gun to the last skater clear and the next pack called.
HEAT_MINUTES = {500: 3, 1000: 4, 1500: 5, 2000: 6, 3000: 8, 5000: 12}

_VENUE = venue_bookings.bind_venue(
    "short_track",
    "rink",
    4,
    hire="skate helmet glove suit neck_guard chip=Timing_chip_hire",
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
    track_m: int = 111,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    scoreboard: bool = False,
    timing_system: bool = False,
    photo_finish: bool = False,
    safety_mats: bool = False,
    resurfacer: bool = False,
    skate_pairs: int = 0,
    helmet_sets: int = 0,
    glove_sets: int = 0,
    suit_sets: int = 0,
    neck_guard_sets: int = 0,
    timing_chips: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    skate_cents: int = 0,
    helmet_cents: int = 0,
    glove_cents: int = 0,
    suit_cents: int = 0,
    neck_guard_cents: int = 0,
    chip_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_size, clean_surface = _VENUE.clean_choices(locals(), "kind rink_size surface")
    # Natural ice is frozen outdoors; a championship is never
    # decided on synthetic ice.
    if clean_surface == "natural-ice" and clean_kind != "outdoor":
        raise ValidationError(
            "short_track_natural_ice_needs_outdoor",
            "a natural-ice short track rink is an outdoor rink",
        )
    if clean_size == "championship" and clean_surface == "synthetic-ice":
        raise ValidationError(
            "short_track_championship_surface",
            "a championship short track rink is artificial-ice or "
            "natural-ice, not synthetic-ice",
        )
    _VENUE.require_kind_ranges(
        clean_size,
        locals(),
        capacity=CAPACITY,
        length_cm=LENGTH_CM,
        width_cm=WIDTH_CM,
        track_m=TRACK_M,
    )
    _VENUE.require_venue_shell(
        locals(),
        clean_kind,
        INDOOR_CEILING_CM,
        spectator_seats=MAX_SPECTATOR_SEATS,
        changing_rooms=MAX_CHANGING_ROOMS,
        timing_chips=MAX_TIMING_CHIPS,
    )
    _VENUE.require_flags_from(
        locals(), "scoreboard timing_system photo_finish safety_mats resurfacer"
    )
    # A photo finish is read off the timing system; neither
    # stands alone.
    if photo_finish and not timing_system:
        raise ValidationError(
            "short_track_photo_finish_needs_timing",
            "a short track photo finish is read off a timing system",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "skate_pairs helmet_sets glove_sets suit_sets neck_guard_sets"
    )
    return _VENUE.create_from(
        locals(),
        "kind:clean_kind rink_size:clean_size surface:clean_surface "
        "length_cm width_cm ceiling_cm track_m spectator_seats "
        "changing_rooms floodlit scoreboard timing_system photo_finish "
        "safety_mats resurfacer skate_pairs helmet_sets glove_sets "
        "suit_sets neck_guard_sets timing_chips",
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
    format: str = "individual",
    purpose: str = "race",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    starter: str = "",
    timekeeper: str = "",
    youngest_age: int = 0,
    distance_m: int = 1000,
    heats: int = 1,
    ice_resurfaced: bool = False,
    wind_knots: int = 0,
    skates_used: int = 0,
    helmets_used: int = 0,
    gloves_used: int = 0,
    suits_used: int = 0,
    neck_guards_used: int = 0,
    chips_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_starter, clean_timekeeper = _VENUE.optional_names_from(
        locals(), "coach referee starter timekeeper"
    )
    if clean_format == "technique-practice" and clean_purpose in COMPETITIVE:
        raise ValidationError(
            "short_track_technique_not_competitive",
            f"technique practice is not a {clean_purpose}; declare individual, "
            "relay or mixed-relay",
        )
    _VENUE.require_coach(clean_purpose, clean_level, clean_coach)
    _VENUE.require_officials(
        clean_purpose,
        referee=(clean_referee, COMPETITIVE),
        starter=(clean_starter, COMPETITIVE),
        timekeeper=(clean_timekeeper, ("championship",)),
    )
    if clean_purpose == "championship" and clean_level == "beginner":
        raise ValidationError(
            "short_track_beginner_championship",
            "a short track championship is not beginner skating",
        )
    _VENUE.require_players(skaters, clean_format, minimum=MINIMUM_SKATERS[clean_format])
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, JUNIOR_AGE, MASTERS_AGE)
    _VENUE.require_range(distance_m, 500, 5000, "distance_m")
    if distance_m not in DISTANCES_M[clean_format]:
        allowed = ", ".join(str(distance) for distance in DISTANCES_M[clean_format])
        raise ValidationError(
            "invalid_short_track_distance_m",
            f"short track {clean_format} is raced over {allowed} metres, not {distance_m}",
        )
    # The relay distances belong to their divisions: the
    # women's relay is 3000 metres, the men's 5000, and the
    # mixed relay is skated by a mixed field. Juniors and the
    # youngest skate shorter still.
    if clean_format == "relay" and clean_division == "women" and distance_m != 3000:
        raise ValidationError(
            "invalid_short_track_distance_m",
            f"a women's short track relay is 3000 metres, not {distance_m}",
        )
    if clean_format == "relay" and clean_division == "men" and distance_m != 5000:
        raise ValidationError(
            "invalid_short_track_distance_m",
            f"a men's short track relay is 5000 metres, not {distance_m}",
        )
    if clean_format == "mixed-relay" and clean_division != "mixed":
        raise ValidationError(
            "short_track_mixed_relay_needs_mixed",
            f"a mixed relay is skated by a mixed field, not {clean_division}",
        )
    if clean_division == "junior" and distance_m > 1500:
        raise ValidationError(
            "invalid_short_track_distance_m",
            f"a junior short track race is at most 1500 metres, not {distance_m}",
        )
    if 0 < youngest_age < 12 and distance_m > 500:
        raise ValidationError(
            "invalid_short_track_distance_m",
            f"under-12 short track skaters race at most 500 metres, not {distance_m}",
        )
    if 0 < youngest_age < JUNIOR_AGE and distance_m > 1000:
        raise ValidationError(
            "invalid_short_track_distance_m",
            f"under-{JUNIOR_AGE} short track skaters race at most 1000 metres, "
            f"not {distance_m}",
        )
    _VENUE.require_range(heats, 1, MAX_HEATS, "heats")
    # The heats must field the skaters the format puts on the
    # ice at once: packs of six, two relay teams of four.
    per_heat = SKATERS_PER_HEAT[clean_format]
    if clean_purpose in COMPETITIVE and heats * per_heat < skaters:
        raise ValidationError(
            "invalid_short_track_heats",
            f"{heats} {clean_format} heat(s) field {heats * per_heat} skaters, "
            f"not {skaters}; declare more heats",
        )
    _VENUE.require_flags_from(locals(), "ice_resurfaced")
    if clean_purpose in COMPETITIVE and not ice_resurfaced:
        raise ValidationError(
            "short_track_race_needs_resurfaced_ice",
            f"a short track {clean_purpose} is skated on resurfaced ice",
        )
    _VENUE.require_ranges_from(locals(), wind_knots=(0, 60))
    _VENUE.require_used_from(
        skaters, "skaters", locals(), "skates helmets gloves suits neck_guards chips"
    )
    # Every competitive skater wears skates, a helmet, gloves
    # and a neck guard and carries a timing chip; a
    # championship field races in suits.
    if clean_purpose in COMPETITIVE:
        for item, phrase, used in (
            ("skates", "wears skates", skates_used),
            ("helmets", "wears a helmet", helmets_used),
            ("gloves", "wears gloves", gloves_used),
            ("neck_guards", "wears a neck guard", neck_guards_used),
            ("chips", "carries a timing chip", chips_used),
        ):
            if used < skaters:
                raise ValidationError(
                    f"short_track_race_needs_{item}",
                    f"every skater in a short track {clean_purpose} {phrase}: "
                    f"{used} for {skaters} skaters",
                )
    if clean_purpose == "championship" and suits_used < skaters:
        raise ValidationError(
            "short_track_championship_needs_suits",
            f"every skater in a short track championship races in a suit: "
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
                "short_track_window_too_short",
                f"a {heats}-heat {distance_m}-metre {clean_format} short track "
                f"{clean_purpose} needs at least "
                f"{int(needed.total_seconds() // 60)} minutes on rink",
            )
    with _VENUE.bookable(conn, rink_id, customer_id, skaters, "skaters") as rink:
        size = str(rink["rink_size"])
        if clean_format in {"relay", "mixed-relay"} and size == "training":
            raise ValidationError(
                "short_track_relay_needs_full_rink",
                f"rink {rink['code']} is a training rink; {clean_format} needs a "
                "championship or standard rink",
            )
        if clean_purpose == "championship" and size != "championship":
            raise ValidationError(
                "short_track_championship_needs_championship_rink",
                f"rink {rink['code']} is a {size} rink; a championship is skated "
                "on a championship rink",
            )
        for column in ("safety_mats", "resurfacer"):
            _VENUE.require_declared_fitting(
                rink,
                clean_purpose in COMPETITIVE,
                column,
                f"race_needs_{column}",
                f"{column.replace('_', ' ')} for a {clean_purpose}",
            )
        for column in ("scoreboard", "timing_system", "photo_finish"):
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
            "skates:skate_pairs helmets:helmet_sets gloves:glove_sets "
            "suits:suit_sets neck_guards:neck_guard_sets chips:timing_chips",
        )
        return _VENUE.book_from(
            locals(),
            rink,
            skaters,
            "format:clean_format purpose:clean_purpose "
            "division:clean_division level:clean_level coach:clean_coach "
            "referee:clean_referee starter:clean_starter "
            "timekeeper:clean_timekeeper youngest_age distance_m heats "
            "ice_resurfaced wind_knots skates_used helmets_used gloves_used "
            "suits_used neck_guards_used chips_used",
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def short_track_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind rink_size surface",
        flagged="floodlit scoreboard timing_system photo_finish safety_mats resurfacer",
        venue_sums="track_m spectator_seats changing_rooms skate_pairs "
        "helmet_sets glove_sets suit_sets neck_guard_sets timing_chips",
        booking_sums="skaters:guests heats skates_used helmets_used "
        "gloves_used suits_used neck_guards_used chips_used",
        booking_by="format purpose division level",
    )
