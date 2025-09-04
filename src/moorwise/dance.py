"""Marina dance studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one class
ending at 10:00 and another starting at 10:00 do not clash. A
studio is built for one kind of dance and its floor is held to
that kind: a ballet studio has a barre and a sprung or marley
floor, a ballroom studio has parquet, and a street studio has
marley or sprung flooring, so a transposed kind or floor is
refused rather than recorded. A booking declares its dancers,
style and level, and the barre places and hired shoes it will
use: the style must match the studio kind, pointe work is
ballet-only, advanced-only and must name its instructor, and
barre places or shoes beyond the dancers -- or beyond the
studio -- are refused whole rather than trimmed.

The hourly rate, deposit and per-pair shoe hire price are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the dance names, codes,
the studio-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

STUDIO_KINDS = ("ballet", "ballroom", "contemporary", "street")
FLOORS = ("sprung", "marley", "parquet")
STYLES = ("ballet", "ballroom", "contemporary", "street", "pointe")
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)

_SPEC = venue_bookings.venue_spec("dance", "studio", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(("Shoe hire", "shoes_used", "shoe_cents")),
    venue_filters=(("kind", STUDIO_KINDS),),
)


def create_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    floor: str = "sprung",
    barre_places: int = 0,
    mirrors: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    shoe_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    clean_floor = validate.require_choice(floor, "floor", FLOORS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        barre_places,
        0,
        capacity,
        "invalid_dance_barre_places",
        "barre_places must be a whole number",
        f"a dance studio of capacity {capacity} takes 0..{capacity} barre places, "
        f"not {barre_places}",
    )
    validate.require_int_range(
        mirrors,
        0,
        40,
        "invalid_dance_mirrors",
        "mirrors must be a whole number",
        f"a dance studio takes 0..40 mirrors, not {mirrors}",
    )
    if clean_kind == "ballet" and not barre_places:
        raise ValidationError(
            "dance_ballet_studio_needs_barre",
            "a ballet dance studio carries at least one barre place",
        )
    if clean_kind == "ballet" and clean_floor == "parquet":
        raise ValidationError(
            "dance_ballet_needs_sprung_or_marley",
            "a ballet dance studio has a sprung or marley floor, not parquet",
        )
    if clean_kind == "ballroom" and clean_floor != "parquet":
        raise ValidationError(
            "dance_ballroom_needs_parquet",
            "a ballroom dance studio has a parquet floor",
        )
    if clean_kind == "street" and clean_floor == "parquet":
        raise ValidationError(
            "dance_street_needs_sprung_or_marley",
            "a street dance studio has a sprung or marley floor, not parquet",
        )
    return _VENUE.create(
        conn,
        actor,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        deposit_cents=deposit_cents,
        extra=(
            ("kind", clean_kind, "checked"),
            ("floor", clean_floor, "checked"),
            ("barre_places", barre_places, "checked"),
            ("mirrors", mirrors, "checked"),
            ("shoe_cents", shoe_cents, "non_negative"),
        ),
    )


get_studio, list_studios, set_studio_status = _VENUE.venue_methods()


def _require_used(value: int, dancers: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        dancers,
        f"invalid_dance_{field}_used",
        f"{field}_used must be a whole number",
        f"{dancers} dancers use at most {dancers} {field}, not {value}",
    )


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    dancers: int,
    style: str = "ballet",
    level: str = "all-levels",
    instructor: str = "",
    barre_used: int = 0,
    shoes_used: int = 0,
) -> dict[str, object]:
    clean_style = validate.require_choice(style, "style", STYLES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_instructor = instructor.strip() if isinstance(instructor, str) else instructor
    if not isinstance(clean_instructor, str) or len(clean_instructor) > 120:
        raise ValidationError(
            "invalid_dance_instructor", "instructor must be a name of at most 120 characters"
        )
    if clean_style == "pointe" and clean_level != "advanced":
        raise ValidationError(
            "dance_pointe_needs_advanced",
            "pointe work is for advanced dancers only",
        )
    if (clean_level == "advanced" or clean_style == "pointe") and not clean_instructor:
        raise ValidationError(
            "dance_advanced_needs_instructor",
            "an advanced dance class must name its instructor",
        )
    validate.require_positive(dancers, "dancers")
    _require_used(barre_used, dancers, "barre")
    _require_used(shoes_used, dancers, "shoes")
    if clean_style == "pointe" and barre_used != dancers:
        raise ValidationError(
            "dance_pointe_needs_each_dancer_at_barre",
            f"a pointe class puts each of its {dancers} dancers at the barre",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = venue_common.fetch_bookable(conn, _SPEC, studio_id, customer_id)
        booking_common.require_guests_fit(
            dancers,
            studio["capacity"],
            f"{dancers} dancers exceed dance studio capacity {studio['capacity']}",
        )
        studio_kind = str(studio["kind"])
        expected = "ballet" if clean_style == "pointe" else clean_style
        if expected != studio_kind:
            raise ValidationError(
                "dance_style_mismatch",
                f"a {clean_style} class needs a {expected} dance studio, "
                f"not {studio['code']} ({studio_kind})",
            )
        if barre_used > store.as_int(studio["barre_places"]):
            raise ValidationError(
                "dance_barre_exceeds_studio",
                f"{barre_used} barre places for dance studio {studio['code']} "
                f"with {studio['barre_places']} barre places",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_id=studio_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=dancers,
            extra=(
                ("style", clean_style),
                ("level", clean_level),
                ("instructor", clean_instructor),
                ("barre_used", barre_used),
                ("shoes_used", shoes_used),
                ("shoe_cents", store.as_int(studio["shoe_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def dance_report(conn: sqlite3.Connection) -> dict[str, object]:
    studios = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(barre_places), 0) AS barre_places, "
        "COALESCE(SUM(mirrors), 0) AS mirrors FROM dance_studios",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS dancers, "
        "COALESCE(SUM(barre_used), 0) AS barre_used, "
        "COALESCE(SUM(shoes_used), 0) AS shoes_used "
        "FROM dance_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "studios": store.fetch_count(conn, "SELECT COUNT(*) FROM dance_studios"),
            "studios_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM dance_studios GROUP BY kind", STUDIO_KINDS
            ),
            "studios_by_floor": store.grouped_counts(
                conn, "SELECT floor, COUNT(*) FROM dance_studios GROUP BY floor", FLOORS
            ),
            "barre_places": store.as_int(studios["barre_places"]),
            "mirrors": store.as_int(studios["mirrors"]),
            "dancers": store.as_int(totals["dancers"]),
            "barre_used": store.as_int(totals["barre_used"]),
            "shoes_used": store.as_int(totals["shoes_used"]),
            "bookings_by_style": store.grouped_counts(
                conn,
                "SELECT style, COUNT(*) FROM dance_bookings "
                "WHERE status != 'cancelled' GROUP BY style",
                STYLES,
            ),
            "bookings_by_level": store.grouped_counts(
                conn,
                "SELECT level, COUNT(*) FROM dance_bookings "
                "WHERE status != 'cancelled' GROUP BY level",
                LEVELS,
            ),
        },
    )
