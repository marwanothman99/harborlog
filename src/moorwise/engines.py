"""Engine service: scheduled work, completion, invoicing, service dues.

An engine job is booked against a vessel and the customer who will be
billed for it, and the two must agree: the vessel has to belong to
that customer at booking time, so an invoice can never land on the
wrong account because ownership moved after the job was scheduled.
Labour and parts are priced separately when the job is scheduled and
never repriced; invoicing a completed job raises one draft line per
non-zero component, so the customer can see the split. A job whose
labour and parts are both zero (a goodwill inspection, say) completes
normally but has nothing to invoice and is refused rather than
raising a zero invoice.

The engine-hours reading taken at booking is what drives the service
clock: completing a service or an overhaul resets it, and the next
service falls due 250 running hours later. Repairs and inspections
do not reset the clock, and a cancelled job never counts.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError
from moorwise.registry import get_vessel

JOB_KINDS = ("service", "repair", "overhaul", "inspection")
JOB_STATUSES = ("scheduled", "done", "cancelled")
SERVICE_INTERVAL_HOURS = 250
_KIND_LABELS = {
    "service": "service",
    "repair": "repair",
    "overhaul": "overhaul",
    "inspection": "inspection",
}

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
    "j.labour_cents + j.parts_cents AS total_cents, "
    "CASE WHEN j.kind IN ('service', 'overhaul') "
    "THEN j.engine_hours + 250 END AS next_service_due_hours "
    "FROM engine_jobs j JOIN vessels v ON v.id = j.vessel_id "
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
    engine_hours: int,
    labour_cents: int,
    parts_cents: int,
) -> dict[str, object]:
    """Book engine work for an active vessel owned by an active customer."""
    validate.require_choice(kind, "kind", JOB_KINDS)
    validate.require_non_negative(engine_hours, "engine_hours")
    validate.require_non_negative(labour_cents, "labour_cents")
    validate.require_non_negative(parts_cents, "parts_cents")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
        job_id = store.insert_row(
            conn,
            "INSERT INTO engine_jobs (vessel_id, customer_id, kind, scheduled_on, "
            "engine_hours, status, labour_cents, parts_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                kind,
                scheduled.isoformat(),
                engine_hours,
                labour_cents,
                parts_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "engine_job",
            job_id,
            f"{kind} {vessel['name']} {scheduled.isoformat()} at {engine_hours}h",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "engine_job")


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
    """Record the work as done; only then can it be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "engine_jobs",
        "engine_job",
        job_id,
        get_job,
        "scheduled",
        "done",
        "complete",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel scheduled work; it is never billed and resets no clock."""
    return jobs_common.transition(
        conn,
        actor,
        "engine_jobs",
        "engine_job",
        job_id,
        get_job,
        "scheduled",
        "cancelled",
        "cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, labour and parts as separate lines.

    A zero component raises no line; a job with both components at
    zero has nothing to bill and is refused whole.
    """
    with jobs_common.invoicing(
        conn, "engine_job", job_id, get_job, due_date, "done", "engine_job_not_done"
    ) as job:
        labour = store.as_int(job["labour_cents"])
        parts = store.as_int(job["parts_cents"])
        if labour + parts == 0:
            raise StateError("no_engine_charge", f"engine job {job_id} has no charge")
        label = (
            f"Engine {_KIND_LABELS[str(job['kind'])]} "
            f"{job['vessel_name']} {job['scheduled_on']}"
        )
        lines = [
            (f"{label} labour", 1, labour),
            (f"{label} parts", 1, parts),
        ]
        jobs_common.link_invoice(
            conn,
            actor,
            "engine_jobs",
            "engine_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [line for line in lines if line[2] > 0],
        )
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    return jobs_common.overdue_records(
        conn,
        (
            "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
            "j.labour_cents + j.parts_cents AS total_cents "
            "FROM engine_jobs j JOIN vessels v ON v.id = j.vessel_id "
            "JOIN customers c ON c.id = j.customer_id"
        ),
        jobs_common.require_today(today),
        "j.status = 'scheduled'",
        "j.scheduled_on",
        "j.scheduled_on, j.id",
    )


def next_service_due(conn: sqlite3.Connection, vessel_id: int) -> dict[str, object] | None:
    """When the vessel's next service falls due, in engine hours.

    The clock runs from the most recent completed service or
    overhaul; repairs, inspections, and cancelled or merely scheduled
    work never reset it. A vessel with no completed service or
    overhaul has no known due point and returns ``None`` rather than
    a guessed one.
    """
    get_vessel(conn, vessel_id)
    return store.row_dict(
        store.fetch_first(
            conn,
            "SELECT j.vessel_id AS vessel_id, v.name AS vessel_name, "
            "j.id AS last_job_id, j.kind AS last_kind, "
            "j.scheduled_on AS last_service_on, j.engine_hours AS last_engine_hours, "
            "j.engine_hours + ? AS next_service_due_hours "
            "FROM engine_jobs j JOIN vessels v ON v.id = j.vessel_id "
            "WHERE j.vessel_id = ? AND j.status = 'done' "
            "AND j.kind IN ('service', 'overhaul') "
            "ORDER BY j.engine_hours DESC, j.scheduled_on DESC, j.id DESC LIMIT 1",
            (SERVICE_INTERVAL_HOURS, vessel_id),
        )
    )


def service_due_report(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """Next-service due hours for every vessel with a reset clock.

    One row per vessel, taken from its latest completed service or
    overhaul, ordered by due hours so the most urgent engine (the
    lowest due reading) comes first.
    """
    return store.fetch_all(
        conn,
        "SELECT j.vessel_id AS vessel_id, v.name AS vessel_name, "
        "j.id AS last_job_id, j.kind AS last_kind, "
        "j.scheduled_on AS last_service_on, j.engine_hours AS last_engine_hours, "
        "j.engine_hours + ? AS next_service_due_hours "
        "FROM engine_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "WHERE j.status = 'done' AND j.kind IN ('service', 'overhaul') "
        "AND j.id = (SELECT j2.id FROM engine_jobs j2 "
        "WHERE j2.vessel_id = j.vessel_id AND j2.status = 'done' "
        "AND j2.kind IN ('service', 'overhaul') "
        "ORDER BY j2.engine_hours DESC, j2.scheduled_on DESC, j2.id DESC LIMIT 1) "
        "ORDER BY next_service_due_hours, j.vessel_id",
        (SERVICE_INTERVAL_HOURS,),
    )


def engines_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, and revenue broken down by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use the booked
    labour plus parts. Every kind is reported, zero-filled, even
    with no jobs at all.
    """
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "engine_jobs", JOB_STATUSES)
    by_kind = jobs_common.kind_breakdown(
        conn, "engine_jobs", JOB_KINDS, "j.labour_cents + j.parts_cents"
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
        "overdue_jobs": jobs_common.overdue_count(conn, "engine_jobs", checked),
        "invoiced_jobs": totals["invoiced_jobs"],
        "invoiced_revenue_cents": totals["invoiced_revenue_cents"],
        "uninvoiced_done_jobs": totals["uninvoiced_done_jobs"],
        "uninvoiced_done_cents": totals["uninvoiced_done_cents"],
        "service_due": service_due_report(conn),
    }
