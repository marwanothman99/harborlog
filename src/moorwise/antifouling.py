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
from datetime import date

from moorwise import jobs_common, store, validate

JOB_STATUSES = ("scheduled", "done", "cancelled")

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name "
    "FROM antifouling_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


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
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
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
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "antifouling_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    return jobs_common.list_filtered(
        conn,
        _JOB_SELECT,
        [("j.vessel_id", vessel_id), ("j.customer_id", customer_id), ("j.status", status)],
        "j.scheduled_on, j.id",
        limit,
    )


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the paint job as done; only then can it be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "antifouling_jobs",
        "antifouling_job",
        job_id,
        get_job,
        "scheduled",
        "done",
        "complete",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    return jobs_common.transition(
        conn,
        actor,
        "antifouling_jobs",
        "antifouling_job",
        job_id,
        get_job,
        "scheduled",
        "cancelled",
        "cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its booked price, as a draft."""
    with jobs_common.invoicing(
        conn, "antifouling_job", job_id, get_job, due_date, "done", "antifouling_job_not_done"
    ) as job:
        price = jobs_common.require_charge(
            store.as_int(job["price_cents"]),
            "no_antifouling_fee",
            f"antifouling job {job_id} has a zero price",
        )
        line = f"Antifouling {job['coats']} coats {job['vessel_name']} {job['scheduled_on']}"
        jobs_common.link_invoice(
            conn,
            actor,
            "antifouling_jobs",
            "antifouling_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [(line, 1, price)],
        )
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    return jobs_common.overdue_records(
        conn,
        _JOB_SELECT,
        jobs_common.require_today(today),
        "j.status = 'scheduled'",
        "j.scheduled_on",
        "j.scheduled_on, j.id",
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
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "antifouling_jobs", JOB_STATUSES)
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
        "overdue_jobs": jobs_common.overdue_count(conn, "antifouling_jobs", checked),
        "done_coats": done_coats,
        "paint_used_litres_x10": paint_used_x10,
        "paint_scheduled_litres_x10": store.as_int(totals["paint_scheduled_litres_x10"]),
        # Tenths of a litre per coat, rescaled to hundredths: x10 * 10 / coats.
        "paint_per_coat_litres_x100": (paint_used_x10 * 10 // done_coats if done_coats else None),
        "invoiced_jobs": store.as_int(totals["invoiced_jobs"]),
        "invoiced_revenue_cents": jobs_common.invoiced_revenue(conn, "antifouling_jobs"),
        "uninvoiced_done_jobs": store.as_int(totals["uninvoiced_done_jobs"]),
        "uninvoiced_done_cents": store.as_int(totals["uninvoiced_done_cents"]),
    }
