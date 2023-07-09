"""Maintenance work orders and marina-level reports."""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.errors import NotFoundError, StateError
from moorwise.maintenance import (
    Priority,
    WorkOrderView,
    next_recurrence,
    sla_breaches,
    sort_queue,
)
from moorwise.registry import get_berth, get_vessel
from moorwise.reporting import (
    InvoiceRow,
    arrears_buckets,
    collection_rate_basis_points,
    revenue_by_month,
    top_customers,
)
from moorwise.scheduling import Booking, occupancy_basis_points
from moorwise.store import audit, row_dict, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_interval,
    require_non_negative,
    require_positive,
    require_text,
)

PRIORITIES = ("low", "normal", "high", "urgent")
WORK_ORDER_STATUSES = ("open", "in_progress", "blocked", "done", "cancelled")


def create_work_order(
    conn: sqlite3.Connection,
    actor: str,
    *,
    title: str,
    berth_id: int = 0,
    vessel_id: int = 0,
    description: str = "",
    priority: str = "normal",
    assignee: str = "",
    due_date: str = "",
    estimated_cents: int = 0,
    recurrence_days: int = 0,
) -> dict[str, object]:
    clean_title = require_text(title, "title")
    require_choice(priority, "priority", PRIORITIES)
    require_non_negative(estimated_cents, "estimated_cents")
    if recurrence_days:
        require_positive(recurrence_days, "recurrence_days")
    if due_date:
        parse_date(due_date, "due_date")
    if not berth_id and not vessel_id:
        raise StateError("work_order_needs_target", "a work order needs a berth, a vessel, or both")
    with write_transaction(conn):
        if berth_id:
            get_berth(conn, berth_id)
        if vessel_id:
            get_vessel(conn, vessel_id)
        cur = conn.execute(
            "INSERT INTO work_orders (berth_id, vessel_id, title, description, "
            "priority, status, assignee, due_date, estimated_cents, "
            "recurrence_days, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
            (
                berth_id or None,
                vessel_id or None,
                clean_title,
                description.strip(),
                priority,
                assignee.strip(),
                due_date or None,
                estimated_cents,
                recurrence_days or None,
                utc_now(),
            ),
        )
        order_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "work_order", order_id, clean_title)
    return get_work_order(conn, order_id)


def get_work_order(conn: sqlite3.Connection, order_id: int) -> dict[str, object]:
    require_positive(order_id, "work_order_id")
    row = conn.execute("SELECT * FROM work_orders WHERE id = ?", (order_id,)).fetchone()
    found = row_dict(row)
    if found is None:
        raise NotFoundError("work_order_not_found", f"work order {order_id} does not exist")
    return found


def transition_work_order(
    conn: sqlite3.Connection,
    actor: str,
    order_id: int,
    target: str,
    *,
    actual_cents: int = -1,
) -> dict[str, object]:
    require_choice(target, "status", WORK_ORDER_STATUSES)
    if actual_cents >= 0:
        require_non_negative(actual_cents, "actual_cents")
    allowed: dict[str, tuple[str, ...]] = {
        "open": ("blocked",),
        "in_progress": ("open", "blocked"),
        "blocked": ("open", "in_progress"),
        "done": ("open", "in_progress"),
        "cancelled": ("open", "in_progress", "blocked"),
    }
    with write_transaction(conn):
        current = get_work_order(conn, order_id)
        if current["status"] not in allowed[target]:
            raise StateError(
                "invalid_work_order_transition",
                f"work order {order_id} is {current['status']}; cannot become {target}",
            )
        if target == "done" and actual_cents < 0:
            raise StateError(
                "actual_cost_required",
                "closing a work order requires its actual cost in cents",
            )
        conn.execute(
            "UPDATE work_orders SET status = ?, "
            "actual_cents = CASE WHEN ? >= 0 THEN ? ELSE actual_cents END, "
            "completed_at = CASE WHEN ? = 'done' THEN ? ELSE completed_at END "
            "WHERE id = ?",
            (target, actual_cents, actual_cents, target, utc_now(), order_id),
        )
        audit(conn, actor, target, "work_order", order_id)
    return get_work_order(conn, order_id)


def work_queue(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Open work orders in urgency order (see maintenance.urgency_score)."""
    rows = conn.execute(
        "SELECT * FROM work_orders WHERE status IN ('open', 'in_progress', 'blocked')"
    ).fetchall()
    views = [
        WorkOrderView(
            order_id=int(row["id"]),
            priority=_as_priority(str(row["priority"])),
            status=str(row["status"]),
            due=parse_date(str(row["due_date"]), "due_date") if row["due_date"] else None,
            created=parse_date(str(row["created_at"])[:10], "created_at"),
            estimated_cents=int(row["estimated_cents"]),
        )
        for row in rows
    ]
    by_id = {int(row["id"]): dict(row) for row in rows}
    return [by_id[view.order_id] for view in sort_queue(views, today)]


def _as_priority(value: str) -> Priority:
    require_choice(value, "priority", PRIORITIES)
    if value == "low":
        return "low"
    if value == "high":
        return "high"
    if value == "urgent":
        return "urgent"
    return "normal"


def occupancy_report(conn: sqlite3.Connection, start: str, end: str) -> dict[str, object]:
    start_date = parse_date(start, "start")
    end_date = parse_date(end, "end")
    require_interval(start_date, end_date)
    berth_count = int(
        conn.execute("SELECT COUNT(*) FROM berths WHERE status != 'closed'").fetchone()[0]
    )
    bookings: list[Booking] = []
    for row in conn.execute(
        "SELECT id, berth_id, start_date, end_date FROM reservations "
        "WHERE status IN ('booked', 'checked_in', 'completed') "
        "AND start_date < ? AND ? < end_date",
        (end, start),
    ).fetchall():
        bookings.append(
            Booking(
                booking_id=int(row[0]),
                berth_id=int(row[1]),
                start=parse_date(str(row[2]), "start_date"),
                end=parse_date(str(row[3]), "end_date"),
            )
        )
    for row in conn.execute(
        "SELECT id, berth_id, start_date, end_date FROM contracts "
        "WHERE status = 'active' AND start_date < ? AND ? < end_date",
        (end, start),
    ).fetchall():
        bookings.append(
            Booking(
                # Contracts share the occupancy maths; offset ids so they
                # cannot collide with reservation ids in Booking.
                booking_id=1_000_000_000 + int(row[0]),
                berth_id=int(row[1]),
                start=parse_date(str(row[2]), "start_date"),
                end=parse_date(str(row[3]), "end_date"),
            )
        )
    nights = (end_date - start_date).days
    basis_points = (
        occupancy_basis_points(bookings, berth_count, start_date, end_date) if berth_count else 0
    )
    return {
        "start": start,
        "end": end,
        "berths": berth_count,
        "nights": nights,
        "occupancy_basis_points": basis_points,
        "occupancy_percent": basis_points / 100,
    }


def _invoice_rows(conn: sqlite3.Connection) -> list[InvoiceRow]:
    rows = conn.execute(
        "SELECT i.id, i.customer_id, c.name, i.issued_date, i.due_date, i.status, "
        "COALESCE((SELECT SUM(quantity * unit_cents) FROM invoice_lines "
        "WHERE invoice_id = i.id), 0), "
        "COALESCE((SELECT SUM(amount_cents) FROM payments "
        "WHERE invoice_id = i.id), 0) "
        "FROM invoices i JOIN customers c ON c.id = i.customer_id"
    ).fetchall()
    return [
        InvoiceRow(
            customer_id=int(row[1]),
            customer_name=str(row[2]),
            issued=parse_date(str(row[3] or row[4]), "issued_date"),
            due=parse_date(str(row[4]), "due_date"),
            total_cents=int(row[6]),
            paid_cents=int(row[7]),
            status=str(row[5]),
        )
        for row in rows
    ]


def arrears_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    buckets = arrears_buckets(_invoice_rows(conn), today)
    return {
        "as_of": today.isoformat(),
        "buckets_cents": buckets,
        "total_cents": sum(buckets.values()),
    }


def revenue_report(conn: sqlite3.Connection) -> dict[str, object]:
    months = revenue_by_month(_invoice_rows(conn))
    return {
        "months": [{"month": month, "paid_cents": cents} for month, cents in months],
        "total_paid_cents": sum(cents for _, cents in months),
    }


SLA_DAYS = {"urgent": 1, "high": 3, "normal": 7, "low": 14}


def _work_order_views(conn: sqlite3.Connection) -> list[WorkOrderView]:
    rows = conn.execute("SELECT * FROM work_orders").fetchall()
    return [
        WorkOrderView(
            order_id=int(row["id"]),
            priority=_as_priority(str(row["priority"])),
            status=str(row["status"]),
            due=parse_date(str(row["due_date"]), "due_date") if row["due_date"] else None,
            created=parse_date(str(row["created_at"])[:10], "created_at"),
            estimated_cents=int(row["estimated_cents"]),
        )
        for row in rows
    ]


def sla_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    breaches = sla_breaches(_work_order_views(conn), today, SLA_DAYS)
    return {
        "as_of": today.isoformat(),
        "sla_days": SLA_DAYS,
        "breaches": [
            {"work_order_id": view.order_id, "priority": view.priority} for view in breaches
        ],
    }


def recurring_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Completed recurring work whose next occurrence is due or overdue."""
    due: list[dict[str, object]] = []
    for row in conn.execute(
        "SELECT * FROM work_orders WHERE status = 'done' "
        "AND recurrence_days IS NOT NULL AND completed_at IS NOT NULL ORDER BY id"
    ).fetchall():
        completed = parse_date(str(row["completed_at"])[:10], "completed_at")
        next_due = next_recurrence(completed, int(row["recurrence_days"]))
        if next_due <= today:
            due.append(
                {
                    "work_order_id": int(row["id"]),
                    "title": row["title"],
                    "last_completed": completed.isoformat(),
                    "next_due": next_due.isoformat(),
                }
            )
    return {"as_of": today.isoformat(), "due": due}


def customers_report(conn: sqlite3.Connection, limit: int = 5) -> dict[str, object]:
    rows = _invoice_rows(conn)
    return {
        "top_customers": [
            {"customer_id": cid, "name": name, "paid_cents": paid}
            for cid, name, paid in top_customers(rows, limit)
        ],
        "collection_rate_basis_points": collection_rate_basis_points(rows),
    }
