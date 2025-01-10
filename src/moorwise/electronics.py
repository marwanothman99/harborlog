"""Marine electronics: installs, repairs, and calibrations.

A job is booked against a vessel and the customer who will be billed,
and the two must agree at booking time so an invoice can never land
on the wrong account because ownership moved later. The price and
the warranty term are fixed when the job is scheduled. Completing a
job stamps its completion date, and the warranty runs as the
half-open window ``[completed_on, warranty_until)`` where
``warranty_until`` is the completion date shifted by whole calendar
months (clamped to month end): a twelve-month warranty completed on
2027-01-31 covers through 2028-01-30 and lapses on 2028-01-31. A
zero-month warranty therefore covers nothing. A job is invoiced
once, only after completion, as a single-line draft invoice; a
zero-price job completes normally but has nothing to invoice and is
refused rather than raising a zero invoice.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError
from moorwise.lockers import add_months

JOB_KINDS = ("install", "repair", "calibrate")
JOB_STATUSES = ("scheduled", "done", "cancelled")
_KIND_LABELS = {
    "install": "installation",
    "repair": "repair",
    "calibrate": "calibration",
}

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name "
    "FROM electronics_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _decorate(job: dict[str, object]) -> dict[str, object]:
    """Attach the derived warranty end; it is never stored."""
    completed = job["completed_on"]
    if completed is None:
        job["warranty_until"] = None
    else:
        start = date.fromisoformat(str(completed))
        job["warranty_until"] = add_months(start, store.as_int(job["warranty_months"])).isoformat()
    return job


def schedule_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    device: str,
    kind: str,
    scheduled_on: str,
    price_cents: int,
    warranty_months: int = 12,
) -> dict[str, object]:
    """Book electronics work for an active vessel of an active customer.

    A second still-scheduled job for the same device and kind on the
    same vessel and day is a double booking and is refused; a
    cancelled or completed one does not block a replacement.
    """
    device = validate.require_text(device, "device")
    validate.require_choice(kind, "kind", JOB_KINDS)
    validate.require_non_negative(price_cents, "price_cents")
    validate.require_non_negative(warranty_months, "warranty_months")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM electronics_jobs WHERE vessel_id = ? AND device = ? "
            "AND kind = ? AND scheduled_on = ? AND status = 'scheduled'",
            (vessel_id, device, kind, scheduled.isoformat()),
            "duplicate_electronics_job",
            f"vessel {vessel_id} already has a scheduled {kind} job for "
            f"{device} on {scheduled.isoformat()} (job {{clash}})",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO electronics_jobs (vessel_id, customer_id, device, kind, "
            "scheduled_on, status, price_cents, warranty_months, completed_on, "
            "invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, ?, NULL, NULL, ?)",
            (
                vessel_id,
                customer_id,
                device,
                kind,
                scheduled.isoformat(),
                price_cents,
                warranty_months,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "electronics_job",
            job_id,
            f"{kind} {device} {vessel['name']} {scheduled.isoformat()}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    job = jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "electronics_job")
    return _decorate(job)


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
    rows = jobs_common.list_filtered(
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
    return [_decorate(row) for row in rows]


def complete_job(
    conn: sqlite3.Connection, actor: str, job_id: int, *, completed_on: str = ""
) -> dict[str, object]:
    """Record the work as done, stamping the completion date.

    The completion date defaults to today and starts the warranty
    window; it is never inferred from the scheduled date, because
    work finished late must not lose warranty days it never had.
    """
    completed = validate.parse_date(completed_on, "completed_on") if completed_on else date.today()
    return jobs_common.transition(
        conn,
        actor,
        "electronics_jobs",
        "electronics_job",
        job_id,
        get_job,
        "scheduled",
        "done",
        "complete",
        detail=completed.isoformat(),
        extra={"completed_on": completed.isoformat()},
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    return jobs_common.transition(
        conn,
        actor,
        "electronics_jobs",
        "electronics_job",
        job_id,
        get_job,
        "scheduled",
        "cancelled",
        "cancel",
    )


def warranty_check(
    conn: sqlite3.Connection, job_id: int, on: date | None = None
) -> dict[str, object]:
    """Whether a job's warranty covers ``on`` (default today).

    Coverage is the half-open window ``[completed_on, warranty_until)``;
    the reason distinguishes a job never completed from one whose
    warranty has not started, is running, or has lapsed.
    """
    checked = jobs_common.require_today(on, "on")
    job = get_job(conn, job_id)
    completed = job["completed_on"]
    until = job["warranty_until"]
    if completed is None or until is None:
        valid, reason = False, "not_completed"
    elif checked < date.fromisoformat(str(completed)):
        valid, reason = False, "not_yet_started"
    elif checked < date.fromisoformat(str(until)):
        valid, reason = True, "in_warranty"
    else:
        valid, reason = False, "expired"
    return {
        "job_id": job_id,
        "device": job["device"],
        "kind": job["kind"],
        "status": job["status"],
        "completed_on": completed,
        "warranty_months": job["warranty_months"],
        "warranty_until": until,
        "checked_on": checked.isoformat(),
        "in_warranty": valid,
        "reason": reason,
    }


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its booked price, as a draft."""
    with jobs_common.invoicing(
        conn, "electronics_job", job_id, get_job, due_date, "done", "electronics_job_not_done"
    ) as job:
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_electronics_fee", f"electronics job {job_id} has a zero price")
        jobs_common.link_invoice(
            conn,
            actor,
            "electronics_jobs",
            "electronics_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [
                (
                    f"Electronics {_KIND_LABELS[str(job['kind'])]} {job['device']} "
                    f"{job['vessel_name']} {job['completed_on']}",
                    1,
                    price,
                )
            ],
        )
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    rows = jobs_common.overdue_records(
        conn,
        _JOB_SELECT,
        jobs_common.require_today(today),
        "j.status = 'scheduled'",
        "j.scheduled_on",
        "j.scheduled_on, j.id",
    )
    return [_decorate(row) for row in rows]


def electronics_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, warranty cover, and revenue broken down by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use booked prices.
    Warranty cover is judged on ``today`` with the same half-open
    window as :func:`warranty_check`, and jobs whose cover lapses
    within the next thirty days are counted separately so renewals
    can be chased before they lapse. Every kind is reported,
    zero-filled, even with no jobs at all.
    """
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "electronics_jobs", JOB_STATUSES)
    by_kind = jobs_common.kind_breakdown(conn, "electronics_jobs", JOB_KINDS, "j.price_cents")
    totals = jobs_common.breakdown_totals(
        by_kind,
        (
            "invoiced_jobs",
            "invoiced_revenue_cents",
            "uninvoiced_done_jobs",
            "uninvoiced_done_cents",
        ),
    )
    in_warranty = 0
    expiring_soon = 0
    horizon = checked + timedelta(days=30)
    for row in store.fetch_all(
        conn,
        "SELECT completed_on, warranty_months FROM electronics_jobs WHERE status = 'done'",
    ):
        completed = date.fromisoformat(str(row["completed_on"]))
        until = add_months(completed, store.as_int(row["warranty_months"]))
        if completed <= checked < until:
            in_warranty += 1
            if until <= horizon:
                expiring_soon += 1
    return {
        "jobs_by_status": jobs_by_status,
        "jobs_by_kind": {kind: by_kind[kind]["jobs"] for kind in JOB_KINDS},
        "by_kind": by_kind,
        "overdue_jobs": jobs_common.overdue_count(conn, "electronics_jobs", checked),
        "in_warranty_jobs": in_warranty,
        "warranty_expiring_within_30_days": expiring_soon,
        "invoiced_jobs": totals["invoiced_jobs"],
        "invoiced_revenue_cents": totals["invoiced_revenue_cents"],
        "uninvoiced_done_jobs": totals["uninvoiced_done_jobs"],
        "uninvoiced_done_cents": totals["uninvoiced_done_cents"],
    }
