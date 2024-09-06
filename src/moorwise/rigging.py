"""Rigging work: standing and running rigging, tuning, inspection.

A rigging job is booked against a vessel and the customer who will
be billed, and the two must agree at booking time so an invoice can
never land on the wrong account. The labour price is fixed when the
job is scheduled; parts (wire, terminals, blocks) are added as
items while the job is still scheduled, and the billable total is
labour plus items. Once work starts the item list is frozen by
completing or cancelling the job, so what was agreed is what is
invoiced. A job is invoiced once, only after completion, as a draft
invoice with one labour line (when labour is charged) and one line
per item; a zero-total job completes normally but has nothing to
invoice and is refused rather than raising a zero invoice.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rigging_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('standing', 'running', 'tuning', 'inspection')),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE TABLE IF NOT EXISTS rigging_items (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES rigging_jobs(id),
    description TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rigging_jobs_status_date
    ON rigging_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS rigging_jobs_vessel_date
    ON rigging_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS rigging_jobs_customer_status
    ON rigging_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS rigging_items_job
    ON rigging_items (job_id);
"""

JOB_KINDS = ("standing", "running", "tuning", "inspection")
JOB_STATUSES = ("scheduled", "done", "cancelled")
_KIND_LABELS = {
    "standing": "standing rigging",
    "running": "running rigging",
    "tuning": "rig tuning",
    "inspection": "rig inspection",
}

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
    "(SELECT COUNT(*) FROM rigging_items i WHERE i.job_id = j.id) "
    "AS item_count, "
    "(SELECT COALESCE(SUM(i.quantity * i.unit_cents), 0) "
    "FROM rigging_items i WHERE i.job_id = j.id) AS items_cents, "
    "j.price_cents + (SELECT COALESCE(SUM(i.quantity * i.unit_cents), 0) "
    "FROM rigging_items i WHERE i.job_id = j.id) AS total_cents "
    "FROM rigging_jobs j JOIN vessels v ON v.id = j.vessel_id "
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
    """Book a rigging job for an active vessel owned by an active customer.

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
            "SELECT id FROM rigging_jobs WHERE vessel_id = ? AND kind = ? "
            "AND scheduled_on = ? AND status = 'scheduled'",
            (vessel_id, kind, scheduled.isoformat()),
            "duplicate_rigging_job",
            f"vessel {vessel_id} already has a scheduled {kind} rigging job "
            f"on {scheduled.isoformat()} (job {{clash}})",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO rigging_jobs (vessel_id, customer_id, kind, scheduled_on, "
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
            "rigging_job",
            job_id,
            f"{kind} {vessel['name']} {scheduled.isoformat()}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    """One job with item count, items total, and labour-plus-items total."""
    return store.fetch_by_id(conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "rigging_job")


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


def add_item(
    conn: sqlite3.Connection,
    actor: str,
    *,
    job_id: int,
    description: str,
    quantity: int,
    unit_cents: int,
) -> dict[str, object]:
    """Add a parts line; only while the job is still scheduled."""
    clean = validate.require_text(description, "description")
    validate.require_positive(quantity, "quantity")
    validate.require_non_negative(unit_cents, "unit_cents")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "scheduled", "rigging_job_not_scheduled", "rigging_job", job_id)
        item_id = store.insert_row(
            conn,
            "INSERT INTO rigging_items (job_id, description, quantity, unit_cents, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (job_id, clean, quantity, unit_cents, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "add_item",
            "rigging_item",
            item_id,
            f"job {job_id} {quantity} x {clean} at {unit_cents}",
        )
    return get_item(conn, item_id)


def get_item(conn: sqlite3.Connection, item_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT *, quantity * unit_cents AS line_cents FROM rigging_items WHERE id = ?",
        item_id,
        "item_id",
        "rigging_item",
    )


def list_items(
    conn: sqlite3.Connection, *, job_id: int, limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    get_job(conn, job_id)
    return store.fetch_all(
        conn,
        "SELECT *, quantity * unit_cents AS line_cents FROM rigging_items "
        "WHERE job_id = ? ORDER BY id LIMIT ?",
        (job_id, limit),
    )


def remove_item(conn: sqlite3.Connection, actor: str, item_id: int) -> dict[str, object]:
    """Remove a parts line; only while its job is still scheduled."""
    with store.write_transaction(conn):
        item = get_item(conn, item_id)
        job_id = store.as_int(item["job_id"])
        job = get_job(conn, job_id)
        store.require_state(job, "scheduled", "rigging_job_not_scheduled", "rigging_job", job_id)
        conn.execute("DELETE FROM rigging_items WHERE id = ?", (item_id,))
        store.audit(
            conn,
            actor,
            "remove_item",
            "rigging_item",
            item_id,
            f"job {job_id} {item['quantity']} x {item['description']}",
        )
    return item


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "scheduled", "invalid_rigging_job_transition", "rigging_job", job_id, target
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE rigging_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "rigging_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the work as done; items freeze and it can be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, labour plus items, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "rigging_job_not_done", "rigging_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "rigging_job_already_invoiced",
                f"rigging_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        if store.as_int(job["total_cents"]) == 0:
            raise StateError("no_rigging_fee", f"rigging job {job_id} has a zero total")
        lines: list[tuple[str, int, int]] = []
        price = store.as_int(job["price_cents"])
        if price > 0:
            lines.append(
                (
                    f"Rigging {_KIND_LABELS[str(job['kind'])]} "
                    f"{job['vessel_name']} {job['scheduled_on']}",
                    1,
                    price,
                )
            )
        for item in list_items(conn, job_id=job_id):
            lines.append(
                (
                    str(item["description"]),
                    store.as_int(item["quantity"]),
                    store.as_int(item["unit_cents"]),
                )
            )
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE rigging_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "rigging_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) "
        "AS days_overdue FROM rigging_jobs j "
        "JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
    )


def rigging_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, and revenue broken down by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use labour plus
    items. Every kind is reported, zero-filled, even with no jobs.
    """
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM rigging_jobs GROUP BY status", JOB_STATUSES
    )
    kind_rows = store.fetch_all(
        conn,
        "SELECT j.kind AS kind, COUNT(*) AS jobs, "
        "SUM(j.status = 'done') AS done_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN j.price_cents + (SELECT COALESCE(SUM(i.quantity * i.unit_cents), 0) "
        "FROM rigging_items i WHERE i.job_id = j.id) ELSE 0 END), 0) "
        "AS uninvoiced_done_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN rigging_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        "FROM rigging_jobs j GROUP BY j.kind",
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
            "SELECT COUNT(*) FROM rigging_jobs " "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_jobs": sum(entry["invoiced_jobs"] for entry in by_kind.values()),
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_kind.values()
        ),
        "uninvoiced_done_jobs": sum(entry["uninvoiced_done_jobs"] for entry in by_kind.values()),
        "uninvoiced_done_cents": sum(entry["uninvoiced_done_cents"] for entry in by_kind.values()),
    }
