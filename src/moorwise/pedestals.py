"""Shore-power pedestals: rated supply points assigned to vessels by the day.

A pedestal is a physical socket on a pontoon, optionally tied to the berth
it serves. Its amp rating is a hard ceiling: a vessel needing more current
than the pedestal can supply is refused at assignment time, never silently
plugged in anyway. Assignments are half-open ``[starts_on, ends_on)`` like
berth reservations, so the departure day is free for the next vessel, and
only ``active`` assignments hold the socket — ended or cancelled ones free
their window. Billing is one draft invoice per assignment, for the whole
window at the daily rate agreed when it was made.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_berth, get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_interval,
    require_non_negative,
    require_positive,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS pedestals (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    berth_id INTEGER REFERENCES berths(id),
    amps INTEGER NOT NULL CHECK (amps IN (16, 32, 63)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pedestal_assignments (
    id INTEGER PRIMARY KEY,
    pedestal_id INTEGER NOT NULL REFERENCES pedestals(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX IF NOT EXISTS pedestal_assignments_pedestal_window
    ON pedestal_assignments (pedestal_id, status, starts_on, ends_on);
"""

PEDESTAL_AMPS = (16, 32, 63)
PEDESTAL_STATUSES = ("available", "maintenance", "closed")
ASSIGNMENT_STATUSES = ("active", "ended", "cancelled")


def _require_amps(amps: int, field: str) -> int:
    if isinstance(amps, bool) or amps not in PEDESTAL_AMPS:
        allowed = ", ".join(str(rating) for rating in PEDESTAL_AMPS)
        raise ValidationError("invalid_amps", f"{field} must be one of: {allowed}")
    return amps


def create_pedestal(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    amps: int,
    berth_id: int = 0,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    _require_amps(amps, "amps")
    with write_transaction(conn):
        if berth_id:
            get_berth(conn, berth_id)
        clash = conn.execute("SELECT id FROM pedestals WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_pedestal_code", f"pedestal code {clean_code} already exists"
            )
        cur = conn.execute(
            "INSERT INTO pedestals (code, berth_id, amps, status, created_at) "
            "VALUES (?, ?, ?, 'available', ?)",
            (clean_code, berth_id or None, amps, utc_now()),
        )
        pedestal_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "pedestal", pedestal_id, f"{clean_code} {amps}A")
    return get_pedestal(conn, pedestal_id)


def get_pedestal(conn: sqlite3.Connection, pedestal_id: int) -> dict[str, object]:
    require_positive(pedestal_id, "pedestal_id")
    return fetch_one(
        conn,
        "SELECT p.*, b.code AS berth_code FROM pedestals p "
        "LEFT JOIN berths b ON b.id = p.berth_id WHERE p.id = ?",
        pedestal_id,
        "pedestal",
    )


def list_pedestals(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    amps: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", PEDESTAL_STATUSES)
    if amps:
        _require_amps(amps, "amps")
    rows = conn.execute(
        "SELECT p.*, b.code AS berth_code FROM pedestals p "
        "LEFT JOIN berths b ON b.id = p.berth_id "
        "WHERE (? = '' OR p.status = ?) AND (? = 0 OR p.amps = ?) "
        "ORDER BY p.code LIMIT ?",
        (status, status, amps, amps, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_pedestal_status(
    conn: sqlite3.Connection,
    actor: str,
    pedestal_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    require_choice(status, "status", PEDESTAL_STATUSES)
    with write_transaction(conn):
        get_pedestal(conn, pedestal_id)
        if status != "available":
            assignments = int(
                conn.execute(
                    "SELECT COUNT(*) FROM pedestal_assignments "
                    "WHERE pedestal_id = ? AND status = 'active' AND ends_on > ?",
                    (pedestal_id, (today or date.today()).isoformat()),
                ).fetchone()[0]
            )
            if assignments:
                raise StateError(
                    "pedestal_has_future_assignments",
                    f"pedestal {pedestal_id} has {assignments} " "current/future assignment(s)",
                )
        conn.execute("UPDATE pedestals SET status = ? WHERE id = ?", (status, pedestal_id))
        audit(conn, actor, "status", "pedestal", pedestal_id, status)
    return get_pedestal(conn, pedestal_id)


def assign_pedestal(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pedestal_id: int,
    vessel_id: int,
    vessel_amps: int,
    starts_on: str,
    ends_on: str,
    daily_cents: int,
) -> dict[str, object]:
    start = parse_date(starts_on, "starts_on")
    end = parse_date(ends_on, "ends_on")
    require_interval(start, end, start_field="starts_on")
    require_positive(vessel_amps, "vessel_amps")
    require_non_negative(daily_cents, "daily_cents")
    with write_transaction(conn):
        pedestal = get_pedestal(conn, pedestal_id)
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError("vessel_not_active", f"vessel {vessel_id} is {vessel['status']}")
        if pedestal["status"] != "available":
            raise StateError(
                "pedestal_not_available",
                f"pedestal {pedestal['code']} is {pedestal['status']}",
            )
        if vessel_amps > as_int(pedestal["amps"]):
            raise ValidationError(
                "insufficient_amps",
                f"vessel needs {vessel_amps}A; pedestal {pedestal['code']} "
                f"supplies {pedestal['amps']}A",
            )
        clash = conn.execute(
            "SELECT id FROM pedestal_assignments WHERE pedestal_id = ? "
            "AND status = 'active' AND starts_on < ? AND ? < ends_on LIMIT 1",
            (pedestal_id, end.isoformat(), start.isoformat()),
        ).fetchone()
        if clash:
            raise ConflictError(
                "pedestal_occupied",
                f"pedestal {pedestal['code']} is already assigned for that window",
            )
        cur = conn.execute(
            "INSERT INTO pedestal_assignments (pedestal_id, vessel_id, "
            "starts_on, ends_on, daily_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                pedestal_id,
                vessel_id,
                start.isoformat(),
                end.isoformat(),
                daily_cents,
                utc_now(),
            ),
        )
        assignment_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "assign",
            "pedestal_assignment",
            assignment_id,
            f"pedestal {pedestal['code']} {starts_on}..{ends_on} " f"at {daily_cents} cents/day",
        )
    return get_assignment(conn, assignment_id)


def get_assignment(conn: sqlite3.Connection, assignment_id: int) -> dict[str, object]:
    require_positive(assignment_id, "assignment_id")
    return fetch_one(
        conn,
        "SELECT a.*, p.code AS pedestal_code, p.amps AS amps, "
        "v.name AS vessel_name, v.customer_id AS customer_id "
        "FROM pedestal_assignments a "
        "JOIN pedestals p ON p.id = a.pedestal_id "
        "JOIN vessels v ON v.id = a.vessel_id WHERE a.id = ?",
        assignment_id,
        "pedestal_assignment",
    )


def list_assignments(
    conn: sqlite3.Connection,
    *,
    pedestal_id: int = 0,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", ASSIGNMENT_STATUSES)
    rows = conn.execute(
        "SELECT a.*, p.code AS pedestal_code, p.amps AS amps, "
        "v.name AS vessel_name "
        "FROM pedestal_assignments a "
        "JOIN pedestals p ON p.id = a.pedestal_id "
        "JOIN vessels v ON v.id = a.vessel_id "
        "WHERE (? = 0 OR a.pedestal_id = ?) AND (? = 0 OR a.vessel_id = ?) "
        "AND (? = '' OR a.status = ?) ORDER BY a.starts_on, a.id LIMIT ?",
        (pedestal_id, pedestal_id, vessel_id, vessel_id, status, status, limit),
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
                f"pedestal assignment {assignment_id} is {current['status']}; "
                f"cannot become {target}",
            )
        conn.execute(
            "UPDATE pedestal_assignments SET status = ? WHERE id = ?",
            (target, assignment_id),
        )
        audit(conn, actor, target, "pedestal_assignment", assignment_id)
    return get_assignment(conn, assignment_id)


def end_assignment(conn: sqlite3.Connection, actor: str, assignment_id: int) -> dict[str, object]:
    return _transition_assignment(conn, actor, assignment_id, "ended")


def cancel_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int
) -> dict[str, object]:
    return _transition_assignment(conn, actor, assignment_id, "cancelled")


def invoice_assignment(
    conn: sqlite3.Connection, actor: str, *, assignment_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for the whole window, exactly once; cancelled never bills."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        assignment = get_assignment(conn, assignment_id)
        if assignment["status"] == "cancelled":
            raise StateError(
                "assignment_cancelled",
                f"pedestal assignment {assignment_id} was cancelled; "
                "there is nothing to invoice",
            )
        if assignment["invoiced_invoice_id"] is not None:
            raise StateError(
                "assignment_already_invoiced",
                f"pedestal assignment {assignment_id} was already invoiced "
                f"as invoice {assignment['invoiced_invoice_id']}",
            )
        days = (
            date.fromisoformat(str(assignment["ends_on"]))
            - date.fromisoformat(str(assignment["starts_on"]))
        ).days
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(assignment["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Shore power {assignment['pedestal_code']} "
                    f"({assignment['amps']}A) {assignment['starts_on']}"
                    f"..{assignment['ends_on']}",
                    days,
                    as_int(assignment["daily_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE pedestal_assignments SET invoiced_invoice_id = ? WHERE id = ?",
            (as_int(invoice["id"]), assignment_id),
        )
        audit(conn, actor, "invoice", "pedestal_assignment", assignment_id)
    return invoice


def pedestals_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Utilisation today per amp rating, plus invoiced shore-power revenue."""
    by_amps: list[dict[str, object]] = []
    for amps in PEDESTAL_AMPS:
        counts = conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN p.status != 'available' THEN 1 ELSE 0 END) "
            "AS out_of_service, "
            "COUNT(DISTINCT CASE WHEN a.id IS NOT NULL THEN p.id END) AS in_use "
            "FROM pedestals p LEFT JOIN pedestal_assignments a "
            "ON a.pedestal_id = p.id AND a.status = 'active' "
            "AND a.starts_on <= ? AND ? < a.ends_on WHERE p.amps = ?",
            (today.isoformat(), today.isoformat(), amps),
        ).fetchone()
        total = int(counts[0])
        out_of_service = int(counts[1] or 0)
        in_use = int(counts[2])
        revenue = int(
            conn.execute(
                "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) "
                "FROM pedestal_assignments a "
                "JOIN pedestals p ON p.id = a.pedestal_id "
                "JOIN invoice_lines l ON l.invoice_id = a.invoiced_invoice_id "
                "WHERE p.amps = ?",
                (amps,),
            ).fetchone()[0]
        )
        by_amps.append(
            {
                "amps": amps,
                "pedestals": total,
                "in_use_today": in_use,
                "free_today": total - out_of_service - in_use,
                "out_of_service": out_of_service,
                "utilisation_basis_points": in_use * 10_000 // total if total else 0,
                "invoiced_revenue_cents": revenue,
            }
        )
    return {
        "as_of": today.isoformat(),
        "by_amps": by_amps,
        "pedestals_total": sum(as_int(row["pedestals"]) for row in by_amps),
        "in_use_today": sum(as_int(row["in_use_today"]) for row in by_amps),
        "invoiced_revenue_cents": sum(as_int(row["invoiced_revenue_cents"]) for row in by_amps),
    }
