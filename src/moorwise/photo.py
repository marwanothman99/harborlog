"""Marina photo studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most ten hours, so one shoot ending
at 18:00 and another starting at 18:00 do not clash. Studios are
daylight, studio, darkroom or product rooms with a stated count of
backdrops, strobes and changing rooms; a booking declares its
subjects, purpose, the backdrops, strobes and changing rooms it
will use, whether a house photographer is booked and how many
retouched images it will take away, and a shoot asking for more of
anything than the studio holds is refused whole rather than
trimmed.

A product shoot runs only in a product studio (which always
carries at least one backdrop), a fashion shoot must reserve a
changing room, and retouched images are sold only with the house
photographer booked. A darkroom carries no strobes. The hourly
rate, deposit, photographer rate and per-image retouch price are
snapshotted at booking time; the photographer bills per started
hour alongside the studio hire and each retouched image bills
once. The deposit is held outside the invoice and settled
explicitly, returned or forfeited, never netted against the bill.
The shared venue mechanics live in ``venue_common``; this module
carries the photo names, codes, the backdrop/strobe/changing-room
and purpose gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

STUDIO_KINDS = ("daylight", "studio", "darkroom", "product")
PURPOSES = ("portrait", "product", "fashion", "family", "headshot")
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=10)
MAX_BACKDROPS = 12
MAX_STROBES = 20
MAX_CHANGING_ROOMS = 6
MAX_RETOUCHES = 100

_SPEC = venue_bookings.venue_spec("photo", "studio", MAX_BOOKING)


def _shoot_lines(
    conn: sqlite3.Connection, booking: dict[str, object]
) -> list[tuple[str, int, int]]:
    """Photographer line per started hour, plus retouched images."""
    del conn  # the snapshotted booking row carries everything needed
    lines: list[tuple[str, int, int]] = []
    if store.as_int(booking["photographer"]):
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        lines.append(
            (
                f"House photographer {booking['studio_code']} "
                f"{booking['starts_at']}..{booking['ends_at']}",
                booking_common.billable_hours(start, end),
                store.as_int(booking["photographer_hourly_cents"]),
            )
        )
    if store.as_int(booking["retouches"]):
        lines.append(
            (
                "Retouched images",
                store.as_int(booking["retouches"]),
                store.as_int(booking["retouch_cents"]),
            )
        )
    return lines


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=_shoot_lines,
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
    backdrops: int = 0,
    strobes: int = 0,
    changing_rooms: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    photographer_hourly_cents: int = 0,
    retouch_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        backdrops,
        0,
        MAX_BACKDROPS,
        "invalid_photo_backdrops",
        "backdrops must be a whole number",
        f"a photo studio has 0..{MAX_BACKDROPS} backdrops, not {backdrops}",
    )
    validate.require_int_range(
        strobes,
        0,
        MAX_STROBES,
        "invalid_photo_strobes",
        "strobes must be a whole number",
        f"a photo studio has 0..{MAX_STROBES} strobes, not {strobes}",
    )
    validate.require_int_range(
        changing_rooms,
        0,
        MAX_CHANGING_ROOMS,
        "invalid_photo_changing_rooms",
        "changing_rooms must be a whole number",
        f"a photo studio has 0..{MAX_CHANGING_ROOMS} changing rooms, not {changing_rooms}",
    )
    if changing_rooms > capacity:
        raise ValidationError(
            "photo_changing_rooms_exceed_capacity",
            f"{changing_rooms} changing rooms for a studio holding {capacity}",
        )
    if clean_kind == "product" and not backdrops:
        raise ValidationError(
            "photo_product_studio_needs_backdrop",
            "a product studio carries at least one backdrop",
        )
    if clean_kind == "darkroom" and strobes:
        raise ValidationError(
            "photo_darkroom_has_strobes",
            f"a darkroom carries no strobes, not {strobes}",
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
            ("backdrops", backdrops, "checked"),
            ("strobes", strobes, "checked"),
            ("changing_rooms", changing_rooms, "checked"),
            ("photographer_hourly_cents", photographer_hourly_cents, "non_negative"),
            ("retouch_cents", retouch_cents, "non_negative"),
        ),
    )


get_studio, list_studios, set_studio_status = _VENUE.venue_methods()


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    subjects: int,
    purpose: str = "portrait",
    backdrops_used: int = 0,
    strobes_used: int = 0,
    changing_rooms_used: int = 0,
    photographer: bool = False,
    retouches: int = 0,
) -> dict[str, object]:
    clean_purpose = validate.require_choice(purpose, "purpose", PURPOSES)
    validate.require_positive(subjects, "subjects")
    validate.require_non_negative(backdrops_used, "backdrops_used")
    validate.require_non_negative(strobes_used, "strobes_used")
    validate.require_non_negative(changing_rooms_used, "changing_rooms_used")
    validate.require_int_range(
        retouches,
        0,
        MAX_RETOUCHES,
        "invalid_photo_retouches",
        "retouches must be a whole number",
        f"a shoot retouches 0..{MAX_RETOUCHES} images, not {retouches}",
    )
    if not isinstance(photographer, bool):
        raise ValidationError("invalid_photo_photographer", "photographer must be true or false")
    if changing_rooms_used > subjects:
        raise ValidationError(
            "photo_changing_rooms_exceed_subjects",
            f"{changing_rooms_used} changing rooms for {subjects} subjects",
        )
    if clean_purpose == "fashion" and not changing_rooms_used:
        raise ValidationError(
            "photo_fashion_needs_changing_room",
            "a fashion shoot must reserve a changing room",
        )
    if retouches and not photographer:
        raise ValidationError(
            "photo_retouch_needs_photographer",
            "retouched images are sold with the house photographer only",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = venue_common.fetch_bookable(conn, _SPEC, studio_id, customer_id)
        if subjects > store.as_int(studio["capacity"]):
            raise ValidationError(
                "photo_studio_too_small",
                f"{subjects} subjects for photo studio {studio['code']} "
                f"holding {studio['capacity']}",
            )
        if backdrops_used > store.as_int(studio["backdrops"]):
            raise ValidationError(
                "photo_not_enough_backdrops",
                f"{backdrops_used} backdrops asked of photo studio "
                f"{studio['code']} holding {studio['backdrops']}",
            )
        if strobes_used > store.as_int(studio["strobes"]):
            raise ValidationError(
                "photo_not_enough_strobes",
                f"{strobes_used} strobes asked of photo studio "
                f"{studio['code']} holding {studio['strobes']}",
            )
        if changing_rooms_used > store.as_int(studio["changing_rooms"]):
            raise ValidationError(
                "photo_not_enough_changing_rooms",
                f"{changing_rooms_used} changing rooms asked of photo studio "
                f"{studio['code']} holding {studio['changing_rooms']}",
            )
        if clean_purpose == "product" and studio["kind"] != "product":
            raise ValidationError(
                "photo_product_needs_product_studio",
                f"a product shoot runs in a product studio, not {studio['code']} "
                f"({studio['kind']})",
            )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_id=studio_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=subjects,
            extra=(
                ("purpose", clean_purpose),
                ("backdrops_used", backdrops_used),
                ("strobes_used", strobes_used),
                ("changing_rooms_used", changing_rooms_used),
                ("photographer", 1 if photographer else 0),
                ("retouches", retouches),
                (
                    "photographer_hourly_cents",
                    store.as_int(studio["photographer_hourly_cents"]),
                ),
                ("retouch_cents", store.as_int(studio["retouch_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def photo_report(conn: sqlite3.Connection) -> dict[str, object]:
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS subjects, "
        "COALESCE(SUM(backdrops_used), 0) AS backdrops_used, "
        "COALESCE(SUM(strobes_used), 0) AS strobes_used, "
        "COALESCE(SUM(retouches), 0) AS retouches, "
        "COALESCE(SUM(photographer), 0) AS photographer_sessions "
        "FROM photo_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "studios": store.fetch_count(conn, "SELECT COUNT(*) FROM photo_studios"),
            "studios_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM photo_studios GROUP BY kind", STUDIO_KINDS
            ),
            "backdrops": store.fetch_count(
                conn, "SELECT COALESCE(SUM(backdrops), 0) FROM photo_studios"
            ),
            "strobes": store.fetch_count(
                conn, "SELECT COALESCE(SUM(strobes), 0) FROM photo_studios"
            ),
            "subjects": store.as_int(totals["subjects"]),
            "backdrops_used": store.as_int(totals["backdrops_used"]),
            "strobes_used": store.as_int(totals["strobes_used"]),
            "retouched_images": store.as_int(totals["retouches"]),
            "photographer_sessions": store.as_int(totals["photographer_sessions"]),
            "bookings_by_purpose": store.grouped_counts(
                conn,
                "SELECT purpose, COUNT(*) FROM photo_bookings "
                "WHERE status != 'cancelled' GROUP BY purpose",
                PURPOSES,
            ),
        },
    )


# The CLI command is ``photo-studio``, so the venue route table
# derives its report handler name from that.
photo_studio_report = photo_report
