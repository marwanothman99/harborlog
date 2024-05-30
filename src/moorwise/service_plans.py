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

from moorwise import billing, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_vessel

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
    clean_name = validate.require_text(name, "name")
    validate.require_positive(interval_days, "interval_days")
    validate.require_non_negative(price_cents, "price_cents")
    start = validate.parse_date(starts_on, "starts_on")
    next_due = start + timedelta(days=interval_days)
    with store.write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        plan_id = store.insert_row(
            conn,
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
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "service_plan", plan_id, clean_name)
    return get_plan(conn, plan_id)


def get_plan(conn: sqlite3.Connection, plan_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _PLAN_SELECT + " WHERE p.id = ?", plan_id, "plan_id", "plan")


def list_plans(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", PLAN_STATUSES))
    return store.fetch_all(
        conn,
        _PLAN_SELECT + " WHERE (? = 0 OR p.vessel_id = ?) AND (? = '' OR p.status = ?) "
        "ORDER BY p.next_due_on, p.id LIMIT ?",
        (vessel_id, vessel_id, status, status, limit),
    )


def _transition_plan(
    conn: sqlite3.Connection, actor: str, plan_id: int, target: str
) -> dict[str, object]:
    allowed = {
        "paused": ("active",),
        "active": ("paused",),
        "cancelled": ("active", "paused"),
    }[target]
    with store.write_transaction(conn):
        plan = get_plan(conn, plan_id)
        store.require_state(plan, allowed, "invalid_plan_transition", "plan", plan_id, target)
        conn.execute("UPDATE plans SET status = ? WHERE id = ?", (target, plan_id))
        store.audit(conn, actor, target, "service_plan", plan_id)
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
    validate.require_actor(actor)
    horizon = validate.parse_date(horizon_date, "horizon_date")
    created_ids: list[int] = []
    with store.write_transaction(conn):
        plans = store.fetch_all(
            conn,
            "SELECT id, interval_days, next_due_on FROM plans "
            "WHERE status = 'active' AND next_due_on <= ? ORDER BY id",
            (horizon.isoformat(),),
        )
        # Count first so an over-large horizon writes nothing at all.
        total = 0
        for plan in plans:
            first_due = validate.parse_date(str(plan["next_due_on"]), "next_due_on")
            total += (horizon - first_due).days // store.as_int(plan["interval_days"]) + 1
        if total > MAX_VISITS_PER_RUN:
            raise ValidationError(
                "horizon_too_far",
                f"horizon {horizon_date} would create {total} visits; "
                f"the limit per run is {MAX_VISITS_PER_RUN}",
            )
        for plan in plans:
            plan_id = store.as_int(plan["id"])
            interval = store.as_int(plan["interval_days"])
            due = validate.parse_date(str(plan["next_due_on"]), "next_due_on")
            made = 0
            while due <= horizon:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO plan_visits "
                    "(plan_id, due_on, status, created_at) "
                    "VALUES (?, ?, 'scheduled', ?)",
                    (plan_id, due.isoformat(), store.utc_now()),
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
                store.audit(
                    conn,
                    actor,
                    "generate",
                    "service_plan",
                    plan_id,
                    f"{made} visits to {horizon_date}",
                )
    return [get_visit(conn, visit_id) for visit_id in created_ids]


def get_visit(conn: sqlite3.Connection, visit_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _VISIT_SELECT + " WHERE pv.id = ?", visit_id, "visit_id", "plan_visit"
    )


def list_visits(
    conn: sqlite3.Connection,
    *,
    plan_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", VISIT_STATUSES))
    return store.fetch_all(
        conn,
        _VISIT_SELECT + " WHERE (? = 0 OR pv.plan_id = ?) AND (? = '' OR pv.status = ?) "
        "ORDER BY pv.due_on, pv.id LIMIT ?",
        (plan_id, plan_id, status, status, limit),
    )


def complete_visit(
    conn: sqlite3.Connection, actor: str, visit_id: int, completed_on: str
) -> dict[str, object]:
    done_on = validate.parse_date(completed_on, "completed_on")
    with store.write_transaction(conn):
        visit = get_visit(conn, visit_id)
        store.require_state(visit, "scheduled", "invalid_visit_transition", "visit", visit_id)
        conn.execute(
            "UPDATE plan_visits SET status = 'done', completed_on = ? WHERE id = ?",
            (done_on.isoformat(), visit_id),
        )
        store.audit(conn, actor, "done", "plan_visit", visit_id, done_on.isoformat())
    return get_visit(conn, visit_id)


def skip_visit(conn: sqlite3.Connection, actor: str, visit_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        visit = get_visit(conn, visit_id)
        store.require_state(visit, "scheduled", "invalid_visit_transition", "visit", visit_id)
        store.set_status(
            conn, actor, "plan_visits", visit_id, "skipped", action="skipped", detail=""
        )
    return get_visit(conn, visit_id)


def invoice_visit(
    conn: sqlite3.Connection, actor: str, *, visit_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed visit once, at the plan's price, to the owner."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        visit = get_visit(conn, visit_id)
        store.require_state(visit, "done", "visit_not_done", "visit", visit_id)
        store.require_not_invoiced(visit, "visit_already_invoiced", "visit", visit_id)
        price = store.as_int(visit["price_cents"])
        if price == 0:
            raise StateError("no_visit_fee", f"plan for visit {visit_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(visit["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{visit['plan_name']} service visit {visit['due_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE plan_visits SET invoiced_invoice_id = ? WHERE id = ?",
            (invoice_id, visit_id),
        )
        store.audit(conn, actor, "invoice", "plan_visit", visit_id, f"invoice {invoice_id}")
    return get_visit(conn, visit_id)


def due_visits(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Scheduled visits due on or before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT pv.*, p.name AS plan_name, p.price_cents AS price_cents, "
        "p.vessel_id AS vessel_id, v.name AS vessel_name, "
        "CAST(julianday(?) - julianday(pv.due_on) AS INTEGER) AS days_overdue "
        "FROM plan_visits pv JOIN plans p ON p.id = pv.plan_id "
        "JOIN vessels v ON v.id = p.vessel_id "
        "WHERE pv.status = 'scheduled' AND pv.due_on <= ? "
        "ORDER BY pv.due_on, pv.id",
        (checked.isoformat(), checked.isoformat()),
    )


def service_plans_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Plan and visit counts, overdue visits, and invoiced revenue.

    Overdue means scheduled with a due date strictly before ``today``;
    a visit due today is due, not yet overdue.
    """
    checked = _require_today(today)
    plan_counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM plans GROUP BY status", PLAN_STATUSES
    )
    visit_counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM plan_visits GROUP BY status", VISIT_STATUSES
    )
    uninvoiced_where = (
        "FROM plan_visits pv JOIN plans p ON p.id = pv.plan_id "
        "WHERE pv.status = 'done' AND pv.invoiced_invoice_id IS NULL"
    )
    return {
        "plans_by_status": plan_counts,
        "active_plans": plan_counts["active"],
        "visits_by_status": visit_counts,
        "overdue_visits": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM plan_visits WHERE status = 'scheduled' AND due_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_revenue_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) "
            "FROM plan_visits pv JOIN invoice_lines il "
            "ON il.invoice_id = pv.invoiced_invoice_id",
        ),
        "uninvoiced_done_visits": store.fetch_count(conn, "SELECT COUNT(*) " + uninvoiced_where),
        "uninvoiced_done_cents": store.fetch_count(
            conn, "SELECT COALESCE(SUM(p.price_cents), 0) " + uninvoiced_where
        ),
    }
