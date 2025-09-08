"""Marina martial arts studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most three hours, so one class
ending at 18:00 and another starting at 18:00 do not clash.
Studios are tatami, ring, cage or mixed, and the kind is held to
the room actually built: a tatami or mixed studio carries a real
mat area, a ring or cage carries heavy bags to strike, and a
cage is a sparring room, so a transposed kind is refused rather
than recorded. A studio that allows sparring must also carry
gloves and shin guards to lend, because nobody spars unprotected
on the marina's watch.

A booking declares its students, discipline and level, and the
heavy bags, gloves and shin guards it will use: the discipline
must be one the studio is built for (ring work in a ring, mixed
martial arts in a cage, the tatami arts on tatami, everything in
a mixed studio), grappling needs four square metres of mat per
student, and equipment beyond the students -- or beyond the
studio's inventory -- is refused whole rather than trimmed.
Sparring is the gated case: it runs only where the studio allows
it, never for beginners, always under a named instructor, with
every student in gloves and shin guards, and nobody under
twelve spars. An advanced class likewise names its instructor,
and nobody under five trains.

The hourly rate, deposit and per-pair glove and shin-guard hire
prices are snapshotted at booking time; the deposit is held
outside the invoice and settled explicitly, returned or
forfeited, never netted against the bill. The shared venue
mechanics live in ``venue_common``; this module carries the
martial arts names, codes, the studio-shape and booking gates
and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

STUDIO_KINDS = ("tatami", "ring", "cage", "mixed")
DISCIPLINES = (
    "karate",
    "judo",
    "taekwondo",
    "boxing",
    "muay-thai",
    "jiu-jitsu",
    "aikido",
    "kung-fu",
    "mma",
)
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=3)
MINIMUM_AGE = 5
SPARRING_MINIMUM_AGE = 12
# A throw needs room to land: grappling students each get four
# square metres of mat, so a small tatami cannot take a big class.
GRAPPLING_MAT_SQM_PER_STUDENT = 4
# Which disciplines each studio kind is built for. A mixed studio
# offers everything; the specialist rooms refuse the rest whole.
_KIND_DISCIPLINES = {
    "tatami": ("karate", "judo", "taekwondo", "jiu-jitsu", "aikido", "kung-fu"),
    "ring": ("boxing", "muay-thai"),
    "cage": ("mma",),
    "mixed": DISCIPLINES,
}
GRAPPLING_DISCIPLINES = ("judo", "jiu-jitsu", "aikido")

_SPEC = venue_bookings.venue_spec("martial_arts", "studio", MAX_BOOKING)

_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Glove hire", "gloves_used", "glove_cents"),
        ("Shin guard hire", "shin_guards_used", "shin_guard_cents"),
    ),
    venue_filters=(("kind", STUDIO_KINDS),),
)


def _require_inventory(value: int, capacity: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        capacity,
        f"invalid_martial_arts_{field}",
        f"{field} must be a whole number",
        f"a martial arts studio of capacity {capacity} takes 0..{capacity} {field}, not {value}",
    )


def create_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    mat_area_sqm: int,
    heavy_bags: int = 0,
    glove_pairs: int = 0,
    shin_guard_sets: int = 0,
    allows_sparring: bool = False,
    hourly_cents: int,
    deposit_cents: int,
    glove_cents: int = 0,
    shin_guard_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    validate.require_int_range(
        mat_area_sqm,
        10,
        500,
        "invalid_martial_arts_mat_area_sqm",
        "mat_area_sqm must be a whole number",
        f"a martial arts studio carries 10..500 square metres of mat, not {mat_area_sqm}",
    )
    _require_inventory(heavy_bags, capacity, "heavy_bags")
    _require_inventory(glove_pairs, capacity, "glove_pairs")
    _require_inventory(shin_guard_sets, capacity, "shin_guard_sets")
    if not isinstance(allows_sparring, bool):
        raise ValidationError(
            "invalid_martial_arts_allows_sparring", "allows_sparring must be true or false"
        )
    if clean_kind in {"tatami", "mixed"} and mat_area_sqm < 30:
        raise ValidationError(
            "martial_arts_studio_needs_mat_area",
            f"a {clean_kind} martial arts studio carries at least 30 square metres of mat",
        )
    if clean_kind in {"ring", "cage", "mixed"} and not heavy_bags:
        raise ValidationError(
            "martial_arts_studio_needs_heavy_bags",
            f"a {clean_kind} martial arts studio carries at least one heavy bag",
        )
    if clean_kind == "cage" and not allows_sparring:
        raise ValidationError(
            "martial_arts_cage_allows_sparring",
            "a cage martial arts studio is a sparring room and allows sparring",
        )
    if allows_sparring and (not glove_pairs or not shin_guard_sets):
        raise ValidationError(
            "martial_arts_sparring_needs_protection",
            "a martial arts studio that allows sparring lends gloves and shin guards",
        )
    return _VENUE.create(
        conn,
        actor,
        venue_common.VenueShell(code, name, capacity, hourly_cents, deposit_cents),
        extra=(
            ("kind", clean_kind, "checked"),
            ("mat_area_sqm", mat_area_sqm, "checked"),
            ("heavy_bags", heavy_bags, "checked"),
            ("glove_pairs", glove_pairs, "checked"),
            ("shin_guard_sets", shin_guard_sets, "checked"),
            ("allows_sparring", int(allows_sparring), "checked"),
            ("glove_cents", glove_cents, "non_negative"),
            ("shin_guard_cents", shin_guard_cents, "non_negative"),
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
    students: int,
    discipline: str = "karate",
    level: str = "all-levels",
    instructor: str = "",
    youngest_age: int = 0,
    sparring: bool = False,
    bags_used: int = 0,
    gloves_used: int = 0,
    shin_guards_used: int = 0,
) -> dict[str, object]:
    clean_discipline = validate.require_choice(discipline, "discipline", DISCIPLINES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_instructor = validate.require_optional_name(
        instructor, "invalid_martial_arts_instructor", "instructor"
    )
    if not isinstance(sparring, bool):
        raise ValidationError("invalid_martial_arts_sparring", "sparring must be true or false")
    if clean_level == "advanced" and not clean_instructor:
        raise ValidationError(
            "martial_arts_advanced_needs_instructor",
            "an advanced martial arts class must name its instructor",
        )
    if sparring and clean_level == "beginner":
        raise ValidationError(
            "martial_arts_beginners_do_not_spar",
            "a beginner martial arts class does not spar",
        )
    if sparring and not clean_instructor:
        raise ValidationError(
            "martial_arts_sparring_needs_instructor",
            "a sparring martial arts session must name its instructor",
        )
    validate.require_positive(students, "students")
    validate.require_int_range(
        youngest_age,
        0,
        120,
        "invalid_martial_arts_youngest_age",
        "youngest_age must be a whole number",
        f"youngest_age is 0..120, not {youngest_age}",
    )
    if youngest_age and youngest_age < MINIMUM_AGE:
        raise ValidationError(
            "martial_arts_youngest_too_young",
            f"the youngest student is {youngest_age}; nobody under {MINIMUM_AGE} trains",
        )
    if sparring and youngest_age and youngest_age < SPARRING_MINIMUM_AGE:
        raise ValidationError(
            "martial_arts_sparring_youngest_too_young",
            f"the youngest student is {youngest_age}; nobody under "
            f"{SPARRING_MINIMUM_AGE} spars",
        )
    venue_common.require_used("martial_arts", "students", bags_used, students, "bags")
    venue_common.require_used("martial_arts", "students", gloves_used, students, "gloves")
    venue_common.require_used("martial_arts", "students", shin_guards_used, students, "shin_guards")
    if sparring and (gloves_used != students or shin_guards_used != students):
        raise ValidationError(
            "martial_arts_sparring_needs_protection",
            f"a sparring session puts each of its {students} students " "in gloves and shin guards",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = venue_common.fetch_bookable(conn, _SPEC, studio_id, customer_id)
        booking_common.require_guests_fit(
            students,
            studio["capacity"],
            f"{students} students exceed martial arts studio capacity {studio['capacity']}",
        )
        studio_kind = str(studio["kind"])
        if clean_discipline not in _KIND_DISCIPLINES[studio_kind]:
            raise ValidationError(
                "martial_arts_discipline_not_in_studio",
                f"a {studio_kind} martial arts studio does not offer "
                f"{clean_discipline} sessions",
            )
        if sparring and not store.as_int(studio["allows_sparring"]):
            raise ValidationError(
                "martial_arts_sparring_not_allowed",
                f"martial arts studio {studio['code']} does not allow sparring",
            )
        if clean_discipline in GRAPPLING_DISCIPLINES:
            needed = students * GRAPPLING_MAT_SQM_PER_STUDENT
            if needed > store.as_int(studio["mat_area_sqm"]):
                raise ValidationError(
                    "martial_arts_mat_area_too_small",
                    f"{students} grappling students need {needed} square metres of mat; "
                    f"martial arts studio {studio['code']} carries {studio['mat_area_sqm']}",
                )
        for field, value, held in (
            ("bags", bags_used, "heavy_bags"),
            ("gloves", gloves_used, "glove_pairs"),
            ("shin_guards", shin_guards_used, "shin_guard_sets"),
        ):
            if value > store.as_int(studio[held]):
                raise ValidationError(
                    f"martial_arts_{field}_exceed_studio",
                    f"{value} {field} for martial arts studio {studio['code']} "
                    f"with {studio[held]} {field}",
                )
        return _VENUE.insert_booking(
            conn,
            actor,
            studio,
            venue_common.BookingShell(studio_id, customer_id, starts_at, ends_at, students),
            extra=(
                ("discipline", clean_discipline),
                ("level", clean_level),
                ("instructor", clean_instructor),
                ("youngest_age", youngest_age),
                ("sparring", int(sparring)),
                ("bags_used", bags_used),
                ("gloves_used", gloves_used),
                ("shin_guards_used", shin_guards_used),
                ("glove_cents", store.as_int(studio["glove_cents"])),
                ("shin_guard_cents", store.as_int(studio["shin_guard_cents"])),
            ),
        )


get_booking, list_bookings, transition_booking, settle_deposit, invoice_booking = (
    _VENUE.booking_methods()
)


def martial_arts_report(conn: sqlite3.Connection) -> dict[str, object]:
    return _VENUE.report(
        conn,
        {
            "studios": _VENUE.venue_count(conn),
            "studios_by_kind": _VENUE.venues_by(conn, "kind", STUDIO_KINDS),
            "sparring_studios": _VENUE.venues_flagged(conn, "allows_sparring"),
            **_VENUE.venue_sums(
                conn,
                ("mat_area_sqm", "mat_area_sqm"),
                ("heavy_bags", "heavy_bags"),
                ("glove_pairs", "glove_pairs"),
                ("shin_guard_sets", "shin_guard_sets"),
            ),
            **_VENUE.booking_sums(
                conn,
                ("students", "guests"),
                ("sparring_sessions", "sparring"),
                ("bags_used", "bags_used"),
                ("gloves_used", "gloves_used"),
                ("shin_guards_used", "shin_guards_used"),
            ),
            "bookings_by_discipline": _VENUE.bookings_by(conn, "discipline", DISCIPLINES),
            "bookings_by_level": _VENUE.bookings_by(conn, "level", LEVELS),
        },
    )
