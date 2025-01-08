"""Upholstery workshop jobs: cushions, covers, and cabin trim.

A job arrives with the item and the fabric chosen for it, is quoted up
front, and is marked ready with the final price actually charged; the
quote is never overwritten, so estimate-versus-bill drift stays visible
in the report. Ready and collected jobs can be invoiced once, at the
final price. A job still on the bench (received or in progress) past
its promised date is overdue; a ready job waiting for collection is
the customer's delay, not the workshop's.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError, ValidationError

JOB_STATUSES = ("received", "in_progress", "ready", "collected", "cancelled")

_JOB_SELECT = (
    "SELECT j.*, c.name AS customer_name, v.name AS vessel_name "
    "FROM upholstery_jobs j JOIN customers c ON c.id = j.customer_id "
    "LEFT JOIN vessels v ON v.id = j.vessel_id"
)


def create_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    vessel_id: int = 0,
    item: str,
    fabric: str,
    received_on: str,
    promised_on: str = "",
    quote_cents: int,
) -> dict[str, object]:
    """Receive an item for upholstery work at a quoted price.

    The vessel, when named, must belong to the customer: cushions booked
    against someone else's boat would bill and report against the wrong
    owner. The promised date may equal the received date (same-day
    turnaround) but never precede it.
    """
    item_text = validate.require_text(item, "item", max_length=200)
    fabric_text = validate.require_text(fabric, "fabric", max_length=100)
    received = validate.parse_date(received_on, "received_on")
    promised = validate.parse_date(promised_on, "promised_on") if promised_on else None
    if promised is not None and promised < received:
        raise ValidationError(
            "promised_before_received",
            f"promised_on {promised.isoformat()} is before received_on {received.isoformat()}",
        )
    jobs_common.require_cents(quote_cents, "quote_cents")
    with store.write_transaction(conn):
        jobs_common.require_customer_and_optional_vessel(conn, customer_id, vessel_id)
        job_id = store.insert_row(
            conn,
            "INSERT INTO upholstery_jobs (customer_id, vessel_id, item, fabric, "
            "received_on, promised_on, status, quote_cents, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'received', ?, ?)",
            (
                customer_id,
                vessel_id or None,
                item_text,
                fabric_text,
                received.isoformat(),
                promised.isoformat() if promised is not None else None,
                quote_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "create",
            "upholstery_job",
            job_id,
            f"{item_text} in {fabric_text} received {received.isoformat()} "
            f"quote {quote_cents} cents",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "upholstery_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    return jobs_common.list_filtered(
        conn,
        _JOB_SELECT,
        [("j.customer_id", customer_id), ("j.status", status)],
        "j.received_on, j.id",
        limit,
    )


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return jobs_common.transition(
        conn,
        actor,
        "upholstery_jobs",
        "upholstery_job",
        job_id,
        get_job,
        ("received",),
        "in_progress",
        "start",
    )


def complete_job(
    conn: sqlite3.Connection, actor: str, job_id: int, *, final_cents: int
) -> dict[str, object]:
    """Mark a job ready, fixing the final price charged for the work."""
    jobs_common.require_cents(final_cents, "final_cents")
    return jobs_common.transition(
        conn,
        actor,
        "upholstery_jobs",
        "upholstery_job",
        job_id,
        get_job,
        ("in_progress",),
        "ready",
        "ready",
        detail=lambda job: f"final {final_cents} cents (quote {job['quote_cents']} cents)",
        extra={"final_cents": final_cents},
    )


def collect_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return jobs_common.transition(
        conn,
        actor,
        "upholstery_jobs",
        "upholstery_job",
        job_id,
        get_job,
        ("ready",),
        "collected",
        "collect",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel before the work is done; a ready item must be collected."""
    return jobs_common.transition(
        conn,
        actor,
        "upholstery_jobs",
        "upholstery_job",
        job_id,
        get_job,
        ("received", "in_progress"),
        "cancelled",
        "cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a ready or collected job once, at its final price."""
    with jobs_common.invoicing(
        conn,
        "upholstery_job",
        job_id,
        get_job,
        due_date,
        ("ready", "collected"),
        "upholstery_job_not_ready",
        label="upholstery job",
    ) as job:
        final = store.as_int(job["final_cents"])
        if final == 0:
            raise StateError("no_upholstery_fee", f"upholstery job {job_id} has a zero final price")
        vessel = f" {job['vessel_name']}" if job["vessel_name"] else ""
        jobs_common.link_invoice(
            conn,
            actor,
            "upholstery_jobs",
            "upholstery_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [
                (
                    f"Upholstery {job['item']} in {job['fabric']}{vessel} "
                    f"received {job['received_on']}",
                    1,
                    final,
                )
            ],
        )
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Bench jobs promised strictly before ``today``, oldest promise first."""
    return jobs_common.overdue_records(
        conn,
        _JOB_SELECT,
        jobs_common.require_today(today),
        "j.status IN ('received', 'in_progress') AND j.promised_on IS NOT NULL",
        "j.promised_on",
        "j.promised_on, j.id",
    )


def upholstery_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Job counts, overdue bench work, and quoted versus billed money.

    Open quote value covers jobs still on the bench. Uninvoiced final
    value covers ready and collected jobs not yet billed, so finished
    work cannot quietly sit unbilled. The quote-to-final variance sums
    final minus quote over finished jobs: positive means the workshop
    systematically bills above its quotes. Invoiced revenue is summed
    from the invoice lines jobs link to, as billed rather than quoted.
    """
    checked = jobs_common.require_today(today)
    counts = jobs_common.status_counts(conn, "upholstery_jobs", JOB_STATUSES)
    uninvoiced_where = "WHERE status IN ('ready', 'collected') AND invoice_id IS NULL"
    return {
        "jobs_by_status": counts,
        "overdue_jobs": jobs_common.overdue_count(
            conn,
            "upholstery_jobs",
            checked,
            status_clause="status IN ('received', 'in_progress') AND promised_on IS NOT NULL",
            date_column="promised_on",
        ),
        "open_quote_cents": jobs_common.aggregate(
            conn,
            "upholstery_jobs",
            "COALESCE(SUM(quote_cents), 0)",
            "WHERE status IN ('received', 'in_progress')",
        ),
        "uninvoiced_ready_jobs": jobs_common.aggregate(
            conn, "upholstery_jobs", "COUNT(*)", uninvoiced_where
        ),
        "uninvoiced_ready_cents": jobs_common.aggregate(
            conn, "upholstery_jobs", "COALESCE(SUM(final_cents), 0)", uninvoiced_where
        ),
        "quote_to_final_variance_cents": jobs_common.aggregate(
            conn,
            "upholstery_jobs",
            "COALESCE(SUM(final_cents - quote_cents), 0)",
            "WHERE status IN ('ready', 'collected')",
        ),
        "invoiced_jobs": jobs_common.invoiced_count(conn, "upholstery_jobs"),
        "invoiced_revenue_cents": jobs_common.invoiced_revenue(conn, "upholstery_jobs"),
    }
