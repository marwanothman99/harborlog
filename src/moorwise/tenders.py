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

from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.lockers import add_months, whole_months
from moorwise.registry import get_customer
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_interval,
    require_non_negative,
    require_positive,
    require_text,
)

SPOT_STATUSES = ("available", "maintenance", "closed")
ASSIGNMENT_STATUSES = ("active", "ended", "cancelled")
MAX_ACTIVE_TENDERS_PER_CUSTOMER = 2

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tender_spots (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tender_assignments (
    id INTEGER PRIMARY KEY,
    spot_id INTEGER NOT NULL REFERENCES tender_spots(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    tender_name TEXT NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX IF NOT EXISTS tender_assignments_spot_window
    ON tender_assignments (spot_id, status, starts_on, ends_on);
CREATE INDEX IF NOT EXISTS tender_assignments_customer_window
    ON tender_assignments (customer_id, status, starts_on, ends_on);
"""


def create_spot(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    monthly_cents: int,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    require_positive(max_length_cm, "max_length_cm")
    require_non_negative(monthly_cents, "monthly_cents")
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM tender_spots WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_tender_spot_code", f"a tender spot already uses code {clean_code}"
            )
        cur = conn.execute(
            "INSERT INTO tender_spots (code, max_length_cm, monthly_cents, status, "
            "created_at) VALUES (?, ?, ?, 'available', ?)",
            (clean_code, max_length_cm, monthly_cents, utc_now()),
        )
        spot_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "tender_spot", spot_id, clean_code)
    return get_spot(conn, spot_id)


def get_spot(conn: sqlite3.Connection, spot_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT * FROM tender_spots WHERE id = ?",
        require_positive(spot_id, "spot_id"),
        "tender_spot",
    )


def list_spots(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", SPOT_STATUSES)
    rows = conn.execute(
        "SELECT * FROM tender_spots WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_spot_status(
    conn: sqlite3.Connection,
    actor: str,
    spot_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    require_choice(status, "status", SPOT_STATUSES)
    with write_transaction(conn):
        get_spot(conn, spot_id)
        if status != "available":
            active = int(
                conn.execute(
                    "SELECT COUNT(*) FROM tender_assignments WHERE spot_id = ? "
                    "AND status = 'active' AND ends_on > ?",
                    (spot_id, (today or date.today()).isoformat()),
                ).fetchone()[0]
            )
            if active:
                raise StateError(
                    "tender_spot_has_active_assignments",
                    f"tender spot {spot_id} has {active} current/future assignment(s)",
                )
        conn.execute("UPDATE tender_spots SET status = ? WHERE id = ?", (status, spot_id))
        audit(conn, actor, "status", "tender_spot", spot_id, status)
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
    clean_name = require_text(tender_name, "tender_name", max_length=120)
    require_positive(length_cm, "length_cm")
    start = parse_date(starts_on, "starts_on")
    end = parse_date(ends_on, "ends_on")
    require_interval(start, end, start_field="starts_on")
    with write_transaction(conn):
        spot = get_spot(conn, spot_id)
        customer = get_customer(conn, customer_id)
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active",
                f"customer {customer_id} is {customer['status']}",
            )
        if spot["status"] != "available":
            raise StateError(
                "tender_spot_not_available",
                f"tender spot {spot['code']} is {spot['status']}",
            )
        if length_cm > as_int(spot["max_length_cm"]):
            raise ValidationError(
                "tender_too_long",
                f"tender is {length_cm}cm; spot {spot['code']} "
                f"takes at most {spot['max_length_cm']}cm",
            )
        clash = conn.execute(
            "SELECT id FROM tender_assignments WHERE spot_id = ? "
            "AND status = 'active' AND starts_on < ? AND ? < ends_on",
            (spot_id, end.isoformat(), start.isoformat()),
        ).fetchone()
        if clash:
            raise ConflictError(
                "tender_spot_occupied",
                f"tender spot {spot['code']} is already assigned in that window",
            )
        held = int(
            conn.execute(
                "SELECT COUNT(*) FROM tender_assignments WHERE customer_id = ? "
                "AND status = 'active' AND starts_on < ? AND ? < ends_on",
                (customer_id, end.isoformat(), start.isoformat()),
            ).fetchone()[0]
        )
        if held >= MAX_ACTIVE_TENDERS_PER_CUSTOMER:
            raise ConflictError(
                "customer_tender_limit",
                f"customer {customer_id} already holds {held} tenders in that window; "
                f"the limit is {MAX_ACTIVE_TENDERS_PER_CUSTOMER}",
            )
        cur = conn.execute(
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
                as_int(spot["monthly_cents"]),
                utc_now(),
            ),
        )
        assignment_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "assign",
            "tender_assignment",
            assignment_id,
            f"spot {spot['code']} {clean_name} {starts_on}..{ends_on}",
        )
    return get_assignment(conn, assignment_id)


def get_assignment(conn: sqlite3.Connection, assignment_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT a.*, s.code AS spot_code, c.name AS customer_name "
        "FROM tender_assignments a "
        "JOIN tender_spots s ON s.id = a.spot_id "
        "JOIN customers c ON c.id = a.customer_id WHERE a.id = ?",
        require_positive(assignment_id, "assignment_id"),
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
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", ASSIGNMENT_STATUSES)
    rows = conn.execute(
        "SELECT a.*, s.code AS spot_code, c.name AS customer_name "
        "FROM tender_assignments a "
        "JOIN tender_spots s ON s.id = a.spot_id "
        "JOIN customers c ON c.id = a.customer_id "
        "WHERE (? = 0 OR a.spot_id = ?) AND (? = 0 OR a.customer_id = ?) "
        "AND (? = '' OR a.status = ?) ORDER BY a.starts_on, a.id LIMIT ?",
        (spot_id, spot_id, customer_id, customer_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def _transition_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int, target: str
) -> dict[str, object]:
    with write_transaction(conn):
        current = get_assignment(conn, assignment_id)
        if current["status"] != "active":
            raise StateError(
                "invalid_assignment_transition",
                f"assignment {assignment_id} is {current['status']}; "
                f"only active assignments can become {target}",
            )
        conn.execute(
            "UPDATE tender_assignments SET status = ? WHERE id = ?", (target, assignment_id)
        )
        audit(conn, actor, target, "tender_assignment", assignment_id)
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
    require_positive(months, "months")
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        assignment = get_assignment(conn, assignment_id)
        if assignment["status"] == "cancelled":
            raise StateError("assignment_cancelled", f"assignment {assignment_id} is cancelled")
        start = parse_date(str(assignment["starts_on"]), "starts_on")
        end = parse_date(str(assignment["ends_on"]), "ends_on")
        already = as_int(assignment["invoiced_months"])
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
            customer_id=as_int(assignment["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"tender spot {assignment['spot_code']} "
                    f"({assignment['tender_name']}) "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    as_int(assignment["monthly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE tender_assignments SET invoiced_months = ? WHERE id = ?",
            (already + months, assignment_id),
        )
        audit(conn, actor, "invoice", "tender_assignment", assignment_id, f"{months} month(s)")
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
