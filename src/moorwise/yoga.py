"""Marina yoga studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one class ending
at 09:00 and another starting at 09:00 do not clash. Studios are
indoor, outdoor or rooftop rooms with a stated mat and prop
inventory; a heated studio is held to a heated temperature range
and an unheated one to a cooler range, so a transposed flag is
refused rather than recorded. A booking declares its participants,
style and level, and the mats and prop sets it will use: hot yoga
belongs in a heated studio only, and mats or props beyond the
participants -- or beyond the studio's inventory -- are refused
whole rather than trimmed.

The hourly rate, deposit and per-mat hire price are snapshotted at
booking time; the deposit is held outside the invoice and settled
explicitly, returned or forfeited, never netted against the bill.
The shared venue mechanics live in ``venue_common``; this module
carries the yoga names, codes, the studio-shape and booking gates
and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

STUDIO_KINDS = ("indoor", "outdoor", "rooftop")
STYLES = ("hatha", "vinyasa", "yin", "restorative", "hot", "prenatal")
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MAX_MATS = 200
HEATED_TEMPERATURE_C = (30, 42)
UNHEATED_TEMPERATURE_C = (10, 29)

_SPEC = venue_bookings.venue_spec("yoga", "studio", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(("Mat hire", "mats_used", "mat_cents")),
)


def create_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    mats: int,
    props: int = 0,
    heated: bool = False,
    temperature_c: int = 21,
    hourly_cents: int,
    deposit_cents: int,
    mat_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        mats,
        0,
        MAX_MATS,
        "invalid_yoga_mats",
        "mats must be a whole number",
        f"a yoga studio holds 0..{MAX_MATS} mats, not {mats}",
    )
    validate.require_int_range(
        props,
        0,
        capacity,
        "invalid_yoga_props",
        "props must be a whole number",
        f"a yoga studio of capacity {capacity} takes 0..{capacity} prop sets, not {props}",
    )
    if not isinstance(heated, bool):
        raise ValidationError("invalid_yoga_heated", "heated must be true or false")
    low, high = HEATED_TEMPERATURE_C if heated else UNHEATED_TEMPERATURE_C
    label = "heated" if heated else "unheated"
    validate.require_int_range(
        temperature_c,
        low,
        high,
        "invalid_yoga_temperature_c",
        "temperature_c must be a whole number",
        f"a {label} yoga studio runs at {low}..{high} C, not {temperature_c}",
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
            ("mats", mats, "checked"),
            ("props", props, "checked"),
            ("heated", int(heated), "checked"),
            ("temperature_c", temperature_c, "checked"),
            ("mat_cents", mat_cents, "non_negative"),
        ),
    )


get_studio = _VENUE.get_venue


def list_studios(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    return _VENUE.list_venues(
        conn, status=status, limit=limit, filters=(("kind", kind, STUDIO_KINDS),)
    )


set_studio_status = _VENUE.set_venue_status


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    participants: int,
    style: str = "hatha",
    level: str = "all-levels",
    instructor: str = "",
    mats_used: int = 0,
    props_used: int = 0,
) -> dict[str, object]:
    clean_style = validate.require_choice(style, "style", STYLES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_instructor = instructor.strip() if isinstance(instructor, str) else instructor
    if not isinstance(clean_instructor, str) or len(clean_instructor) > 120:
        raise ValidationError(
            "invalid_yoga_instructor", "instructor must be a name of at most 120 characters"
        )
    validate.require_positive(participants, "participants")
    validate.require_int_range(
        mats_used,
        0,
        participants,
        "invalid_yoga_mats_used",
        "mats_used must be a whole number",
        f"{participants} participants use at most {participants} mats, not {mats_used}",
    )
    validate.require_int_range(
        props_used,
        0,
        participants,
        "invalid_yoga_props_used",
        "props_used must be a whole number",
        f"{participants} participants use at most {participants} prop sets, not {props_used}",
    )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = venue_common.fetch_bookable(conn, _SPEC, studio_id, customer_id)
        booking_common.require_guests_fit(
            participants,
            studio["capacity"],
            f"{participants} participants exceed yoga studio capacity {studio['capacity']}",
        )
        if clean_style == "hot" and not store.as_int(studio["heated"]):
            raise ValidationError(
                "yoga_hot_needs_heated_studio",
                f"yoga studio {studio['code']} is not heated, so it cannot host hot yoga",
            )
        if mats_used > store.as_int(studio["mats"]):
            raise ValidationError(
                "yoga_mats_exceed_studio",
                f"{mats_used} mats for yoga studio {studio['code']} " f"with {studio['mats']} mats",
            )
        if props_used > store.as_int(studio["props"]):
            raise ValidationError(
                "yoga_props_exceed_studio",
                f"{props_used} prop sets for yoga studio {studio['code']} "
                f"with {studio['props']} prop sets",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_id=studio_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=participants,
            extra=(
                ("style", clean_style),
                ("level", clean_level),
                ("instructor", clean_instructor),
                ("mats_used", mats_used),
                ("props_used", props_used),
                ("mat_cents", store.as_int(studio["mat_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def yoga_report(conn: sqlite3.Connection) -> dict[str, object]:
    studios = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(mats), 0) AS mats, "
        "COALESCE(SUM(props), 0) AS props, "
        "COALESCE(SUM(heated), 0) AS heated_studios FROM yoga_studios",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS participants, "
        "COALESCE(SUM(mats_used), 0) AS mats_used, "
        "COALESCE(SUM(props_used), 0) AS props_used "
        "FROM yoga_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "studios": store.fetch_count(conn, "SELECT COUNT(*) FROM yoga_studios"),
            "studios_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM yoga_studios GROUP BY kind", STUDIO_KINDS
            ),
            "heated_studios": store.as_int(studios["heated_studios"]),
            "mats": store.as_int(studios["mats"]),
            "props": store.as_int(studios["props"]),
            "participants": store.as_int(totals["participants"]),
            "mats_used": store.as_int(totals["mats_used"]),
            "props_used": store.as_int(totals["props_used"]),
            "bookings_by_style": store.grouped_counts(
                conn,
                "SELECT style, COUNT(*) FROM yoga_bookings "
                "WHERE status != 'cancelled' GROUP BY style",
                STYLES,
            ),
            "bookings_by_level": store.grouped_counts(
                conn,
                "SELECT level, COUNT(*) FROM yoga_bookings "
                "WHERE status != 'cancelled' GROUP BY level",
                LEVELS,
            ),
        },
    )
