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
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS upholstery_jobs (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    item TEXT NOT NULL,
    fabric TEXT NOT NULL,
    received_on TEXT NOT NULL,
    promised_on TEXT,
    status TEXT NOT NULL DEFAULT 'received'
        CHECK (status IN ('received', 'in_progress', 'ready',
                          'collected', 'cancelled')),
    quote_cents INTEGER NOT NULL CHECK (quote_cents >= 0),
    final_cents INTEGER CHECK (final_cents IS NULL OR final_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (promised_on IS NULL OR promised_on >= received_on),
    CHECK ((status IN ('ready', 'collected')) = (final_cents IS NOT NULL)),
    CHECK (invoice_id IS NULL OR status IN ('ready', 'collected'))
);
CREATE INDEX IF NOT EXISTS upholstery_jobs_customer_status
    ON upholstery_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS upholstery_jobs_status_promised
    ON upholstery_jobs (status, promised_on);
"""

JOB_STATUSES = ("received", "in_progress", "ready", "collected", "cancelled")

_JOB_SELECT = (
    "SELECT j.*, c.name AS customer_name, v.name AS vessel_name "
    "FROM upholstery_jobs j JOIN customers c ON c.id = j.customer_id "
    "LEFT JOIN vessels v ON v.id = j.vessel_id"
)


def _require_cents(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return validate.require_non_negative(value, field)


def _require_today(today: date) -> date:
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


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
    _require_cents(quote_cents, "quote_cents")
    with store.write_transaction(conn):
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if vessel_id:
            vessel = get_vessel(conn, vessel_id)
            if store.as_int(vessel["customer_id"]) != customer_id:
                raise StateError(
                    "vessel_not_owned_by_customer",
                    f"vessel {vessel_id} does not belong to customer {customer_id}",
                )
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
    return store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "upholstery_job"
    )


def list_jobs(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.customer_id = ?) AND (? = '' OR j.status = ?) "
        "ORDER BY j.received_on, j.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    )


def _transition(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    allowed: tuple[str, ...],
    target: str,
    action: str,
    final_cents: int | None = None,
) -> dict[str, object]:
    # upholstery_jobs is not in store.set_status's allowlist and the ready
    # transition also fixes final_cents, so the write is manual + audited.
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, allowed, "invalid_upholstery_job_transition", "upholstery_job", job_id, target
        )
        if final_cents is None:
            conn.execute("UPDATE upholstery_jobs SET status = ? WHERE id = ?", (target, job_id))
            detail = ""
        else:
            conn.execute(
                "UPDATE upholstery_jobs SET status = ?, final_cents = ? WHERE id = ?",
                (target, final_cents, job_id),
            )
            detail = f"final {final_cents} cents (quote {job['quote_cents']} cents)"
        store.audit(conn, actor, action, "upholstery_job", job_id, detail)
    return get_job(conn, job_id)


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return _transition(
        conn, actor, job_id, allowed=("received",), target="in_progress", action="start"
    )


def complete_job(
    conn: sqlite3.Connection, actor: str, job_id: int, *, final_cents: int
) -> dict[str, object]:
    """Mark a job ready, fixing the final price charged for the work."""
    _require_cents(final_cents, "final_cents")
    return _transition(
        conn,
        actor,
        job_id,
        allowed=("in_progress",),
        target="ready",
        action="ready",
        final_cents=final_cents,
    )


def collect_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return _transition(
        conn, actor, job_id, allowed=("ready",), target="collected", action="collect"
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel before the work is done; a ready item must be collected."""
    return _transition(
        conn,
        actor,
        job_id,
        allowed=("received", "in_progress"),
        target="cancelled",
        action="cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a ready or collected job once, at its final price."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, ("ready", "collected"), "upholstery_job_not_ready", "upholstery_job", job_id
        )
        # The column is invoice_id, not the invoiced_invoice_id convention
        # store.require_not_invoiced/mark_invoiced expect, so this is manual.
        if job["invoice_id"] is not None:
            raise StateError(
                "upholstery_job_already_invoiced",
                f"upholstery job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        final = store.as_int(job["final_cents"])
        if final == 0:
            raise StateError("no_upholstery_fee", f"upholstery job {job_id} has a zero final price")
        vessel = f" {job['vessel_name']}" if job["vessel_name"] else ""
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Upholstery {job['item']} in {job['fabric']}{vessel} "
                    f"received {job['received_on']}",
                    1,
                    final,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE upholstery_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "upholstery_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Bench jobs promised strictly before ``today``, oldest promise first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, c.name AS customer_name, v.name AS vessel_name, "
        "CAST(julianday(?) - julianday(j.promised_on) AS INTEGER) AS days_overdue "
        "FROM upholstery_jobs j JOIN customers c ON c.id = j.customer_id "
        "LEFT JOIN vessels v ON v.id = j.vessel_id "
        "WHERE j.status IN ('received', 'in_progress') "
        "AND j.promised_on IS NOT NULL AND j.promised_on < ? "
        "ORDER BY j.promised_on, j.id",
        (checked.isoformat(), checked.isoformat()),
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
    checked = _require_today(today)
    counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM upholstery_jobs GROUP BY status", JOB_STATUSES
    )
    uninvoiced = (
        "FROM upholstery_jobs WHERE status IN ('ready', 'collected') AND invoice_id IS NULL"
    )
    return {
        "jobs_by_status": counts,
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM upholstery_jobs WHERE status IN ('received', 'in_progress') "
            "AND promised_on IS NOT NULL AND promised_on < ?",
            (checked.isoformat(),),
        ),
        "open_quote_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(quote_cents), 0) FROM upholstery_jobs "
            "WHERE status IN ('received', 'in_progress')",
        ),
        "uninvoiced_ready_jobs": store.fetch_count(conn, "SELECT COUNT(*) " + uninvoiced),
        "uninvoiced_ready_cents": store.fetch_count(
            conn, "SELECT COALESCE(SUM(final_cents), 0) " + uninvoiced
        ),
        "quote_to_final_variance_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(final_cents - quote_cents), 0) FROM upholstery_jobs "
            "WHERE status IN ('ready', 'collected')",
        ),
        "invoiced_jobs": store.fetch_count(
            conn, "SELECT COUNT(*) FROM upholstery_jobs WHERE invoice_id IS NOT NULL"
        ),
        "invoiced_revenue_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(il.quantity * il.unit_cents), 0) "
            "FROM upholstery_jobs j JOIN invoice_lines il ON il.invoice_id = j.invoice_id",
        ),
    }
