"""Marina ski jumping hill bookings.

Exclusive half-open hill hire with landing surface, hill size,
K-point, inrun and outrun, format, round, start-gate, wind,
official, equipment, deposit and invoice gates. Shared venue
mechanics live in ``venue_bookings``; this module carries the
ski jumping names, codes, hill-shape and booking gates and the
report.

A flying or large hill is judged from a tower, reached by
chairlift and measured for wind, and a championship is landed
on snow; matting hills carry the normal and training sizes
through the summer. Jumpers start from a numbered gate on
the inrun, fly past the K-point toward the hill size and land
on the outrun, over two rounds in a competition or
championship, scored with wind compensation from a prepared
inrun. Team formats field whole teams of four, juniors and
beginners start from lower gates, and nobody junior or
beginner jumps a flying hill.
"""

from __future__ import annotations

import sqlite3

from moorwise import venue_bookings
from moorwise.errors import ValidationError
from moorwise.venue_constants import COMPETITION_COMPETITIVE as COMPETITIVE
from moorwise.venue_constants import COMPETITION_PURPOSES as PURPOSES
from moorwise.venue_constants import DIVISIONS, MASTERS_AGE

# Taxonomies re-exported for the CLI leaves.
__all__ = ["DIVISIONS", "PURPOSES"]

HILL_KINDS = ("snow", "matting")
HILL_SIZES = ("flying", "large", "normal", "training")
FORMATS = ("individual", "team", "mixed-team", "technique-practice")
MAX_SPECTATOR_SEATS = 30000
MAX_CHANGING_ROOMS = 12
MAX_ROUNDS = 4
MAX_GATE_NUMBER = 40
MINIMUM_AGE = 10
SUPERVISED_AGE = 16
HELMET_AGE = 16
MINIMUM_JUMPERS = {"individual": 2, "team": 4, "mixed-team": 4, "technique-practice": 1}
MAXIMUM_JUMPERS = {"individual": 60, "team": 40, "mixed-team": 40, "technique-practice": 32}
WIND_LIMITS = {"flying": 12, "large": 15, "normal": 20, "training": 20}
CAPACITY = {"flying": (40, 80), "large": (32, 64), "normal": (20, 48), "training": (8, 24)}
HILL_SIZE_M = {"flying": (185, 240), "large": (110, 184), "normal": (85, 109), "training": (20, 84)}
K_POINT_M = {"flying": (165, 200), "large": (100, 130), "normal": (75, 100), "training": (15, 75)}
INRUN_LENGTH_M = {
    "flying": (110, 140),
    "large": (90, 115),
    "normal": (70, 95),
    "training": (30, 75),
}
OUTRUN_LENGTH_M = {
    "flying": (90, 130),
    "large": (70, 105),
    "normal": (55, 85),
    "training": (30, 70),
}

_VENUE = venue_bookings.bind_venue(
    "ski_jumping",
    "hill",
    6,
    hire="ski helmet suit glove boot",
    kinds=HILL_KINDS,
    choices={"hill_size": HILL_SIZES},
    sport_choices=((), FORMATS, PURPOSES, DIVISIONS),
)


def create_hill(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "snow",
    hill_size: str = "large",
    capacity: int,
    hill_size_m: int,
    k_point_m: int,
    inrun_length_m: int,
    outrun_length_m: int,
    spectator_seats: int = 0,
    changing_rooms: int = 0,
    floodlit: bool = False,
    judge_tower: bool = False,
    wind_measurement: bool = False,
    scoreboard: bool = False,
    chairlift: bool = False,
    snowmaking: bool = False,
    inrun_refrigeration: bool = False,
    ski_pairs: int = 0,
    helmet_sets: int = 0,
    suit_sets: int = 0,
    glove_sets: int = 0,
    boot_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    ski_cents: int = 0,
    helmet_cents: int = 0,
    suit_cents: int = 0,
    glove_cents: int = 0,
    boot_cents: int = 0,
) -> dict[str, object]:
    clean_kind, clean_hill_size = _VENUE.clean_choices(locals(), "kind hill_size")
    _VENUE.require_kind_ranges(
        clean_hill_size,
        locals(),
        capacity=CAPACITY,
        hill_size_m=HILL_SIZE_M,
        k_point_m=K_POINT_M,
        inrun_length_m=INRUN_LENGTH_M,
        outrun_length_m=OUTRUN_LENGTH_M,
    )
    if k_point_m >= hill_size_m:
        raise ValidationError(
            "invalid_ski_jumping_k_point_m",
            f"the K-point at {k_point_m} metres sits before the hill size "
            f"at {hill_size_m} metres",
        )
    _VENUE.require_capped(
        locals(), spectator_seats=MAX_SPECTATOR_SEATS, changing_rooms=MAX_CHANGING_ROOMS
    )
    _VENUE.require_flags_from(
        locals(),
        "floodlit judge_tower wind_measurement scoreboard chairlift "
        "snowmaking inrun_refrigeration",
    )
    if clean_kind == "matting" and clean_hill_size == "flying":
        raise ValidationError(
            "ski_jumping_matting_not_flying",
            "a matting ski jumping hill is a large, normal or training hill; "
            "a flying hill is landed on snow",
        )
    if snowmaking and clean_kind == "matting":
        raise ValidationError(
            "ski_jumping_snowmaking_needs_snow",
            "snowmaking lays snow on a snow hill, not on matting",
        )
    if clean_hill_size in {"flying", "large"} and not judge_tower:
        raise ValidationError(
            "ski_jumping_hill_needs_judge_tower",
            f"a {clean_hill_size} ski jumping hill is judged from a judge tower",
        )
    if clean_hill_size in {"flying", "large"} and not chairlift:
        raise ValidationError(
            "ski_jumping_hill_needs_chairlift",
            f"jumpers ride a chairlift to the top of a {clean_hill_size} hill",
        )
    if clean_hill_size != "training" and not wind_measurement:
        raise ValidationError(
            "ski_jumping_hill_needs_wind_measurement",
            f"a {clean_hill_size} ski jumping hill measures its wind",
        )
    if scoreboard and not wind_measurement:
        raise ValidationError(
            "ski_jumping_scoreboard_needs_wind_measurement",
            "a ski jumping scoreboard shows wind compensation read off " "the wind measurement",
        )
    _VENUE.require_inventories_from(
        capacity, locals(), "ski_pairs helmet_sets suit_sets glove_sets boot_sets"
    )
    return _VENUE.create_from(locals())


get_hill, list_hills, set_hill_status = _VENUE.venues()


def book_hill(
    conn: sqlite3.Connection,
    actor: str,
    *,
    hill_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    jumpers: int,
    format: str = "individual",
    purpose: str = "competition",
    division: str = "men",
    level: str = "all-levels",
    coach: str = "",
    referee: str = "",
    judge: str = "",
    technical_delegate: str = "",
    youngest_age: int = 0,
    rounds: int = 2,
    gate_number: int = 20,
    wind_compensation: bool = False,
    inrun_prepared: bool = False,
    wind_knots: int = 0,
    skis_used: int = 0,
    helmets_used: int = 0,
    suits_used: int = 0,
    gloves_used: int = 0,
    boots_used: int = 0,
) -> dict[str, object]:
    clean_format, clean_purpose, clean_division, clean_level = _VENUE.clean_choices(
        locals(), "format purpose division level"
    )
    clean_coach, clean_referee, clean_judge, clean_technical_delegate = _VENUE.optional_names_from(
        locals(), "coach referee judge technical_delegate"
    )
    _VENUE.require_flags_from(locals(), "wind_compensation inrun_prepared")
    _VENUE.require_practice_format(
        clean_format,
        "technique-practice",
        clean_purpose,
        COMPETITIVE,
        "ski_jumping_technique_not_competitive",
        "individual, team or mixed-team",
    )
    _VENUE.require_mixed_team(
        clean_format,
        clean_division,
        "ski_jumping_mixed_team_division",
        "fields two women and two men",
    )
    _VENUE.require_sport_opening(
        locals(),
        jumpers,
        MINIMUM_JUMPERS,
        MAXIMUM_JUMPERS,
        "referee judge technical_delegate:championship",
        COMPETITIVE,
        "jumping",
    )
    if clean_format in {"team", "mixed-team"} and jumpers % 4:
        raise ValidationError(
            "invalid_ski_jumping_jumpers",
            f"a ski jumping {clean_format} fields whole teams of four, " f"not {jumpers} jumpers",
        )
    _VENUE.require_age_divisions(locals(), MINIMUM_AGE, SUPERVISED_AGE, MASTERS_AGE)
    _VENUE.require_ranges_from(
        locals(), rounds=(1, MAX_ROUNDS), gate_number=(1, MAX_GATE_NUMBER), wind_knots=(0, 60)
    )
    if clean_purpose in COMPETITIVE and rounds != 2:
        raise ValidationError(
            "invalid_ski_jumping_rounds",
            f"a ski jumping {clean_purpose} is two rounds, not {rounds}",
        )
    if clean_format == "technique-practice" and rounds > 3:
        raise ValidationError(
            "invalid_ski_jumping_rounds",
            f"technique practice is at most three rounds, not {rounds}",
        )
    if clean_level == "beginner" and gate_number > 20:
        raise ValidationError(
            "invalid_ski_jumping_gate_number",
            f"beginner jumpers start from gate 20 or lower, not gate {gate_number}",
        )
    if clean_division == "junior" and gate_number > 25:
        raise ValidationError(
            "invalid_ski_jumping_gate_number",
            f"junior jumpers start from gate 25 or lower, not gate {gate_number}",
        )
    if clean_purpose == "championship" and gate_number < 10:
        raise ValidationError(
            "invalid_ski_jumping_gate_number",
            f"a ski jumping championship starts from gate 10 or higher, " f"not gate {gate_number}",
        )
    if clean_purpose in COMPETITIVE and not wind_compensation:
        raise ValidationError(
            "ski_jumping_competition_needs_wind_compensation",
            f"a ski jumping {clean_purpose} is scored with wind compensation",
        )
    if clean_purpose in COMPETITIVE and not inrun_prepared:
        raise ValidationError(
            "ski_jumping_competition_needs_prepared_inrun",
            f"a ski jumping {clean_purpose} is jumped from a prepared inrun",
        )
    _VENUE.require_used_from(jumpers, "jumpers", locals(), "skis helmets suits gloves boots")
    _VENUE.require_player_equipment(
        clean_purpose,
        jumpers,
        locals(),
        purposes=COMPETITIVE,
        noun="jumper",
        skis="jumps on jumping skis",
        helmets="wears a helmet",
        suits="wears a jumping suit",
        gloves="wears gloves",
        boots="wears jumping boots",
    )
    _VENUE.require_junior_helmets(youngest_age, HELMET_AGE, helmets_used, jumpers)
    _VENUE.require_window(
        locals(), rounds * jumpers * 2, f"{rounds}-round {clean_format} ski jumping", COMPETITIVE
    )
    with _VENUE.bookable(conn, hill_id, customer_id) as hill:
        size = str(hill["hill_size"])
        _VENUE.require_format_size(
            hill,
            locals(),
            "team mixed-team:training:team_needs_full_hill:"
            "a ski jumping {format} needs a flying, large or normal hill",
            "technique-practice:flying large:technique_needs_small_hill:"
            "technique practice is jumped on a normal or training hill",
        )
        if clean_purpose == "championship" and size not in {"flying", "large"}:
            raise ValidationError(
                "ski_jumping_championship_needs_big_hill",
                f"hill {hill['code']} is a {size} hill; a championship is "
                "jumped on a flying or large hill",
            )
        if clean_purpose == "championship" and hill["kind"] != "snow":
            raise ValidationError(
                "ski_jumping_championship_needs_snow",
                f"hill {hill['code']} is landed on matting; a championship " "is landed on snow",
            )
        if size == "flying" and clean_division == "junior":
            raise ValidationError(
                "ski_jumping_junior_not_flying",
                "junior jumpers do not jump a flying hill",
            )
        if size == "flying" and clean_level == "beginner":
            raise ValidationError(
                "ski_jumping_beginner_not_flying",
                "beginner jumpers do not jump a flying hill",
            )
        _VENUE.require_room_for(hill, jumpers, "jumpers")
        _VENUE.require_fittings(
            hill,
            clean_purpose,
            "judge_tower wind_measurement scoreboard",
            tournament="chairlift",
            purposes=COMPETITIVE,
            top_purpose="championship",
        )
        _VENUE.require_outdoor(
            hill,
            locals(),
            WIND_LIMITS[size],
            "skis:ski_pairs helmets:helmet_sets suits:suit_sets gloves:glove_sets boots:boot_sets",
        )
        return _VENUE.book_from(locals(), hill, jumpers)


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = _VENUE.bookings()


def ski_jumping_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        venue_by="kind hill_size",
        flagged="floodlit judge_tower wind_measurement scoreboard chairlift "
        "snowmaking inrun_refrigeration",
        venue_sums="spectator_seats changing_rooms hill_size_m "
        "k_point_m inrun_length_m outrun_length_m ski_pairs "
        "helmet_sets suit_sets glove_sets boot_sets",
        booking_sums="jumpers:guests rounds gate_number wind_knots "
        "skis_used helmets_used suits_used gloves_used boots_used",
        booking_by="format purpose division level",
    )
