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
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS plumbing_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('freshwater', 'wastewater', 'bilge', 'seacock')),
    scheduled_on TEXT NOT NULL,
    urgent INTEGER NOT NULL DEFAULT 0 CHECK (urgent IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS plumbing_jobs_status_date
    ON plumbing_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS plumbing_jobs_vessel_date
    ON plumbing_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS plumbing_jobs_customer_status
    ON plumbing_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS plumbing_jobs_kind_status
    ON plumbing_jobs (kind, status);
"""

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
    return store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "plumbing_job"
    )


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
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.vessel_id = ?) AND (? = 0 OR j.customer_id = ?) "
        "AND (? = '' OR j.kind = ?) AND (? = '' OR j.status = ?) "
        "AND (? = 0 OR j.urgent = 1) "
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
            int(urgent_only),
            limit,
        ),
    )


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "scheduled", "invalid_plumbing_job_transition", "plumbing_job", job_id, target
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE plumbing_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "plumbing_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the work as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its total, as a draft.

    An urgent job's surcharge is a separate invoice line, so the
    base price the customer agreed and the cost of the urgency are
    both visible; a surcharge that floors to zero cents adds no line.
    """
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "plumbing_job_not_done", "plumbing_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "plumbing_job_already_invoiced",
                f"plumbing_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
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
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE plumbing_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "plumbing_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
        "j.urgent * (j.price_cents * 25 / 100) AS urgent_surcharge_cents, "
        "j.price_cents + j.urgent * (j.price_cents * 25 / 100) AS total_cents, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM plumbing_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.urgent DESC, j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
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
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM plumbing_jobs GROUP BY status", JOB_STATUSES
    )
    kind_rows = store.fetch_all(
        conn,
        "SELECT j.kind AS kind, COUNT(*) AS jobs, "
        "SUM(j.urgent) AS urgent_jobs, "
        "SUM(j.status = 'done') AS done_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN j.price_cents + j.urgent * (j.price_cents * 25 / 100) "
        "ELSE 0 END), 0) AS uninvoiced_done_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN plumbing_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        "FROM plumbing_jobs j GROUP BY j.kind",
    )
    fields = (
        "jobs",
        "urgent_jobs",
        "done_jobs",
        "invoiced_jobs",
        "invoiced_revenue_cents",
        "uninvoiced_done_jobs",
        "uninvoiced_done_cents",
    )
    by_kind: dict[str, dict[str, int]] = {kind: dict.fromkeys(fields, 0) for kind in JOB_KINDS}
    for row in kind_rows:
        by_kind[str(row["kind"])] = {field: store.as_int(row[field]) for field in fields}
    return {
        "jobs_by_status": jobs_by_status,
        "jobs_by_kind": {kind: by_kind[kind]["jobs"] for kind in JOB_KINDS},
        "by_kind": by_kind,
        "urgent_jobs": sum(entry["urgent_jobs"] for entry in by_kind.values()),
        "urgent_scheduled_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM plumbing_jobs WHERE urgent = 1 AND status = 'scheduled'",
        ),
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM plumbing_jobs " "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_jobs": sum(entry["invoiced_jobs"] for entry in by_kind.values()),
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_kind.values()
        ),
        "uninvoiced_done_jobs": sum(entry["uninvoiced_done_jobs"] for entry in by_kind.values()),
        "uninvoiced_done_cents": sum(entry["uninvoiced_done_cents"] for entry in by_kind.values()),
    }
