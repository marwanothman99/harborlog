"""Marina fencing hall bookings.

A hall is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most four hours, so one session
ending at 18:00 and another starting at 18:00 do not clash. A
hall is built for foil, epee or sabre, or mixed for all three,
and a booking fences only the weapon the hall carries. A booking
declares its weapon, format and level, the pistes and scoring
boxes it will use, and the masks, jackets and weapons it hires:
two fencers share a piste, so a party needs at least one piste
per pair, and a scoring box serves one piste. A bout is exactly
two fencers, both masked and jacketed, on an electric piste;
a lesson names its coach, a tournament names its coach, fields
at least four fencers and takes at least two pistes, and nobody
under seven fences at all, nobody under ten with a sabre.
Equipment beyond the fencers, or beyond the hall's inventory,
is refused whole rather than trimmed.

The hourly rate, deposit and per-mask, per-jacket and per-weapon
hire prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
fencing names, codes, the hall-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

HALL_KINDS = ("foil", "epee", "sabre", "mixed")
WEAPONS = ("foil", "epee", "sabre")
FLOORS = ("sprung", "metal", "vinyl")
FORMATS = ("bout", "lesson", "training", "tournament")
LEVELS = venue_common.LEVELS
HALL_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=4)
MAX_PISTES = 12
# Nobody under seven fences; sabre, the fastest weapon, waits
# until ten.
MINIMUM_AGE = 7
SABRE_MINIMUM_AGE = 10
# A tournament is a field, not a pair: at least four fencers,
# which the pairing rule already spreads over two pistes.
TOURNAMENT_MINIMUM_FENCERS = 4

_SPEC = venue_bookings.venue_spec("fencing", "hall", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Mask hire", "masks_used", "mask_cents"),
        ("Jacket hire", "jackets_used", "jacket_cents"),
        ("Weapon hire", "weapons_used", "weapon_cents"),
    ),
    venue_filters=(("kind", HALL_KINDS),),
)


def create_hall(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    pistes: int,
    floor: str = "sprung",
    electric: bool = False,
    scoring_boxes: int = 0,
    mask_sets: int = 0,
    jacket_sets: int = 0,
    weapon_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    mask_cents: int = 0,
    jacket_cents: int = 0,
    weapon_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", HALL_KINDS)
    clean_floor = validate.require_choice(floor, "floor", FLOORS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        pistes,
        1,
        MAX_PISTES,
        "invalid_fencing_pistes",
        "pistes must be a whole number",
        f"a fencing hall carries 1..{MAX_PISTES} pistes, not {pistes}",
    )
    # Two fencers share a piste, so a hall cannot take more
    # fencers than its pistes pair up.
    if capacity > 2 * pistes:
        raise ValidationError(
            "fencing_capacity_exceeds_pistes",
            f"{pistes} pistes pair up {2 * pistes} fencers, not a capacity of {capacity}",
        )
    if not isinstance(electric, bool):
        raise ValidationError("invalid_fencing_electric", "electric must be true or false")
    venue_common.require_inventory(_SPEC, scoring_boxes, pistes, "scoring_boxes")
    # A scoring box reads the electric piste; one in a hall with
    # no electric piste has nothing to read.
    if scoring_boxes and not electric:
        raise ValidationError(
            "fencing_scoring_boxes_need_electric",
            "scoring boxes belong on electric pistes",
        )
    venue_common.require_inventory(_SPEC, mask_sets, capacity, "mask_sets")
    venue_common.require_inventory(_SPEC, jacket_sets, capacity, "jacket_sets")
    venue_common.require_inventory(_SPEC, weapon_sets, capacity, "weapon_sets")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("pistes", pistes, "checked"),
            ("floor", clean_floor, "checked"),
            ("electric", 1 if electric else 0, "checked"),
            ("scoring_boxes", scoring_boxes, "checked"),
            ("mask_sets", mask_sets, "checked"),
            ("jacket_sets", jacket_sets, "checked"),
            ("weapon_sets", weapon_sets, "checked"),
            ("mask_cents", mask_cents, "non_negative"),
            ("jacket_cents", jacket_cents, "non_negative"),
            ("weapon_cents", weapon_cents, "non_negative"),
        ),
    )


get_hall, list_halls, set_hall_status = _VENUE.venue_methods()


def book_hall(
    conn: sqlite3.Connection,
    actor: str,
    *,
    hall_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    fencers: int,
    weapon: str = "foil",
    format: str = "training",
    level: str = "all-levels",
    coach: str = "",
    youngest_age: int = 0,
    pistes_used: int = 1,
    scoring_boxes_used: int = 0,
    masks_used: int = 0,
    jackets_used: int = 0,
    weapons_used: int = 0,
) -> dict[str, object]:
    clean_weapon = validate.require_choice(weapon, "weapon", WEAPONS)
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_coach = validate.require_optional_name(coach, "invalid_fencing_coach", "coach")
    if clean_format in ("lesson", "tournament") and not clean_coach:
        raise ValidationError(
            "fencing_format_needs_coach",
            f"a fencing {clean_format} must name its coach",
        )
    venue_common.require_advanced_instructor(
        _SPEC, "fencing", clean_coach, needed=clean_level == "advanced"
    )
    validate.require_positive(fencers, "fencers")
    if clean_format == "bout" and fencers != 2:
        raise ValidationError(
            "fencing_bout_needs_two_fencers",
            f"a fencing bout is two fencers, not {fencers}",
        )
    if clean_format == "tournament" and fencers < TOURNAMENT_MINIMUM_FENCERS:
        raise ValidationError(
            "fencing_tournament_needs_field",
            f"a fencing tournament fields at least "
            f"{TOURNAMENT_MINIMUM_FENCERS} fencers, not {fencers}",
        )
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_fencing_youngest_age",
        "youngest_age must be a whole number",
        f"youngest_age is 0..120, not {youngest_age}",
    )
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "fencing_youngest_too_young",
            f"the youngest fencer is {youngest_age}; nobody under {MINIMUM_AGE} fences",
        )
    if clean_weapon == "sabre" and youngest_age and youngest_age < SABRE_MINIMUM_AGE:
        raise ValidationError(
            "fencing_sabre_youngest_too_young",
            f"the youngest fencer is {youngest_age}; "
            f"nobody under {SABRE_MINIMUM_AGE} fences sabre",
        )
    validate.require_int_range(
        pistes_used,
        1,
        MAX_PISTES,
        "invalid_fencing_pistes_used",
        "pistes_used must be a whole number",
        f"a fencing booking uses 1..{MAX_PISTES} pistes, not {pistes_used}",
    )
    # Two fencers share a piste; a party squeezed onto fewer
    # pistes than its pairs is refused, not queued.
    if 2 * pistes_used < fencers:
        raise ValidationError(
            "fencing_not_enough_pistes",
            f"{fencers} fencers pair up on at least {(fencers + 1) // 2} pistes, "
            f"not {pistes_used}",
        )
    validate.require_int_range(
        scoring_boxes_used,
        0,
        pistes_used,
        "invalid_fencing_scoring_boxes_used",
        "scoring_boxes_used must be a whole number",
        f"{pistes_used} pistes take at most {pistes_used} scoring boxes, "
        f"not {scoring_boxes_used}",
    )
    venue_common.require_used("fencing", "fencers", masks_used, fencers, "masks")
    venue_common.require_used("fencing", "fencers", jackets_used, fencers, "jackets")
    venue_common.require_used("fencing", "fencers", weapons_used, fencers, "weapons")
    if clean_format == "bout" and (masks_used != fencers or jackets_used != fencers):
        raise ValidationError(
            "fencing_bout_needs_masks_and_jackets",
            f"a fencing bout puts each of its {fencers} fencers in a mask and jacket",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        hall = _VENUE.fetch_bookable(conn, hall_id, customer_id, fencers, "fencers")
        if hall["kind"] not in (clean_weapon, "mixed"):
            raise ValidationError(
                "fencing_weapon_not_in_hall",
                f"hall {hall['code']} is a {hall['kind']} hall; it does not fence {clean_weapon}",
            )
        if clean_format == "bout" and not hall["electric"]:
            raise ValidationError(
                "fencing_bout_needs_electric",
                f"hall {hall['code']} has no electric piste; a bout is fenced electric",
            )
        venue_common.require_held(
            _SPEC,
            hall,
            ("pistes", "pistes", pistes_used, "pistes"),
            ("scoring_boxes", "scoring boxes", scoring_boxes_used, "scoring_boxes"),
            ("masks", "masks", masks_used, "mask_sets"),
            ("jackets", "jackets", jackets_used, "jacket_sets"),
            ("weapons", "weapons", weapons_used, "weapon_sets"),
        )
        return _VENUE.insert_booking(
            conn,
            actor,
            hall,
            venue_common.BookingShell(hall_id, customer_id, starts_at, ends_at, fencers),
            extra=(
                ("weapon", clean_weapon),
                ("format", clean_format),
                ("level", clean_level),
                ("coach", clean_coach),
                ("youngest_age", youngest_age),
                ("pistes_used", pistes_used),
                ("scoring_boxes_used", scoring_boxes_used),
                ("masks_used", masks_used),
                ("jackets_used", jackets_used),
                ("weapons_used", weapons_used),
                ("mask_cents", store.as_int(hall["mask_cents"])),
                ("jacket_cents", store.as_int(hall["jacket_cents"])),
                ("weapon_cents", store.as_int(hall["weapon_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def fencing_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "halls": _VENUE.venue_count(conn),
            "halls_by_kind": _VENUE.venues_by(conn, "kind", HALL_KINDS),
            "halls_by_floor": _VENUE.venues_by(conn, "floor", FLOORS),
            "electric_halls": _VENUE.venues_flagged(conn, "electric"),
            **_VENUE.venue_sums(
                conn,
                ("pistes", "pistes"),
                ("scoring_boxes", "scoring_boxes"),
                ("mask_sets", "mask_sets"),
                ("jacket_sets", "jacket_sets"),
                ("weapon_sets", "weapon_sets"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("fencers", "guests"),
                ("pistes_used", "pistes_used"),
                ("scoring_boxes_used", "scoring_boxes_used"),
                ("masks_used", "masks_used"),
                ("jackets_used", "jackets_used"),
                ("weapons_used", "weapons_used"),
            ),
            "bookings_by_weapon": _VENUE.bookings_by(conn, "weapon", WEAPONS),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
