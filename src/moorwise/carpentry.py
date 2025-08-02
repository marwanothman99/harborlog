"""Carpentry jobs: joinery and woodwork billed as labour plus materials.

A carpentry job is booked against a vessel and the customer who will
be billed for it, and the two must agree: the vessel has to belong to
that customer at booking time, so an invoice can never land on the
wrong account because ownership moved after the job was scheduled.
Labour and materials are priced separately when the job is booked
and never repriced, because the split is what the customer queries
when the bill arrives. A job is invoiced once, only after
completion, as a draft invoice with one line per non-zero component;
a wholly free job (a goodwill repair, say) completes normally but
has nothing to invoice and is refused rather than raising a zero
invoice.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import job_bookings, jobs_common, store, validate
from moorwise.errors import StateError

JOB_STATUSES = ("scheduled", "done", "cancelled")

_JOB_SELECT = (
    "SELECT j.*, j.labour_cents + j.materials_cents AS total_cents, "
    "v.name AS vessel_name, c.name AS customer_name "
    "FROM carpentry_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _invoice_lines(
    conn: sqlite3.Connection, job_id: int, job: dict[str, object]
) -> list[tuple[str, int, int]]:
    """Labour and materials apart; a zero component gets no line.

    The invoice shows exactly what was charged for, and a job with
    neither component priced has nothing to bill.
    """
    del conn  # labour and materials ride on the job row
    labour = store.as_int(job["labour_cents"])
    materials = store.as_int(job["materials_cents"])
    if labour + materials == 0:
        raise StateError(
            "no_carpentry_charge", f"carpentry job {job_id} has no labour or materials charge"
        )
    lines = []
    if labour > 0:
        lines.append((f"Carpentry labour {job['vessel_name']} {job['scheduled_on']}", 1, labour))
    if materials > 0:
        lines.append(
            (f"Carpentry materials {job['vessel_name']} {job['scheduled_on']}", 1, materials)
        )
    return lines


_JOBS = job_bookings.JobBookings(
    "carpentry_jobs",
    "carpentry_job",
    _JOB_SELECT,
    invoice_lines=_invoice_lines,
)


def schedule_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    description: str,
    scheduled_on: str,
    labour_cents: int,
    materials_cents: int = 0,
) -> dict[str, object]:
    """Book carpentry for an active vessel owned by an active customer."""
    cleaned = validate.require_text(description, "description")
    validate.require_non_negative(labour_cents, "labour_cents")
    validate.require_non_negative(materials_cents, "materials_cents")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
        job_id = store.insert_row(
            conn,
            "INSERT INTO carpentry_jobs (vessel_id, customer_id, description, "
            "scheduled_on, status, labour_cents, materials_cents, invoice_id, "
            "created_at) VALUES (?, ?, ?, ?, 'scheduled', ?, ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                cleaned,
                scheduled.isoformat(),
                labour_cents,
                materials_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "carpentry_job",
            job_id,
            f"{vessel['name']} {scheduled.isoformat()} {cleaned}",
        )
    return get_job(conn, job_id)


get_job = _JOBS.get_job


list_jobs = _JOBS.list_jobs


complete_job = _JOBS.complete_job


cancel_job = _JOBS.cancel_job


invoice_job = _JOBS.invoice_job


overdue_jobs = _JOBS.overdue_jobs


def carpentry_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, pipeline, and billed versus unbilled work.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced and pipeline figures use
    the booked labour and materials split.
    """
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "carpentry_jobs", JOB_STATUSES)
    # An aggregate without GROUP BY always returns exactly one row.
    totals = store.fetch_all(
        conn,
        "SELECT "
        "COALESCE(SUM(CASE WHEN status = 'scheduled' "
        "THEN labour_cents + materials_cents ELSE 0 END), 0) AS pipeline_cents, "
        "COALESCE(SUM(invoice_id IS NOT NULL), 0) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
        "THEN labour_cents ELSE 0 END), 0) AS uninvoiced_labour_cents, "
        "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
        "THEN materials_cents ELSE 0 END), 0) AS uninvoiced_materials_cents "
        "FROM carpentry_jobs",
    )[0]
    invoiced_revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) FROM invoice_lines il "
        "JOIN carpentry_jobs j ON j.invoice_id = il.invoice_id",
    )
    uninvoiced_labour = store.as_int(totals["uninvoiced_labour_cents"])
    uninvoiced_materials = store.as_int(totals["uninvoiced_materials_cents"])
    return {
        "jobs_by_status": jobs_by_status,
        "overdue_jobs": jobs_common.overdue_count(conn, "carpentry_jobs", checked),
        "pipeline_cents": store.as_int(totals["pipeline_cents"]),
        "invoiced_jobs": store.as_int(totals["invoiced_jobs"]),
        "invoiced_revenue_cents": invoiced_revenue,
        "uninvoiced_done_jobs": store.as_int(totals["uninvoiced_done_jobs"]),
        "uninvoiced_labour_cents": uninvoiced_labour,
        "uninvoiced_materials_cents": uninvoiced_materials,
        "uninvoiced_done_cents": uninvoiced_labour + uninvoiced_materials,
    }
