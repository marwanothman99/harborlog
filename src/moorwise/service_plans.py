"""Recurring maintenance service plans for vessels.

A plan bills a fixed price every ``interval_days`` from its start date:
the first visit falls due one interval after ``starts_on``, and each
generated visit advances ``next_due_on`` by one interval, so generation
is idempotent for any horizon already covered. Paused and cancelled
plans generate nothing; resuming does not backfill the paused period
beyond what the stored ``next_due_on`` already implies. A visit is
invoiced once, only after completion, at the plan's price.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise import billing
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_vessel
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
    require_actor,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    name TEXT NOT NULL,
    interval_days INTEGER NOT NULL CHECK (interval_days > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    starts_on TEXT NOT NULL,
    next_due_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'paused', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_visits (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    due_on TEXT NOT NULL,
    completed_on TEXT,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'skipped')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    UNIQUE (plan_id, due_on)
);
CREATE INDEX IF NOT EXISTS plan_visits_status_due
    ON plan_visits (status, due_on);
"""

PLAN_STATUSES = ("active", "paused", "cancelled")
VISIT_STATUSES = ("scheduled", "done", "skipped")
# One generation run creates at most this many visits; a horizon that
# would create more is refused whole rather than silently truncated.
MAX_VISITS_PER_RUN = 1000

_PLAN_SELECT = (
    "SELECT p.*, v.name AS vessel_name, v.customer_id AS customer_id "
    "FROM plans p JOIN vessels v ON v.id = p.vessel_id"
)
_VISIT_SELECT = (
    "SELECT pv.*, p.name AS plan_name, p.price_cents AS price_cents, "
    "p.vessel_id AS vessel_id, v.name AS vessel_name, "
    "v.customer_id AS customer_id "
    "FROM plan_visits pv JOIN plans p ON p.id = pv.plan_id "
    "JOIN vessels v ON v.id = p.vessel_id"
)


def _require_today(today: date) -> date:
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def create_plan(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    name: str,
    interval_days: int,
    price_cents: int,
    starts_on: str,
) -> dict[str, object]:
    clean_name = require_text(name, "name")
    require_positive(interval_days, "interval_days")
    require_non_negative(price_cents, "price_cents")
    start = parse_date(starts_on, "starts_on")
    next_due = start + timedelta(days=interval_days)
    with write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError(
                "vessel_not_active",
                f"vessel {vessel_id} is {vessel['status']}; plans need an active vessel",
            )
        cur = conn.execute(
            "INSERT INTO plans (vessel_id, name, interval_days, price_cents, "
            "starts_on, next_due_on, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                vessel_id,
                clean_name,
                interval_days,
                price_cents,
                start.isoformat(),
                next_due.isoformat(),
                utc_now(),
            ),
        )
        plan_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "service_plan", plan_id, clean_name)
    return get_plan(conn, plan_id)


def get_plan(conn: sqlite3.Connection, plan_id: int) -> dict[str, object]:
    return fetch_one(
        conn, _PLAN_SELECT + " WHERE p.id = ?", require_positive(plan_id, "plan_id"), "plan"
    )


def list_plans(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", PLAN_STATUSES)
    rows = conn.execute(
        _PLAN_SELECT + " WHERE (? = 0 OR p.vessel_id = ?) AND (? = '' OR p.status = ?) "
        "ORDER BY p.next_due_on, p.id LIMIT ?",
        (vessel_id, vessel_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def _transition_plan(
    conn: sqlite3.Connection, actor: str, plan_id: int, target: str
) -> dict[str, object]:
    allowed = {
        "paused": ("active",),
        "active": ("paused",),
        "cancelled": ("active", "paused"),
    }[target]
    with write_transaction(conn):
        plan = get_plan(conn, plan_id)
        if plan["status"] not in allowed:
            raise StateError(
                "invalid_plan_transition",
                f"plan {plan_id} is {plan['status']}; cannot become {target}",
            )
        conn.execute("UPDATE plans SET status = ? WHERE id = ?", (target, plan_id))
        audit(conn, actor, target, "service_plan", plan_id)
    return get_plan(conn, plan_id)


def pause_plan(conn: sqlite3.Connection, actor: str, plan_id: int) -> dict[str, object]:
    return _transition_plan(conn, actor, plan_id, "paused")


def resume_plan(conn: sqlite3.Connection, actor: str, plan_id: int) -> dict[str, object]:
    return _transition_plan(conn, actor, plan_id, "active")


def cancel_plan(conn: sqlite3.Connection, actor: str, plan_id: int) -> dict[str, object]:
    return _transition_plan(conn, actor, plan_id, "cancelled")


def generate_visits(
    conn: sqlite3.Connection, actor: str, horizon_date: str
) -> list[dict[str, object]]:
    """Create scheduled visits for active plans due up to ``horizon_date``.

    Each plan's ``next_due_on`` advances past the horizon, so rerunning
    with the same or an earlier horizon creates nothing. The whole run
    is one transaction and is refused if it would create more than
    ``MAX_VISITS_PER_RUN`` visits.
    """
    require_actor(actor)
    horizon = parse_date(horizon_date, "horizon_date")
    created_ids: list[int] = []
    with write_transaction(conn):
        plans = rows_to_dicts(
            conn.execute(
                "SELECT id, interval_days, next_due_on FROM plans "
                "WHERE status = 'active' AND next_due_on <= ? ORDER BY id",
                (horizon.isoformat(),),
            ).fetchall()
        )
        # Count first so an over-large horizon writes nothing at all.
        total = 0
        for plan in plans:
            first_due = parse_date(str(plan["next_due_on"]), "next_due_on")
            total += (horizon - first_due).days // as_int(plan["interval_days"]) + 1
        if total > MAX_VISITS_PER_RUN:
            raise ValidationError(
                "horizon_too_far",
                f"horizon {horizon_date} would create {total} visits; "
                f"the limit per run is {MAX_VISITS_PER_RUN}",
            )
        for plan in plans:
            plan_id = as_int(plan["id"])
            interval = as_int(plan["interval_days"])
            due = parse_date(str(plan["next_due_on"]), "next_due_on")
            made = 0
            while due <= horizon:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO plan_visits "
                    "(plan_id, due_on, status, created_at) "
                    "VALUES (?, ?, 'scheduled', ?)",
                    (plan_id, due.isoformat(), utc_now()),
                )
                if cur.rowcount:
                    created_ids.append(int(cur.lastrowid or 0))
                    made += 1
                due += timedelta(days=interval)
            conn.execute(
                "UPDATE plans SET next_due_on = ? WHERE id = ?",
                (due.isoformat(), plan_id),
            )
            if made:
                audit(
                    conn,
                    actor,
                    "generate",
                    "service_plan",
                    plan_id,
                    f"{made} visits to {horizon_date}",
                )
    return [get_visit(conn, visit_id) for visit_id in created_ids]


def get_visit(conn: sqlite3.Connection, visit_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        _VISIT_SELECT + " WHERE pv.id = ?",
        require_positive(visit_id, "visit_id"),
        "plan_visit",
    )


def list_visits(
    conn: sqlite3.Connection,
    *,
    plan_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", VISIT_STATUSES)
    rows = conn.execute(
        _VISIT_SELECT + " WHERE (? = 0 OR pv.plan_id = ?) AND (? = '' OR pv.status = ?) "
        "ORDER BY pv.due_on, pv.id LIMIT ?",
        (plan_id, plan_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def complete_visit(
    conn: sqlite3.Connection, actor: str, visit_id: int, completed_on: str
) -> dict[str, object]:
    done_on = parse_date(completed_on, "completed_on")
    with write_transaction(conn):
        visit = get_visit(conn, visit_id)
        if visit["status"] != "scheduled":
            raise StateError(
                "invalid_visit_transition",
                f"visit {visit_id} is {visit['status']}; only scheduled visits complete",
            )
        conn.execute(
            "UPDATE plan_visits SET status = 'done', completed_on = ? WHERE id = ?",
            (done_on.isoformat(), visit_id),
        )
        audit(conn, actor, "done", "plan_visit", visit_id, done_on.isoformat())
    return get_visit(conn, visit_id)


def skip_visit(conn: sqlite3.Connection, actor: str, visit_id: int) -> dict[str, object]:
    with write_transaction(conn):
        visit = get_visit(conn, visit_id)
        if visit["status"] != "scheduled":
            raise StateError(
                "invalid_visit_transition",
                f"visit {visit_id} is {visit['status']}; only scheduled visits skip",
            )
        conn.execute("UPDATE plan_visits SET status = 'skipped' WHERE id = ?", (visit_id,))
        audit(conn, actor, "skipped", "plan_visit", visit_id)
    return get_visit(conn, visit_id)


def invoice_visit(
    conn: sqlite3.Connection, actor: str, *, visit_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed visit once, at the plan's price, to the owner."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        visit = get_visit(conn, visit_id)
        if visit["status"] != "done":
            raise StateError(
                "visit_not_done",
                f"visit {visit_id} is {visit['status']}; only done visits invoice",
            )
        if visit["invoiced_invoice_id"] is not None:
            raise StateError(
                "visit_already_invoiced",
                f"visit {visit_id} was invoiced on invoice " f"{visit['invoiced_invoice_id']}",
            )
        price = as_int(visit["price_cents"])
        if price == 0:
            raise StateError("no_visit_fee", f"plan for visit {visit_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=as_int(visit["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{visit['plan_name']} service visit {visit['due_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = as_int(invoice["id"])
        conn.execute(
            "UPDATE plan_visits SET invoiced_invoice_id = ? WHERE id = ?",
            (invoice_id, visit_id),
        )
        audit(conn, actor, "invoice", "plan_visit", visit_id, f"invoice {invoice_id}")
    return get_visit(conn, visit_id)


def due_visits(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Scheduled visits due on or before ``today``, oldest first."""
    checked = _require_today(today)
    rows = conn.execute(
        "SELECT pv.*, p.name AS plan_name, p.price_cents AS price_cents, "
        "p.vessel_id AS vessel_id, v.name AS vessel_name, "
        "CAST(julianday(?) - julianday(pv.due_on) AS INTEGER) AS days_overdue "
        "FROM plan_visits pv JOIN plans p ON p.id = pv.plan_id "
        "JOIN vessels v ON v.id = p.vessel_id "
        "WHERE pv.status = 'scheduled' AND pv.due_on <= ? "
        "ORDER BY pv.due_on, pv.id",
        (checked.isoformat(), checked.isoformat()),
    ).fetchall()
    return rows_to_dicts(rows)


def service_plans_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Plan and visit counts, overdue visits, and invoiced revenue.

    Overdue means scheduled with a due date strictly before ``today``;
    a visit due today is due, not yet overdue.
    """
    checked = _require_today(today)
    plan_counts = {
        str(row[0]): int(row[1])
        for row in conn.execute("SELECT status, COUNT(*) FROM plans GROUP BY status").fetchall()
    }
    visit_counts = {
        str(row[0]): int(row[1])
        for row in conn.execute(
            "SELECT status, COUNT(*) FROM plan_visits GROUP BY status"
        ).fetchall()
    }
    overdue = conn.execute(
        "SELECT COUNT(*) FROM plan_visits " "WHERE status = 'scheduled' AND due_on < ?",
        (checked.isoformat(),),
    ).fetchone()
    revenue = conn.execute(
        "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) "
        "FROM plan_visits pv JOIN invoice_lines il "
        "ON il.invoice_id = pv.invoiced_invoice_id"
    ).fetchone()
    uninvoiced = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(p.price_cents), 0) "
        "FROM plan_visits pv JOIN plans p ON p.id = pv.plan_id "
        "WHERE pv.status = 'done' AND pv.invoiced_invoice_id IS NULL"
    ).fetchone()
    return {
        "plans_by_status": {status: plan_counts.get(status, 0) for status in PLAN_STATUSES},
        "active_plans": plan_counts.get("active", 0),
        "visits_by_status": {status: visit_counts.get(status, 0) for status in VISIT_STATUSES},
        "overdue_visits": int(overdue[0]) if overdue else 0,
        "invoiced_revenue_cents": int(revenue[0]) if revenue else 0,
        "uninvoiced_done_visits": int(uninvoiced[0]) if uninvoiced else 0,
        "uninvoiced_done_cents": int(uninvoiced[1]) if uninvoiced else 0,
    }
