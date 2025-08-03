"""Marina pilates studio bookings.

A studio is hired exclusively for a half-open window
``[starts_at, ends_at)`` of at most two hours, so one class ending
at 09:00 and another starting at 09:00 do not clash. Studios are
mat, reformer or mixed rooms, and the kind is held to the apparatus
actually installed: a mat studio carries no apparatus, a reformer
studio carries at least one reformer, and a mixed studio carries
reformers plus chairs or barrels, so a transposed kind is refused
rather than recorded. A booking declares its participants, focus
and level, and the reformers, chairs and barrels it will use: an
apparatus focus puts every participant on that apparatus, a mat
focus uses none of it, and apparatus beyond the participants -- or
beyond the studio's inventory -- is refused whole rather than
trimmed. An advanced class must name its instructor.

The hourly rate, deposit and per-reformer hire price are
snapshotted at booking time; the deposit is held outside the
invoice and settled explicitly, returned or forfeited, never
netted against the bill. The shared venue mechanics live in
``venue_common``; this module carries the pilates names, codes,
the studio-shape and booking gates and the report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import booking_common, store, validate, venue_bookings, venue_common
from moorwise.errors import ValidationError

STUDIO_KINDS = ("mat", "reformer", "mixed")
FOCUSES = ("mat", "reformer", "chair", "barrel")
LEVELS = ("beginner", "intermediate", "advanced", "all-levels")
STUDIO_STATUSES = venue_common.VENUE_STATUSES
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
DEPOSIT_STATUSES = venue_common.DEPOSIT_STATUSES
MAX_BOOKING = timedelta(hours=2)

_SPEC = venue_bookings.venue_spec("pilates", "studio", MAX_BOOKING)


_VENUE = venue_bookings.VenueBookings(
    _SPEC,
    invoice_extra_lines=venue_bookings.quantity_lines(
        ("Reformer hire", "reformers_used", "reformer_cents")
    ),
    venue_filters=(("kind", STUDIO_KINDS),),
)


def _require_apparatus(value: int, capacity: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        capacity,
        f"invalid_pilates_{field}",
        f"{field} must be a whole number",
        f"a pilates studio of capacity {capacity} takes 0..{capacity} {field}, not {value}",
    )


def create_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    capacity: int,
    reformers: int = 0,
    chairs: int = 0,
    barrels: int = 0,
    hourly_cents: int,
    deposit_cents: int,
    reformer_cents: int = 0,
) -> dict[str, object]:
    clean_kind = validate.require_choice(kind, "kind", STUDIO_KINDS)
    validate.require_positive(capacity, "capacity")
    _require_apparatus(reformers, capacity, "reformers")
    _require_apparatus(chairs, capacity, "chairs")
    _require_apparatus(barrels, capacity, "barrels")
    if clean_kind == "mat" and (reformers or chairs or barrels):
        raise ValidationError(
            "pilates_mat_studio_has_apparatus",
            "a mat pilates studio carries no reformers, chairs or barrels",
        )
    if clean_kind == "reformer" and not reformers:
        raise ValidationError(
            "pilates_reformer_studio_needs_reformers",
            "a reformer pilates studio carries at least one reformer",
        )
    if clean_kind == "mixed" and not (reformers and (chairs or barrels)):
        raise ValidationError(
            "pilates_mixed_studio_needs_apparatus",
            "a mixed pilates studio carries reformers plus chairs or barrels",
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
            ("reformers", reformers, "checked"),
            ("chairs", chairs, "checked"),
            ("barrels", barrels, "checked"),
            ("reformer_cents", reformer_cents, "non_negative"),
        ),
    )


get_studio = _VENUE.get_venue


list_studios = _VENUE.list_venues


set_studio_status = _VENUE.set_venue_status


def _require_used(value: int, participants: int, field: str) -> None:
    validate.require_int_range(
        value,
        0,
        participants,
        f"invalid_pilates_{field}_used",
        f"{field}_used must be a whole number",
        f"{participants} participants use at most {participants} {field}, not {value}",
    )


def book_studio(
    conn: sqlite3.Connection,
    actor: str,
    *,
    studio_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    participants: int,
    focus: str = "mat",
    level: str = "all-levels",
    instructor: str = "",
    reformers_used: int = 0,
    chairs_used: int = 0,
    barrels_used: int = 0,
) -> dict[str, object]:
    clean_focus = validate.require_choice(focus, "focus", FOCUSES)
    clean_level = validate.require_choice(level, "level", LEVELS)
    clean_instructor = instructor.strip() if isinstance(instructor, str) else instructor
    if not isinstance(clean_instructor, str) or len(clean_instructor) > 120:
        raise ValidationError(
            "invalid_pilates_instructor", "instructor must be a name of at most 120 characters"
        )
    if clean_level == "advanced" and not clean_instructor:
        raise ValidationError(
            "pilates_advanced_needs_instructor",
            "an advanced pilates class must name its instructor",
        )
    validate.require_positive(participants, "participants")
    _require_used(reformers_used, participants, "reformers")
    _require_used(chairs_used, participants, "chairs")
    _require_used(barrels_used, participants, "barrels")
    used = {
        "reformer": reformers_used,
        "chair": chairs_used,
        "barrel": barrels_used,
    }
    if clean_focus == "mat" and any(used.values()):
        raise ValidationError(
            "pilates_mat_focus_uses_no_apparatus",
            "a mat-focus pilates class uses no reformers, chairs or barrels",
        )
    if clean_focus != "mat" and used[clean_focus] != participants:
        raise ValidationError(
            f"pilates_{clean_focus}_focus_needs_each_participant",
            f"a {clean_focus}-focus pilates class puts each of its "
            f"{participants} participants on a {clean_focus}",
        )
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    with store.write_transaction(conn):
        studio = venue_common.fetch_bookable(conn, _SPEC, studio_id, customer_id)
        booking_common.require_guests_fit(
            participants,
            studio["capacity"],
            f"{participants} participants exceed pilates studio capacity {studio['capacity']}",
        )
        for field, value in (
            ("reformers", reformers_used),
            ("chairs", chairs_used),
            ("barrels", barrels_used),
        ):
            if value > store.as_int(studio[field]):
                raise ValidationError(
                    f"pilates_{field}_exceed_studio",
                    f"{value} {field} for pilates studio {studio['code']} "
                    f"with {studio[field]} {field}",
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
                ("focus", clean_focus),
                ("level", clean_level),
                ("instructor", clean_instructor),
                ("reformers_used", reformers_used),
                ("chairs_used", chairs_used),
                ("barrels_used", barrels_used),
                ("reformer_cents", store.as_int(studio["reformer_cents"])),
            ),
        )


get_booking = _VENUE.get_booking
list_bookings = _VENUE.list_bookings
transition_booking = _VENUE.transition_booking
settle_deposit = _VENUE.settle_deposit
invoice_booking = _VENUE.invoice_booking


def pilates_report(conn: sqlite3.Connection) -> dict[str, object]:
    studios = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(reformers), 0) AS reformers, "
        "COALESCE(SUM(chairs), 0) AS chairs, "
        "COALESCE(SUM(barrels), 0) AS barrels FROM pilates_studios",
    )[0]
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(guests), 0) AS participants, "
        "COALESCE(SUM(reformers_used), 0) AS reformers_used, "
        "COALESCE(SUM(chairs_used), 0) AS chairs_used, "
        "COALESCE(SUM(barrels_used), 0) AS barrels_used "
        "FROM pilates_bookings WHERE status != 'cancelled'",
    )[0]
    return _VENUE.report(
        conn,
        {
            "studios": store.fetch_count(conn, "SELECT COUNT(*) FROM pilates_studios"),
            "studios_by_kind": store.grouped_counts(
                conn, "SELECT kind, COUNT(*) FROM pilates_studios GROUP BY kind", STUDIO_KINDS
            ),
            "reformers": store.as_int(studios["reformers"]),
            "chairs": store.as_int(studios["chairs"]),
            "barrels": store.as_int(studios["barrels"]),
            "participants": store.as_int(totals["participants"]),
            "reformers_used": store.as_int(totals["reformers_used"]),
            "chairs_used": store.as_int(totals["chairs_used"]),
            "barrels_used": store.as_int(totals["barrels_used"]),
            "bookings_by_focus": store.grouped_counts(
                conn,
                "SELECT focus, COUNT(*) FROM pilates_bookings "
                "WHERE status != 'cancelled' GROUP BY focus",
                FOCUSES,
            ),
            "bookings_by_level": store.grouped_counts(
                conn,
                "SELECT level, COUNT(*) FROM pilates_bookings "
                "WHERE status != 'cancelled' GROUP BY level",
                LEVELS,
            ),
        },
    )
