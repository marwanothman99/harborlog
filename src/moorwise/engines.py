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
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

JOB_KINDS = ("service", "repair", "overhaul", "inspection")
JOB_STATUSES = ("scheduled", "done", "cancelled")
SERVICE_INTERVAL_HOURS = 250
_KIND_LABELS = {
    "service": "service",
    "repair": "repair",
    "overhaul": "overhaul",
    "inspection": "inspection",
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS engine_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('service', 'repair', 'overhaul', 'inspection')),
    scheduled_on TEXT NOT NULL,
    engine_hours INTEGER NOT NULL CHECK (engine_hours >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    labour_cents INTEGER NOT NULL CHECK (labour_cents >= 0),
    parts_cents INTEGER NOT NULL CHECK (parts_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS engine_jobs_status_date
    ON engine_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS engine_jobs_vessel_date
    ON engine_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS engine_jobs_customer_status
    ON engine_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS engine_jobs_kind_status
    ON engine_jobs (kind, status);
"""

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
    "j.labour_cents + j.parts_cents AS total_cents, "
    "CASE WHEN j.kind IN ('service', 'overhaul') "
    "THEN j.engine_hours + 250 END AS next_service_due_hours "
    "FROM engine_jobs j JOIN vessels v ON v.id = j.vessel_id "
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
    return store.fetch_by_id(conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "engine_job")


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
            job, "scheduled", "invalid_engine_job_transition", "engine_job", job_id, target
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE engine_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "engine_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the work as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel scheduled work; it is never billed and resets no clock."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, labour and parts as separate lines.

    A zero component raises no line; a job with both components at
    zero has nothing to bill and is refused whole.
    """
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "engine_job_not_done", "engine_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "engine_job_already_invoiced",
                f"engine_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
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
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[line for line in lines if line[2] > 0],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE engine_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "engine_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
        "j.labour_cents + j.parts_cents AS total_cents, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM engine_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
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
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM engine_jobs GROUP BY status", JOB_STATUSES
    )
    kind_rows = store.fetch_all(
        conn,
        "SELECT j.kind AS kind, COUNT(*) AS jobs, "
        "SUM(j.status = 'done') AS done_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN j.labour_cents + j.parts_cents ELSE 0 END), 0) AS uninvoiced_done_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN engine_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        "FROM engine_jobs j GROUP BY j.kind",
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
            "SELECT COUNT(*) FROM engine_jobs WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_jobs": sum(entry["invoiced_jobs"] for entry in by_kind.values()),
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_kind.values()
        ),
        "uninvoiced_done_jobs": sum(entry["uninvoiced_done_jobs"] for entry in by_kind.values()),
        "uninvoiced_done_cents": sum(entry["uninvoiced_done_cents"] for entry in by_kind.values()),
        "service_due": service_due_report(conn),
    }
