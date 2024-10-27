"""Antifouling: hull paint jobs, completion, invoicing, paint usage.

An antifouling job is booked against a vessel and the customer who
will be billed for it, and the two must agree: the vessel has to
belong to that customer at booking time, so an invoice can never
land on the wrong account because ownership moved after the job was
scheduled. Coats and paint volume are fixed when the job is
scheduled -- paint is recorded in tenths of a litre so usage stays
exact integer arithmetic -- and the price is never repriced. A job
is invoiced once, only after completion, as a single-line draft
invoice; a zero-price job completes normally but has nothing to
invoice and is refused rather than raising a zero invoice.
Cancelling frees the vessel and date for a replacement booking.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS antifouling_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    scheduled_on TEXT NOT NULL,
    coats INTEGER NOT NULL CHECK (coats > 0),
    paint_litres_x10 INTEGER NOT NULL CHECK (paint_litres_x10 > 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS antifouling_jobs_status_date
    ON antifouling_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS antifouling_jobs_vessel_date
    ON antifouling_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS antifouling_jobs_customer_status
    ON antifouling_jobs (customer_id, status);
"""

JOB_STATUSES = ("scheduled", "done", "cancelled")

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name "
    "FROM antifouling_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _require_today(today: date | None) -> date:
    if today is None:
        return date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def schedule_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    scheduled_on: str,
    coats: int,
    paint_litres_x10: int,
    price_cents: int,
) -> dict[str, object]:
    """Book an antifouling job for an active vessel owned by an active customer.

    A second still-scheduled job for the same vessel on the same day
    is a double booking and is refused; a cancelled or completed one
    does not block a replacement.
    """
    validate.require_positive(coats, "coats")
    validate.require_positive(paint_litres_x10, "paint_litres_x10")
    validate.require_non_negative(price_cents, "price_cents")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if store.as_int(vessel["customer_id"]) != customer_id:
            raise ConflictError(
                "vessel_customer_mismatch",
                f"vessel {vessel_id} belongs to customer {vessel['customer_id']}, "
                f"not customer {customer_id}",
            )
        store.require_no_clash(
            conn,
            "SELECT id FROM antifouling_jobs WHERE vessel_id = ? "
            "AND scheduled_on = ? AND status = 'scheduled'",
            (vessel_id, scheduled.isoformat()),
            "duplicate_antifouling_job",
            f"vessel {vessel_id} already has a scheduled antifouling job "
            f"on {scheduled.isoformat()} (job {{clash}})",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO antifouling_jobs (vessel_id, customer_id, scheduled_on, "
            "coats, paint_litres_x10, status, price_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                scheduled.isoformat(),
                coats,
                paint_litres_x10,
                price_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "antifouling_job",
            job_id,
            f"{vessel['name']} {scheduled.isoformat()} {coats} coats "
            f"{paint_litres_x10} paint_litres_x10",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "antifouling_job"
    )


def list_jobs(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.vessel_id = ?) AND (? = 0 OR j.customer_id = ?) "
        "AND (? = '' OR j.status = ?) "
        "ORDER BY j.scheduled_on, j.id LIMIT ?",
        (vessel_id, vessel_id, customer_id, customer_id, status, status, limit),
    )


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job,
            "scheduled",
            "invalid_antifouling_job_transition",
            "antifouling_job",
            job_id,
            target,
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE antifouling_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "antifouling_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the paint job as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its booked price, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "antifouling_job_not_done", "antifouling_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "antifouling_job_already_invoiced",
                f"antifouling_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_antifouling_fee", f"antifouling job {job_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Antifouling {job['coats']} coats "
                    f"{job['vessel_name']} {job['scheduled_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE antifouling_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id)
        )
        store.audit(conn, actor, "invoice", "antifouling_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM antifouling_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
    )


def antifouling_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, paint usage, and revenue.

    Paint actually used counts completed jobs only; scheduled paint
    is reported separately as committed stock, and cancelled jobs
    count towards neither. Average paint per coat is in hundredths
    of a litre, floored, and is ``None`` until a job completes.
    Invoiced revenue is summed from the invoice lines jobs link to;
    uninvoiced figures use booked prices.
    """
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM antifouling_jobs GROUP BY status", JOB_STATUSES
    )
    # Aggregate without GROUP BY always returns exactly one row.
    totals = store.fetch_all(
        conn,
        "SELECT "
        "COALESCE(SUM(CASE WHEN status = 'done' THEN coats ELSE 0 END), 0) AS done_coats, "
        "COALESCE(SUM(CASE WHEN status = 'done' THEN paint_litres_x10 ELSE 0 END), 0) "
        "AS paint_used_litres_x10, "
        "COALESCE(SUM(CASE WHEN status = 'scheduled' THEN paint_litres_x10 ELSE 0 END), 0) "
        "AS paint_scheduled_litres_x10, "
        "COALESCE(SUM(invoice_id IS NOT NULL), 0) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
        "THEN price_cents ELSE 0 END), 0) AS uninvoiced_done_cents "
        "FROM antifouling_jobs",
    )[0]
    done_coats = store.as_int(totals["done_coats"])
    paint_used_x10 = store.as_int(totals["paint_used_litres_x10"])
    return {
        "jobs_by_status": jobs_by_status,
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM antifouling_jobs "
            "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "done_coats": done_coats,
        "paint_used_litres_x10": paint_used_x10,
        "paint_scheduled_litres_x10": store.as_int(totals["paint_scheduled_litres_x10"]),
        # Tenths of a litre per coat, rescaled to hundredths: x10 * 10 / coats.
        "paint_per_coat_litres_x100": (paint_used_x10 * 10 // done_coats if done_coats else None),
        "invoiced_jobs": store.as_int(totals["invoiced_jobs"]),
        "invoiced_revenue_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) FROM invoice_lines il "
            "JOIN antifouling_jobs j ON j.invoice_id = il.invoice_id",
        ),
        "uninvoiced_done_jobs": store.as_int(totals["uninvoiced_done_jobs"]),
        "uninvoiced_done_cents": store.as_int(totals["uninvoiced_done_cents"]),
    }
