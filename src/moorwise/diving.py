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
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dive_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('hull_clean', 'propeller', 'anode', 'inspection')),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS dive_jobs_status_date
    ON dive_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS dive_jobs_vessel_date
    ON dive_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS dive_jobs_customer_status
    ON dive_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS dive_jobs_kind_status
    ON dive_jobs (kind, status);
"""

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
    return store.fetch_by_id(conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "dive_job")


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
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.vessel_id = ?) AND (? = 0 OR j.customer_id = ?) "
        "AND (? = '' OR j.kind = ?) AND (? = '' OR j.status = ?) "
        "ORDER BY j.scheduled_on, j.id LIMIT ?",
        (
            vessel_id,
            vessel_id,
            customer_id,
            customer_id,
            kind,
            kind,
            status,
            status,
            limit,
        ),
    )


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "scheduled", "invalid_dive_job_transition", "dive_job", job_id, target
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE dive_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "dive_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the dive as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled dive; it is never billed and frees the slot."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its booked price, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "dive_job_not_done", "dive_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "dive_job_already_invoiced",
                f"dive_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_dive_fee", f"dive job {job_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Diving {_KIND_LABELS[str(job['kind'])]} "
                    f"{job['vessel_name']} {job['scheduled_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE dive_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "dive_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM dive_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
    )


def diving_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, and revenue broken down by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use booked prices.
    Every kind is reported, zero-filled, even with no jobs at all.
    """
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM dive_jobs GROUP BY status", JOB_STATUSES
    )
    kind_rows = store.fetch_all(
        conn,
        "SELECT j.kind AS kind, COUNT(*) AS jobs, "
        "SUM(j.status = 'done') AS done_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN j.price_cents ELSE 0 END), 0) AS uninvoiced_done_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN dive_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        "FROM dive_jobs j GROUP BY j.kind",
    )
    by_kind: dict[str, dict[str, int]] = {
        kind: {
            "jobs": 0,
            "done_jobs": 0,
            "invoiced_jobs": 0,
            "invoiced_revenue_cents": 0,
            "uninvoiced_done_jobs": 0,
            "uninvoiced_done_cents": 0,
        }
        for kind in JOB_KINDS
    }
    for row in kind_rows:
        by_kind[str(row["kind"])] = {
            field: store.as_int(row[field])
            for field in (
                "jobs",
                "done_jobs",
                "invoiced_jobs",
                "invoiced_revenue_cents",
                "uninvoiced_done_jobs",
                "uninvoiced_done_cents",
            )
        }
    return {
        "jobs_by_status": jobs_by_status,
        "jobs_by_kind": {kind: by_kind[kind]["jobs"] for kind in JOB_KINDS},
        "by_kind": by_kind,
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM dive_jobs " "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_jobs": sum(entry["invoiced_jobs"] for entry in by_kind.values()),
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_kind.values()
        ),
        "uninvoiced_done_jobs": sum(entry["uninvoiced_done_jobs"] for entry in by_kind.values()),
        "uninvoiced_done_cents": sum(entry["uninvoiced_done_cents"] for entry in by_kind.values()),
    }
