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
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

JOB_STATUSES = ("scheduled", "done", "cancelled")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS carpentry_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    description TEXT NOT NULL,
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    labour_cents INTEGER NOT NULL CHECK (labour_cents >= 0),
    materials_cents INTEGER NOT NULL DEFAULT 0
        CHECK (materials_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS carpentry_jobs_status_date
    ON carpentry_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS carpentry_jobs_vessel_date
    ON carpentry_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS carpentry_jobs_customer_status
    ON carpentry_jobs (customer_id, status);
"""

_JOB_SELECT = (
    "SELECT j.*, j.labour_cents + j.materials_cents AS total_cents, "
    "v.name AS vessel_name, c.name AS customer_name "
    "FROM carpentry_jobs j JOIN vessels v ON v.id = j.vessel_id "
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


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "carpentry_job"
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
        "AND (? = '' OR j.status = ?) ORDER BY j.scheduled_on, j.id LIMIT ?",
        (vessel_id, vessel_id, customer_id, customer_id, status, status, limit),
    )


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "scheduled", "invalid_carpentry_job_transition", "carpentry_job", job_id, target
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE carpentry_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "carpentry_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the work as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, labour and materials apart, as a draft.

    A component priced at zero gets no line at all rather than a
    zero line, so the invoice shows exactly what was charged for.
    """
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "carpentry_job_not_done", "carpentry_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "carpentry_job_already_invoiced",
                f"carpentry_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        labour = store.as_int(job["labour_cents"])
        materials = store.as_int(job["materials_cents"])
        if labour + materials == 0:
            raise StateError(
                "no_carpentry_charge", f"carpentry job {job_id} has no labour or materials charge"
            )
        lines = []
        if labour > 0:
            lines.append(
                (f"Carpentry labour {job['vessel_name']} {job['scheduled_on']}", 1, labour)
            )
        if materials > 0:
            lines.append(
                (f"Carpentry materials {job['vessel_name']} {job['scheduled_on']}", 1, materials)
            )
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE carpentry_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "carpentry_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, j.labour_cents + j.materials_cents AS total_cents, "
        "v.name AS vessel_name, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM carpentry_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
    )


def carpentry_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, pipeline, and billed versus unbilled work.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced and pipeline figures use
    the booked labour and materials split.
    """
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM carpentry_jobs GROUP BY status", JOB_STATUSES
    )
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
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM carpentry_jobs "
            "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "pipeline_cents": store.as_int(totals["pipeline_cents"]),
        "invoiced_jobs": store.as_int(totals["invoiced_jobs"]),
        "invoiced_revenue_cents": invoiced_revenue,
        "uninvoiced_done_jobs": store.as_int(totals["uninvoiced_done_jobs"]),
        "uninvoiced_labour_cents": uninvoiced_labour,
        "uninvoiced_materials_cents": uninvoiced_materials,
        "uninvoiced_done_cents": uninvoiced_labour + uninvoiced_materials,
    }
