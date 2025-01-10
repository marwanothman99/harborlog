"""Marine plumbing: freshwater, wastewater, bilge, and seacock work.

A plumbing job is booked against a vessel and the customer who will
be billed for it, and the two must agree: the vessel has to belong
to that customer at booking time, so an invoice can never land on
the wrong account because ownership moved after the job was
scheduled. The base price is fixed when the job is scheduled and
never repriced. An urgent job carries a 25% surcharge on the base
price, floored to whole cents; the surcharge is derived from the
stored price and urgent flag rather than stored itself, so the
quoted total and the invoiced total can never drift apart. A job
is invoiced once, only after completion, as a draft invoice with
the surcharge as its own line so the customer can see what the
urgency cost; a zero-price job completes normally but has nothing
to invoice and is refused rather than raising a zero invoice.
Cancelling frees the vessel, kind, and date for a replacement
booking.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError, ValidationError

JOB_KINDS = ("freshwater", "wastewater", "bilge", "seacock")
JOB_STATUSES = ("scheduled", "done", "cancelled")
URGENT_SURCHARGE_BASIS_POINTS = 2500
_KIND_LABELS = {
    "freshwater": "freshwater system",
    "wastewater": "wastewater system",
    "bilge": "bilge pump",
    "seacock": "seacock",
}

# The surcharge is price * 25% floored; SQLite integer division
# truncates toward zero, which is a floor for non-negative prices.
_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
    "j.urgent * (j.price_cents * 25 / 100) AS urgent_surcharge_cents, "
    "j.price_cents + j.urgent * (j.price_cents * 25 / 100) AS total_cents "
    "FROM plumbing_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def urgent_surcharge_cents(price_cents: int, urgent: bool) -> int:
    """The 25% urgent surcharge on a base price, floored to cents."""
    validate.require_non_negative(price_cents, "price_cents")
    if not isinstance(urgent, bool):
        raise ValidationError("invalid_boolean", "urgent must be a boolean")
    if not urgent:
        return 0
    return price_cents * URGENT_SURCHARGE_BASIS_POINTS // 10000


def job_total_cents(price_cents: int, urgent: bool) -> int:
    """Base price plus any urgent surcharge: what the job bills at."""
    return price_cents + urgent_surcharge_cents(price_cents, urgent)


def schedule_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    kind: str,
    scheduled_on: str,
    price_cents: int,
    urgent: bool = False,
) -> dict[str, object]:
    """Book a plumbing job for an active vessel owned by an active customer.

    A second still-scheduled job of the same kind for the same vessel
    on the same day is a double booking and is refused; a cancelled
    or completed one does not block a replacement.
    """
    validate.require_choice(kind, "kind", JOB_KINDS)
    validate.require_non_negative(price_cents, "price_cents")
    if not isinstance(urgent, bool):
        raise ValidationError("invalid_boolean", "urgent must be a boolean")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM plumbing_jobs WHERE vessel_id = ? AND kind = ? "
            "AND scheduled_on = ? AND status = 'scheduled'",
            (vessel_id, kind, scheduled.isoformat()),
            "duplicate_plumbing_job",
            f"vessel {vessel_id} already has a scheduled {kind} plumbing job "
            f"on {scheduled.isoformat()} (job {{clash}})",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO plumbing_jobs (vessel_id, customer_id, kind, scheduled_on, "
            "urgent, status, price_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                kind,
                scheduled.isoformat(),
                int(urgent),
                price_cents,
                store.utc_now(),
            ),
        )
        detail = f"{kind} {vessel['name']} {scheduled.isoformat()}"
        if urgent:
            detail += " urgent"
        store.audit(conn, actor, "schedule", "plumbing_job", job_id, detail)
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "plumbing_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    customer_id: int = 0,
    kind: str = "",
    status: str = "",
    urgent_only: bool = False,
    limit: int = 500,
) -> list[dict[str, object]]:
    if not isinstance(urgent_only, bool):
        raise ValidationError("invalid_boolean", "urgent_only must be a boolean")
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
            ("j.urgent", int(urgent_only)),
        ],
        "j.scheduled_on, j.id",
        limit,
    )


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the work as done; only then can it be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "plumbing_jobs",
        "plumbing_job",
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
        "plumbing_jobs",
        "plumbing_job",
        job_id,
        get_job,
        "scheduled",
        "cancelled",
        "cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its total, as a draft.

    An urgent job's surcharge is a separate invoice line, so the
    base price the customer agreed and the cost of the urgency are
    both visible; a surcharge that floors to zero cents adds no line.
    """
    with jobs_common.invoicing(
        conn, "plumbing_job", job_id, get_job, due_date, "done", "plumbing_job_not_done"
    ) as job:
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_plumbing_fee", f"plumbing job {job_id} has a zero price")
        description = (
            f"Plumbing {_KIND_LABELS[str(job['kind'])]} "
            f"{job['vessel_name']} {job['scheduled_on']}"
        )
        lines = [(description, 1, price)]
        surcharge = store.as_int(job["urgent_surcharge_cents"])
        if surcharge > 0:
            lines.append((f"{description} urgent surcharge 25%", 1, surcharge))
        jobs_common.link_invoice(
            conn,
            actor,
            "plumbing_jobs",
            "plumbing_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            lines,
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
        "j.urgent DESC, j.scheduled_on, j.id",
    )


def plumbing_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, urgent work, overdue jobs, and revenue by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use job totals,
    surcharge included. Every kind is reported, zero-filled, even
    with no jobs at all. Cancelled jobs count toward the urgent
    total only as history: ``urgent_scheduled_jobs`` is the urgent
    work still waiting.
    """
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "plumbing_jobs", JOB_STATUSES)
    by_kind = jobs_common.kind_breakdown(
        conn,
        "plumbing_jobs",
        JOB_KINDS,
        "j.price_cents + j.urgent * (j.price_cents * 25 / 100)",
        [("urgent_jobs", "SUM(j.urgent)")],
    )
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
        "urgent_jobs": jobs_common.breakdown_totals(by_kind, ("urgent_jobs",))["urgent_jobs"],
        "urgent_scheduled_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM plumbing_jobs WHERE urgent = 1 AND status = 'scheduled'",
        ),
        "overdue_jobs": jobs_common.overdue_count(conn, "plumbing_jobs", checked),
        "invoiced_jobs": totals["invoiced_jobs"],
        "invoiced_revenue_cents": totals["invoiced_revenue_cents"],
        "uninvoiced_done_jobs": totals["uninvoiced_done_jobs"],
        "uninvoiced_done_cents": totals["uninvoiced_done_cents"],
    }
