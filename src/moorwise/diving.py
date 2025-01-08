"""Diving services: hull cleans, propeller work, anodes, inspections.

A dive job is booked against a vessel and the customer who will be
billed for it, and the two must agree: the vessel has to belong to
that customer at booking time, so an invoice can never land on the
wrong account because ownership moved after the job was scheduled.
The price is fixed when the job is scheduled and never repriced. A
job is invoiced once, only after completion, as a single-line draft
invoice; a zero-price job (a goodwill inspection, say) completes
normally but has nothing to invoice and is refused rather than
raising a zero invoice. Cancelling frees the vessel, kind, and date
for a replacement booking.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError

JOB_KINDS = ("hull_clean", "propeller", "anode", "inspection")
JOB_STATUSES = ("scheduled", "done", "cancelled")
_KIND_LABELS = {
    "hull_clean": "hull clean",
    "propeller": "propeller work",
    "anode": "anode replacement",
    "inspection": "underwater inspection",
}

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name "
    "FROM dive_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def schedule_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    kind: str,
    scheduled_on: str,
    price_cents: int,
) -> dict[str, object]:
    """Book a dive job for an active vessel owned by an active customer.

    A second still-scheduled job of the same kind for the same vessel
    on the same day is a double booking and is refused; a cancelled
    or completed one does not block a replacement.
    """
    validate.require_choice(kind, "kind", JOB_KINDS)
    validate.require_non_negative(price_cents, "price_cents")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM dive_jobs WHERE vessel_id = ? AND kind = ? "
            "AND scheduled_on = ? AND status = 'scheduled'",
            (vessel_id, kind, scheduled.isoformat()),
            "duplicate_dive_job",
            f"vessel {vessel_id} already has a scheduled {kind} dive job "
            f"on {scheduled.isoformat()} (job {{clash}})",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO dive_jobs (vessel_id, customer_id, kind, scheduled_on, "
            "status, price_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, 'scheduled', ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                kind,
                scheduled.isoformat(),
                price_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "dive_job",
            job_id,
            f"{kind} {vessel['name']} {scheduled.isoformat()}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "dive_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    customer_id: int = 0,
    kind: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (kind, "kind", JOB_KINDS),
        (status, "status", JOB_STATUSES),
    )
    return jobs_common.list_filtered(
        conn,
        _JOB_SELECT,
        [
            ("j.vessel_id", vessel_id),
            ("j.customer_id", customer_id),
            ("j.kind", kind),
            ("j.status", status),
        ],
        "j.scheduled_on, j.id",
        limit,
    )


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the dive as done; only then can it be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "dive_jobs",
        "dive_job",
        job_id,
        get_job,
        "scheduled",
        "done",
        "complete",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled dive; it is never billed and frees the slot."""
    return jobs_common.transition(
        conn,
        actor,
        "dive_jobs",
        "dive_job",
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
        conn, "dive_job", job_id, get_job, due_date, "done", "dive_job_not_done"
    ) as job:
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_dive_fee", f"dive job {job_id} has a zero price")
        jobs_common.link_invoice(
            conn,
            actor,
            "dive_jobs",
            "dive_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [
                (
                    f"Diving {_KIND_LABELS[str(job['kind'])]} "
                    f"{job['vessel_name']} {job['scheduled_on']}",
                    1,
                    price,
                )
            ],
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


def diving_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, and revenue broken down by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use booked prices.
    Every kind is reported, zero-filled, even with no jobs at all.
    """
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "dive_jobs", JOB_STATUSES)
    by_kind = jobs_common.kind_breakdown(conn, "dive_jobs", JOB_KINDS, "j.price_cents")
    totals = jobs_common.breakdown_totals(
        by_kind,
        (
            "invoiced_jobs",
            "invoiced_revenue_cents",
            "uninvoiced_done_jobs",
            "uninvoiced_done_cents",
        ),
    )
    return {
        "jobs_by_status": jobs_by_status,
        "jobs_by_kind": {kind: by_kind[kind]["jobs"] for kind in JOB_KINDS},
        "by_kind": by_kind,
        "overdue_jobs": jobs_common.overdue_count(conn, "dive_jobs", checked),
        "invoiced_jobs": totals["invoiced_jobs"],
        "invoiced_revenue_cents": totals["invoiced_revenue_cents"],
        "uninvoiced_done_jobs": totals["uninvoiced_done_jobs"],
        "uninvoiced_done_cents": totals["uninvoiced_done_cents"],
    }
