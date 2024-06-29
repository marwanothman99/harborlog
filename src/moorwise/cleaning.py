"""Recurring and one-off boat cleaning.

A cleaning plan's first job falls on ``starts_on`` and then every
``frequency_days`` after it. Generation derives that schedule from the
plan row itself and relies on a partial unique index over
``(plan_id, scheduled_on)``, so rerunning generation to the same or an
earlier horizon creates nothing and a skipped or cancelled job is never
resurrected. Paused and cancelled plans generate nothing; resuming a
plan backfills any schedule dates that fell during the pause, because
the schedule is anchored to ``starts_on``, not to generation history.
Each job snapshots its price, so repricing a plan never rewrites work
already scheduled. A job is invoiced once, only after completion, to
the vessel's owner.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise import billing, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cleaning_plans (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    frequency_days INTEGER NOT NULL CHECK (frequency_days > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'paused', 'cancelled')),
    starts_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cleaning_jobs (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER REFERENCES cleaning_plans(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'skipped', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS cleaning_jobs_plan_date
    ON cleaning_jobs (plan_id, scheduled_on) WHERE plan_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS cleaning_jobs_vessel_date
    ON cleaning_jobs (vessel_id, status, scheduled_on);
CREATE INDEX IF NOT EXISTS cleaning_plans_vessel_status
    ON cleaning_plans (vessel_id, status);
"""

PLAN_STATUSES = ("active", "paused", "cancelled")
JOB_STATUSES = ("scheduled", "done", "skipped", "cancelled")
# One generation run creates at most this many jobs; a horizon that
# would create more is refused whole rather than silently truncated.
MAX_JOBS_PER_RUN = 1000

_PLAN_SELECT = (
    "SELECT p.*, v.name AS vessel_name, v.customer_id AS customer_id "
    "FROM cleaning_plans p JOIN vessels v ON v.id = p.vessel_id"
)
_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, v.customer_id AS customer_id "
    "FROM cleaning_jobs j JOIN vessels v ON v.id = j.vessel_id"
)


def _require_today(today: date) -> date:
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def _require_active_vessel(conn: sqlite3.Connection, vessel_id: int) -> dict[str, object]:
    vessel = get_vessel(conn, vessel_id)
    store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
    return vessel


def create_plan(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    frequency_days: int,
    price_cents: int,
    starts_on: str,
) -> dict[str, object]:
    validate.require_positive(frequency_days, "frequency_days")
    validate.require_non_negative(price_cents, "price_cents")
    start = validate.parse_date(starts_on, "starts_on")
    with store.write_transaction(conn):
        _require_active_vessel(conn, vessel_id)
        plan_id = store.insert_row(
            conn,
            "INSERT INTO cleaning_plans (vessel_id, frequency_days, price_cents, "
            "status, starts_on, created_at) VALUES (?, ?, ?, 'active', ?, ?)",
            (vessel_id, frequency_days, price_cents, start.isoformat(), store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "cleaning_plan",
            plan_id,
            f"every {frequency_days} days from {start.isoformat()}",
        )
    return get_plan(conn, plan_id)


def get_plan(conn: sqlite3.Connection, plan_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _PLAN_SELECT + " WHERE p.id = ?", plan_id, "plan_id", "cleaning_plan"
    )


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
        "ORDER BY p.starts_on, p.id LIMIT ?",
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
        store.require_state(
            plan, allowed, "invalid_cleaning_plan_transition", "cleaning_plan", plan_id, target
        )
        conn.execute("UPDATE cleaning_plans SET status = ? WHERE id = ?", (target, plan_id))
        store.audit(conn, actor, target, "cleaning_plan", plan_id)
    return get_plan(conn, plan_id)


def pause_plan(conn: sqlite3.Connection, actor: str, plan_id: int) -> dict[str, object]:
    return _transition_plan(conn, actor, plan_id, "paused")


def resume_plan(conn: sqlite3.Connection, actor: str, plan_id: int) -> dict[str, object]:
    return _transition_plan(conn, actor, plan_id, "active")


def cancel_plan(conn: sqlite3.Connection, actor: str, plan_id: int) -> dict[str, object]:
    return _transition_plan(conn, actor, plan_id, "cancelled")


def generate_jobs(
    conn: sqlite3.Connection, actor: str, horizon_date: str
) -> list[dict[str, object]]:
    """Create scheduled jobs for active plans up to ``horizon_date``.

    Schedule dates are ``starts_on`` plus whole multiples of
    ``frequency_days``. Dates that already have a job (in any status)
    are left alone, so generation is idempotent. The whole run is one
    transaction and is refused if it would create more than
    ``MAX_JOBS_PER_RUN`` jobs.
    """
    validate.require_actor(actor)
    horizon = validate.parse_date(horizon_date, "horizon_date")
    created_ids: list[int] = []
    with store.write_transaction(conn):
        plans = store.fetch_all(
            conn,
            "SELECT id, vessel_id, frequency_days, price_cents, starts_on "
            "FROM cleaning_plans WHERE status = 'active' AND starts_on <= ? ORDER BY id",
            (horizon.isoformat(),),
        )
        # Count first so an over-large horizon writes nothing at all.
        schedules: list[tuple[dict[str, object], list[date]]] = []
        total = 0
        for plan in plans:
            start = validate.parse_date(str(plan["starts_on"]), "starts_on")
            frequency = store.as_int(plan["frequency_days"])
            count = (horizon - start).days // frequency + 1
            existing = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM cleaning_jobs WHERE plan_id = ? AND scheduled_on <= ?",
                (store.as_int(plan["id"]), horizon.isoformat()),
            )
            dates = [start + timedelta(days=frequency * step) for step in range(count)]
            schedules.append((plan, dates))
            total += count - existing
        if total > MAX_JOBS_PER_RUN:
            raise ValidationError(
                "horizon_too_far",
                f"horizon {horizon_date} would create {total} jobs; "
                f"the limit per run is {MAX_JOBS_PER_RUN}",
            )
        for plan, dates in schedules:
            plan_id = store.as_int(plan["id"])
            made = 0
            for scheduled in dates:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO cleaning_jobs "
                    "(plan_id, vessel_id, scheduled_on, status, price_cents, created_at) "
                    "VALUES (?, ?, ?, 'scheduled', ?, ?)",
                    (
                        plan_id,
                        store.as_int(plan["vessel_id"]),
                        scheduled.isoformat(),
                        store.as_int(plan["price_cents"]),
                        store.utc_now(),
                    ),
                )
                if cur.rowcount:
                    created_ids.append(int(cur.lastrowid or 0))
                    made += 1
            if made:
                store.audit(
                    conn,
                    actor,
                    "generate",
                    "cleaning_plan",
                    plan_id,
                    f"{made} jobs to {horizon_date}",
                )
    return [get_job(conn, job_id) for job_id in created_ids]


def create_one_off_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    scheduled_on: str,
    price_cents: int,
) -> dict[str, object]:
    """Book a single cleaning outside any plan, at its own price."""
    validate.require_non_negative(price_cents, "price_cents")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        _require_active_vessel(conn, vessel_id)
        job_id = store.insert_row(
            conn,
            "INSERT INTO cleaning_jobs "
            "(plan_id, vessel_id, scheduled_on, status, price_cents, created_at) "
            "VALUES (NULL, ?, ?, 'scheduled', ?, ?)",
            (vessel_id, scheduled.isoformat(), price_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "cleaning_job", job_id, scheduled.isoformat())
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "cleaning_job"
    )


def list_jobs(
    conn: sqlite3.Connection,
    *,
    plan_id: int = 0,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.plan_id = ?) AND (? = 0 OR j.vessel_id = ?) "
        "AND (? = '' OR j.status = ?) ORDER BY j.scheduled_on, j.id LIMIT ?",
        (plan_id, plan_id, vessel_id, vessel_id, status, status, limit),
    )


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "scheduled", "invalid_cleaning_job_transition", "cleaning_job", job_id, target
        )
        conn.execute("UPDATE cleaning_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, target, "cleaning_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return _transition_job(conn, actor, job_id, "done")


def skip_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return _transition_job(conn, actor, job_id, "skipped")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return _transition_job(conn, actor, job_id, "cancelled")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its snapshot price, to the owner."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "cleaning_job_not_done", "cleaning_job", job_id)
        store.require_not_invoiced(job, "cleaning_job_already_invoiced", "cleaning_job", job_id)
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_cleaning_fee", f"cleaning job {job_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[(f"Boat cleaning {job['vessel_name']} {job['scheduled_on']}", 1, price)],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE cleaning_jobs SET invoiced_invoice_id = ? WHERE id = ?",
            (invoice_id, job_id),
        )
        store.audit(conn, actor, "invoice", "cleaning_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, v.customer_id AS customer_id, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM cleaning_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
    )


def cleaning_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Plan and job counts, overdue jobs, and invoiced revenue.

    Overdue means scheduled with a date strictly before ``today``; a
    job due today is due, not yet overdue. Revenue is summed from the
    invoice lines jobs link to, so a voided or repriced invoice is
    reflected as billed rather than as originally quoted.
    """
    checked = _require_today(today)
    plan_counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM cleaning_plans GROUP BY status", PLAN_STATUSES
    )
    job_counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM cleaning_jobs GROUP BY status", JOB_STATUSES
    )
    uninvoiced_where = "FROM cleaning_jobs WHERE status = 'done' AND invoiced_invoice_id IS NULL"
    return {
        "plans_by_status": plan_counts,
        "active_plans": plan_counts["active"],
        "jobs_by_status": job_counts,
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM cleaning_jobs " "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_jobs": store.fetch_count(
            conn, "SELECT COUNT(*) FROM cleaning_jobs WHERE invoiced_invoice_id IS NOT NULL"
        ),
        "invoiced_revenue_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) "
            "FROM cleaning_jobs j JOIN invoice_lines il "
            "ON il.invoice_id = j.invoiced_invoice_id",
        ),
        "uninvoiced_done_jobs": store.fetch_count(conn, "SELECT COUNT(*) " + uninvoiced_where),
        "uninvoiced_done_cents": store.fetch_count(
            conn, "SELECT COALESCE(SUM(price_cents), 0) " + uninvoiced_where
        ),
    }
