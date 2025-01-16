"""Tender dock spots rented by the month to a customer's small boats.

An assignment snapshots the spot's monthly rate at signing, so a later
price change never rewrites an existing agreement. A tender must fit the
spot's maximum length, a spot holds one tender at a time, and a customer
may hold at most two overlapping active assignments. Billing is by whole
calendar months from the start date (see :mod:`moorwise.lockers`): partial
months at the end of an assignment are not invoiced here, and months
already invoiced are never billed twice.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import storage_catalog, storage_common, storage_reports, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

SPOT_STATUSES = ("available", "maintenance", "closed")
ASSIGNMENT_STATUSES = ("active", "ended", "cancelled")
MAX_ACTIVE_TENDERS_PER_CUSTOMER = 2


def create_spot(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    monthly_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(max_length_cm, "max_length_cm")
    validate.require_non_negative(monthly_cents, "monthly_cents")
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.TENDER_SPOTS,
        clean_code,
        "duplicate_tender_spot_code",
        ("code", "max_length_cm", "monthly_cents"),
        (clean_code, max_length_cm, monthly_cents),
        get_spot,
    )


def get_spot(conn: sqlite3.Connection, spot_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(conn, storage_common.TENDER_SPOTS, spot_id)


def list_spots(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SPOT_STATUSES))
    return storage_catalog.list_resources(
        conn, storage_common.TENDER_SPOTS, limit, [("status", status, "")]
    )


def set_spot_status(
    conn: sqlite3.Connection,
    actor: str,
    spot_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.TENDER_SPOTS, spot_id, status, get_spot, today
    )


def assign_tender(
    conn: sqlite3.Connection,
    actor: str,
    *,
    spot_id: int,
    customer_id: int,
    tender_name: str,
    length_cm: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    clean_name = validate.require_text(tender_name, "tender_name", max_length=120)
    validate.require_positive(length_cm, "length_cm")
    start, end = storage_common.parse_window(starts_on, ends_on)
    with store.write_transaction(conn):
        spot = get_spot(conn, spot_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(
            spot, "available", "tender_spot_not_available", "tender spot", spot["code"]
        )
        if length_cm > store.as_int(spot["max_length_cm"]):
            raise ValidationError(
                "tender_too_long",
                f"tender is {length_cm}cm; spot {spot['code']} "
                f"takes at most {spot['max_length_cm']}cm",
            )
        storage_common.require_window_free(
            conn,
            storage_common.TENDER_SPOTS,
            spot_id,
            start,
            end,
            "tender_spot_occupied",
            f"tender spot {spot['code']} is already assigned in that window",
        )
        held = store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM tender_assignments WHERE customer_id = ? "
            "AND status = 'active' AND starts_on < ? AND ? < ends_on",
            (customer_id, end.isoformat(), start.isoformat()),
        )
        if held >= MAX_ACTIVE_TENDERS_PER_CUSTOMER:
            raise ConflictError(
                "customer_tender_limit",
                f"customer {customer_id} already holds {held} tenders in that window; "
                f"the limit is {MAX_ACTIVE_TENDERS_PER_CUSTOMER}",
            )
        assignment_id = store.insert_row(
            conn,
            "INSERT INTO tender_assignments (spot_id, customer_id, tender_name, "
            "length_cm, starts_on, ends_on, status, monthly_cents, "
            "invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, 0, ?)",
            (
                spot_id,
                customer_id,
                clean_name,
                length_cm,
                start.isoformat(),
                end.isoformat(),
                store.as_int(spot["monthly_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "assign",
            "tender_assignment",
            assignment_id,
            f"spot {spot['code']} {clean_name} {starts_on}..{ends_on}",
        )
    return get_assignment(conn, assignment_id)


_ASSIGNMENT_SELECT = (
    "SELECT a.*, s.code AS spot_code, c.name AS customer_name "
    "FROM tender_assignments a "
    "JOIN tender_spots s ON s.id = a.spot_id "
    "JOIN customers c ON c.id = a.customer_id "
)


def get_assignment(conn: sqlite3.Connection, assignment_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(
        conn, _ASSIGNMENT_SELECT, "a", assignment_id, "assignment_id", "tender_assignment"
    )


def list_assignments(
    conn: sqlite3.Connection,
    *,
    spot_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ASSIGNMENT_STATUSES))
    return storage_catalog.list_bookings(
        conn,
        _ASSIGNMENT_SELECT,
        [("a.spot_id", spot_id), ("a.customer_id", customer_id), ("a.status", status)],
        "a.starts_on, a.id",
        limit,
    )


def _transition_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int, target: str
) -> dict[str, object]:
    return storage_common.transition(
        conn,
        actor,
        "tender_assignments",
        assignment_id,
        target,
        get_assignment,
        ("active",),
        "invalid_assignment_transition",
        "assignment",
    )


def end_assignment(conn: sqlite3.Connection, actor: str, assignment_id: int) -> dict[str, object]:
    return _transition_assignment(conn, actor, assignment_id, "ended")


def cancel_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int
) -> dict[str, object]:
    return _transition_assignment(conn, actor, assignment_id, "cancelled")


def invoice_assignment_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    assignment_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months not yet billed on an assignment."""
    validate.require_positive(months, "months")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        assignment = get_assignment(conn, assignment_id)
        if assignment["status"] == "cancelled":
            raise StateError("assignment_cancelled", f"assignment {assignment_id} is cancelled")
        return storage_common.invoice_months(
            conn,
            actor,
            storage_common.TENDER_ASSIGNMENT_BILLING,
            assignment,
            assignment_id,
            months,
            due_date,
            store.as_int(assignment["customer_id"]),
            lambda period_start, period_end: [
                (
                    f"tender spot {assignment['spot_code']} "
                    f"({assignment['tender_name']}) "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    store.as_int(assignment["monthly_cents"]),
                )
            ],
        )


def tenders_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Spot occupancy today, plus monthly recurring assignment revenue."""
    row = storage_reports.occupancy(conn, storage_common.TENDER_SPOTS, today)[0]
    assignments, mrr = storage_reports.recurring_revenue(conn, storage_common.TENDER_SPOTS, today)
    return {
        "as_of": today.isoformat(),
        "total_spots": row["total"],
        "free_spots": row["free"],
        "occupied_spots": row["occupied"],
        "out_of_service_spots": row["out_of_service"],
        "active_assignments": assignments,
        "monthly_recurring_cents": mrr,
    }
