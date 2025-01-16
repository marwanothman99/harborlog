"""Winter storage: indoor sheds and outdoor hardstanding by the month.

A booking snapshots the space's monthly rate at signing, so a later price
change never rewrites an existing agreement. Billing is by whole calendar
months from the start date (shared with locker rentals): partial months at
the end of a booking are not invoiced here, and months already invoiced are
never billed twice. A vessel must fit with 50cm clearance on length and
beam; draft is irrelevant ashore.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import storage_catalog, storage_common, storage_reports, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_vessel
from moorwise.scheduling import Dimensions, berth_fits

SPACE_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "stored", "launched", "cancelled")
_TRANSITIONS = {
    "booked": ("stored", "cancelled"),
    "stored": ("launched",),
    "launched": (),
    "cancelled": (),
}


def create_space(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    max_beam_cm: int,
    monthly_cents: int,
    indoor: bool = False,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(max_length_cm, "max_length_cm")
    validate.require_positive(max_beam_cm, "max_beam_cm")
    validate.require_non_negative(monthly_cents, "monthly_cents")
    if not isinstance(indoor, bool):
        raise ValidationError("invalid_indoor", "indoor must be a boolean")
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.WINTER_SPACES,
        clean_code,
        "duplicate_winter_space_code",
        ("code", "max_length_cm", "max_beam_cm", "monthly_cents", "indoor"),
        (clean_code, max_length_cm, max_beam_cm, monthly_cents, 1 if indoor else 0),
        get_space,
    )


def get_space(conn: sqlite3.Connection, space_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(conn, storage_common.WINTER_SPACES, space_id)


def list_spaces(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    indoor: bool | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SPACE_STATUSES))
    if indoor is not None and not isinstance(indoor, bool):
        raise ValidationError("invalid_indoor", "indoor must be a boolean")
    indoor_flag = -1 if indoor is None else (1 if indoor else 0)
    return storage_catalog.list_resources(
        conn,
        storage_common.WINTER_SPACES,
        limit,
        [("status", status, ""), ("indoor", indoor_flag, -1)],
    )


def set_space_status(
    conn: sqlite3.Connection,
    actor: str,
    space_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.WINTER_SPACES, space_id, status, get_space, today
    )


def book_winter(
    conn: sqlite3.Connection,
    actor: str,
    *,
    space_id: int,
    vessel_id: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start, end = storage_common.parse_window(starts_on, ends_on)
    with store.write_transaction(conn):
        space = get_space(conn, space_id)
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        store.require_state(
            space, "available", "winter_space_not_available", "winter space", space_id
        )
        # Draft is meaningless ashore; 1cm on both sides keeps the shared
        # fit check (which requires positive dimensions) neutral on draft.
        fit = berth_fits(
            Dimensions(
                length_cm=store.as_int(vessel["length_cm"]),
                beam_cm=store.as_int(vessel["beam_cm"]),
                draft_cm=1,
            ),
            Dimensions(
                length_cm=store.as_int(space["max_length_cm"]),
                beam_cm=store.as_int(space["max_beam_cm"]),
                draft_cm=1,
            ),
        )
        if not fit.fits:
            raise ValidationError(
                "vessel_does_not_fit",
                f"vessel does not fit winter space {space['code']}: " + "; ".join(fit.reasons),
            )
        storage_common.require_window_free(
            conn,
            storage_common.WINTER_SPACES,
            space_id,
            start,
            end,
            "winter_space_occupied",
            f"winter space {space['code']} is already promised for that window",
            limit_one=True,
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO winter_bookings (space_id, vessel_id, starts_on, "
            "ends_on, status, monthly_cents, invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, 0, ?)",
            (
                space_id,
                vessel_id,
                start.isoformat(),
                end.isoformat(),
                store.as_int(space["monthly_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "winter_booking",
            booking_id,
            f"space {space['code']} {starts_on}..{ends_on}",
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT b.*, s.code AS space_code, s.indoor AS indoor, "
    "v.name AS vessel_name, v.customer_id AS customer_id "
    "FROM winter_bookings b "
    "JOIN winter_spaces s ON s.id = b.space_id "
    "JOIN vessels v ON v.id = b.vessel_id "
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(
        conn, _BOOKING_SELECT, "b", booking_id, "booking_id", "winter_booking"
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    space_id: int = 0,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return storage_catalog.list_bookings(
        conn,
        _BOOKING_SELECT,
        [("b.space_id", space_id), ("b.vessel_id", vessel_id), ("b.status", status)],
        "b.starts_on, b.id",
        limit,
    )


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", BOOKING_STATUSES)
    return storage_common.transition(
        conn,
        actor,
        "winter_bookings",
        booking_id,
        target,
        get_booking,
        tuple(status for status, targets in _TRANSITIONS.items() if target in targets),
        "invalid_winter_booking_transition",
        "winter booking",
        cannot_message=True,
    )


def invoice_booking_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months not yet billed on a booking."""
    validate.require_positive(months, "months")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] == "cancelled":
            raise StateError("winter_booking_cancelled", f"booking {booking_id} is cancelled")
        kind = "indoor" if store.as_int(booking["indoor"]) else "outdoor"
        return storage_common.invoice_months(
            conn,
            actor,
            storage_common.WINTER_BOOKING_BILLING,
            booking,
            booking_id,
            months,
            due_date,
            store.as_int(booking["customer_id"]),
            lambda period_start, period_end: [
                (
                    f"{kind} winter storage {booking['space_code']} "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    store.as_int(booking["monthly_cents"]),
                )
            ],
        )


def winter_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Occupancy today split indoor/outdoor, plus recurring monthly revenue."""
    labels = {1: "indoor", 0: "outdoor"}
    by_kind = [
        {
            "kind": labels[store.as_int(row["group"])],
            "total": row["total"],
            "free": row["free"],
            "occupied": row["occupied"],
            "out_of_service": row["out_of_service"],
        }
        for row in storage_reports.occupancy(
            conn, storage_common.WINTER_SPACES, today, group_column="indoor", group_values=(1, 0)
        )
    ]
    bookings, mrr = storage_reports.recurring_revenue(conn, storage_common.WINTER_SPACES, today)
    return {
        "as_of": today.isoformat(),
        "by_kind": by_kind,
        "active_bookings": bookings,
        "monthly_recurring_cents": mrr,
    }
