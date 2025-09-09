"""Marina boxing ring bookings.

A ring is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one session
ending at 09:00 and another starting at 09:00 do not clash. Rings
are competition, training or fitness, and the kind is held to the
canvas actually built: a competition canvas is the full
500--610 cm square with four ropes, a training canvas is smaller,
a fitness canvas smaller still, so a transposed kind is refused
rather than recorded. A booking declares its boxers, format and
level, the rounds it will box and the gloves and headgear it will
use: contact formats (sparring and bouts) put every boxer in
gloves and headgear under a named coach, a bout is two boxers in
a competition ring, fitness work is non-contact and uses no
headgear, and equipment beyond the boxers -- or beyond the ring's
inventory -- is refused whole rather than trimmed. The rounds
must also fit the window: three minutes a round and a minute's
rest between them, so twelve rounds need forty-seven minutes,
not the half hour someone hoped for. Nobody under eight boxes,
and nobody under twelve spars.

The hourly rate, deposit and per-pair glove and per-set headgear
hire prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
boxing names, codes, the ring-shape and booking gates and the
report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

RING_KINDS = ("competition", "training", "fitness")
FORMATS = ("sparring", "bout", "technical", "fitness")
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
RING_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MAX_ROUNDS = 12
# Canvas side by kind. The ranges do not overlap, so a transposed
# kind cannot pass as a small competition ring or a large fitness
# ring; only a competition canvas takes a bout.
SIZE_CM = {
    "competition": (500, 610),
    "training": (400, 499),
    "fitness": (300, 399),
}
CONTACT_FORMATS = ("sparring", "bout")
MINIMUM_AGE = 8
CONTACT_MINIMUM_AGE = 12
ROUND_MINUTES = 3
REST_MINUTES = 1

_SPEC = venue_bookings.venue_spec("boxing", "ring", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Glove hire", "gloves_used", "glove_cents"),
        ("Headgear hire", "headgear_used", "headgear_cents"),
    ),
    venue_filters=(("kind", RING_KINDS),),
)


def _require_inventory(value: int, capacity: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        capacity,
        f"invalid_boxing_{field}",
        f"{field} must be a whole number",
        f"a boxing ring of capacity {capacity} takes 0..{capacity} {field}, not {value}",
    )


def create_ring(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    size_cm: int,
    ropes: int = 4,
    glove_pairs: int = 0,
    headgear_sets: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    glove_cents: int = 0,
    headgear_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", RING_KINDS)
    validate.require_positive(capacity, "capacity")
    low, high = SIZE_CM[clean_kind]
    validate.require_int_range(
        size_cm,
        low,
        high,
        "invalid_boxing_size_cm",
        "size_cm must be a whole number",
        f"a {clean_kind} boxing ring canvas is {low}..{high} cm a side, not {size_cm}",
    )
    validate.require_int_range(
        ropes,
        3,
        4,
        "invalid_boxing_ropes",
        "ropes must be a whole number",
        f"a boxing ring carries 3..4 ropes, not {ropes}",
    )
    if clean_kind == "competition" and ropes != 4:
        raise ValidationError(
            "boxing_competition_ring_needs_four_ropes",
            "a competition boxing ring carries four ropes",
        )
    _require_inventory(glove_pairs, capacity, "glove_pairs")
    _require_inventory(headgear_sets, capacity, "headgear_sets")
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("size_cm", size_cm, "checked"),
            ("ropes", ropes, "checked"),
            ("glove_pairs", glove_pairs, "checked"),
            ("headgear_sets", headgear_sets, "checked"),
            ("glove_cents", glove_cents, "non_negative"),
            ("headgear_cents", headgear_cents, "non_negative"),
        ),
    )


get_ring, list_rings, set_ring_status = _VENUE.venue_methods()


def book_ring(
    conn: sqlite3.Connection,
    actor: str,
    *,
    ring_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    boxers: int,
    format: str = "technical",
    level: str = "all-levels",
    coach: str = "",
    youngest_age: int = 0,
    rounds: int = 1,
    gloves_used: int = 0,
    headgear_used: int = 0,
) -> dict[str, object]:
    clean_format = validate.require_choice(format, "format", FORMATS)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_coach = validate.require_optional_name(coach, "invalid_boxing_coach", "coach")
    contact = clean_format in CONTACT_FORMATS
    if contact and not clean_coach:
        raise ValidationError(
            "boxing_contact_needs_coach",
            f"a {clean_format} boxing session must name its coach",
        )
    if clean_format == "bout" and clean_level == "beginner":
        raise ValidationError(
            "boxing_beginner_bout",
            "a beginner boxing session is not a bout",
        )
    validate.require_positive(boxers, "boxers")
    if clean_format == "bout" and boxers != 2:
        raise ValidationError(
            "boxing_bout_needs_two_boxers",
            f"a boxing bout is two boxers, not {boxers}",
        )
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_boxing_youngest_age",
        "youngest_age must be a whole number",
        f"youngest_age is 0..120, not {youngest_age}",
    )
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "boxing_youngest_too_young",
            f"the youngest boxer is {youngest_age}; nobody under {MINIMUM_AGE} boxes",
        )
    if contact and youngest_age and youngest_age < CONTACT_MINIMUM_AGE:
        raise ValidationError(
            "boxing_contact_youngest_too_young",
            f"the youngest boxer is {youngest_age}; "
            f"nobody under {CONTACT_MINIMUM_AGE} spars or bouts",
        )
    validate.require_int_range(
        rounds,
        1,
        MAX_ROUNDS,
        "invalid_boxing_rounds",
        "rounds must be a whole number",
        f"a boxing session boxes 1..{MAX_ROUNDS} rounds, not {rounds}",
    )
    venue_common.require_used("boxing", "boxers", gloves_used, boxers, "gloves")
    venue_common.require_used("boxing", "boxers", headgear_used, boxers, "headgear")
    if contact and (gloves_used != boxers or headgear_used != boxers):
        raise ValidationError(
            "boxing_contact_needs_gloves_and_headgear",
            f"a {clean_format} session puts each of its {boxers} boxers " "in gloves and headgear",
        )
    if clean_format == "fitness" and headgear_used:
        raise ValidationError(
            "boxing_fitness_uses_no_headgear",
            "a fitness boxing session is non-contact and uses no headgear",
        )
    start, end = booking_common.parse_window(
        starts_at,
        ends_at,
        maximum=MAX_BOOKING,
        interval_code=_SPEC.interval_code,
        interval_message="ends_at must be after starts_at",
        too_long_code=_SPEC.too_long_code,
        too_long_message="boxing bookings are at most 3 hours",
    )
    needed = rounds * ROUND_MINUTES + (rounds - 1) * REST_MINUTES
    window_minutes = int((end - start).total_seconds()) // 60
    if needed > window_minutes:
        raise ValidationError(
            "boxing_rounds_exceed_window",
            f"{rounds} rounds need {needed} minutes, " f"not the {window_minutes} minutes booked",
        )
    with store.write_transaction(conn):
        ring = venue_common.fetch_bookable(conn, _SPEC, ring_id, customer_id)
        booking_common.require_guests_fit(
            boxers,
            ring["capacity"],
            f"{boxers} boxers exceed boxing ring capacity {ring['capacity']}",
        )
        if clean_format == "bout" and ring["kind"] != "competition":
            raise ValidationError(
                "boxing_bout_needs_competition_ring",
                f"a {ring['kind']} boxing ring does not take bouts",
            )
        if clean_format == "sparring" and ring["kind"] == "fitness":
            raise ValidationError(
                "boxing_sparring_not_in_fitness_ring",
                "a fitness boxing ring does not take sparring",
            )
        for field, value, held in (
            ("gloves", gloves_used, "glove_pairs"),
            ("headgear", headgear_used, "headgear_sets"),
        ):
            if value > store.as_int(ring[held]):
                raise ValidationError(
                    f"boxing_{field}_exceed_ring",
                    f"{value} {field} for boxing ring {ring['code']} " f"with {ring[held]} {field}",
                )
        return _VENUE.insert_booking(
            conn,
            actor,
            ring,
            venue_common.BookingShell(ring_id, customer_id, starts_at, ends_at, boxers),
            extra=(
                ("format", clean_format),
                ("level", clean_level),
                ("coach", clean_coach),
                ("youngest_age", youngest_age),
                ("rounds", rounds),
                ("gloves_used", gloves_used),
                ("headgear_used", headgear_used),
                ("glove_cents", store.as_int(ring["glove_cents"])),
                ("headgear_cents", store.as_int(ring["headgear_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def boxing_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "rings": _VENUE.venue_count(conn),
            "rings_by_kind": _VENUE.venues_by(conn, "kind", RING_KINDS),
            **_VENUE.venue_sums(
                conn,
                ("glove_pairs", "glove_pairs"),
                ("headgear_sets", "headgear_sets"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("boxers", "guests"),
                ("rounds", "rounds"),
                ("gloves_used", "gloves_used"),
                ("headgear_used", "headgear_used"),
            ),
            "bookings_by_format": _VENUE.bookings_by(conn, "format", FORMATS),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
