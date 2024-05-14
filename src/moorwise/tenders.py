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

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.lockers import add_months, whole_months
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
    with store.write_transaction(conn):
        store.require_unique(conn, "tender_spots", "code", clean_code, "duplicate_tender_spot_code")
        spot_id = store.insert_row(
            conn,
            "INSERT INTO tender_spots (code, max_length_cm, monthly_cents, status, "
            "created_at) VALUES (?, ?, ?, 'available', ?)",
            (clean_code, max_length_cm, monthly_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "tender_spot", spot_id, clean_code)
    return get_spot(conn, spot_id)


def get_spot(conn: sqlite3.Connection, spot_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM tender_spots WHERE id = ?", spot_id, "spot_id", "tender_spot"
    )


def list_spots(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SPOT_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM tender_spots WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_spot_status(
    conn: sqlite3.Connection,
    actor: str,
    spot_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", SPOT_STATUSES)
    with store.write_transaction(conn):
        get_spot(conn, spot_id)
        if status != "available":
            active = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM tender_assignments WHERE spot_id = ? "
                "AND status = 'active' AND ends_on > ?",
                (spot_id, (today or date.today()).isoformat()),
            )
            if active:
                raise StateError(
                    "tender_spot_has_active_assignments",
                    f"tender spot {spot_id} has {active} current/future assignment(s)",
                )
        store.set_status(conn, actor, "tender_spots", spot_id, status)
    return get_spot(conn, spot_id)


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
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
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
        store.require_no_clash(
            conn,
            "SELECT id FROM tender_assignments WHERE spot_id = ? "
            "AND status = 'active' AND starts_on < ? AND ? < ends_on",
            (spot_id, end.isoformat(), start.isoformat()),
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


def get_assignment(conn: sqlite3.Connection, assignment_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT a.*, s.code AS spot_code, c.name AS customer_name "
        "FROM tender_assignments a "
        "JOIN tender_spots s ON s.id = a.spot_id "
        "JOIN customers c ON c.id = a.customer_id WHERE a.id = ?",
        assignment_id,
        "assignment_id",
        "tender_assignment",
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
    return store.fetch_all(
        conn,
        "SELECT a.*, s.code AS spot_code, c.name AS customer_name "
        "FROM tender_assignments a "
        "JOIN tender_spots s ON s.id = a.spot_id "
        "JOIN customers c ON c.id = a.customer_id "
        "WHERE (? = 0 OR a.spot_id = ?) AND (? = 0 OR a.customer_id = ?) "
        "AND (? = '' OR a.status = ?) ORDER BY a.starts_on, a.id LIMIT ?",
        (spot_id, spot_id, customer_id, customer_id, status, status, limit),
    )


def _transition_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_assignment(conn, assignment_id)
        store.require_state(
            current,
            "active",
            "invalid_assignment_transition",
            "assignment",
            assignment_id,
            target,
        )
        store.set_status(
            conn, actor, "tender_assignments", assignment_id, target, action=target, detail=""
        )
    return get_assignment(conn, assignment_id)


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
        start = validate.parse_date(str(assignment["starts_on"]), "starts_on")
        end = validate.parse_date(str(assignment["ends_on"]), "ends_on")
        already = store.as_int(assignment["invoiced_months"])
        available = whole_months(start, end)
        if already + months > available:
            raise StateError(
                "assignment_months_exceeded",
                f"assignment {assignment_id} has {available} whole month(s), "
                f"{already} already invoiced; cannot bill {months} more",
            )
        period_start = add_months(start, already)
        period_end = add_months(start, already + months)
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(assignment["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"tender spot {assignment['spot_code']} "
                    f"({assignment['tender_name']}) "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    store.as_int(assignment["monthly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE tender_assignments SET invoiced_months = ? WHERE id = ?",
            (already + months, assignment_id),
        )
        store.audit(
            conn, actor, "invoice", "tender_assignment", assignment_id, f"{months} month(s)"
        )
    return invoice


def tenders_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Spot occupancy today, plus monthly recurring assignment revenue."""
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "SUM(CASE WHEN s.status = 'available' AND NOT EXISTS ("
        "  SELECT 1 FROM tender_assignments a WHERE a.spot_id = s.id "
        "  AND a.status = 'active' AND a.starts_on <= ? AND ? < a.ends_on"
        ") THEN 1 ELSE 0 END) AS free, "
        "SUM(CASE WHEN EXISTS ("
        "  SELECT 1 FROM tender_assignments a WHERE a.spot_id = s.id "
        "  AND a.status = 'active' AND a.starts_on <= ? AND ? < a.ends_on"
        ") THEN 1 ELSE 0 END) AS occupied, "
        "SUM(CASE WHEN s.status != 'available' THEN 1 ELSE 0 END) AS out_of_service "
        "FROM tender_spots s",
        (today.isoformat(), today.isoformat(), today.isoformat(), today.isoformat()),
    ).fetchone()
    revenue = conn.execute(
        "SELECT COUNT(*) AS assignments, COALESCE(SUM(monthly_cents), 0) AS mrr "
        "FROM tender_assignments WHERE status = 'active' "
        "AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    ).fetchone()
    return {
        "as_of": today.isoformat(),
        "total_spots": int(row["total"]),
        "free_spots": int(row["free"] or 0),
        "occupied_spots": int(row["occupied"] or 0),
        "out_of_service_spots": int(row["out_of_service"] or 0),
        "active_assignments": int(revenue["assignments"]),
        "monthly_recurring_cents": int(revenue["mrr"]),
    }
