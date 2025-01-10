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
from datetime import date

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError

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
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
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
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "rigging_job")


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


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the work as done; items freeze and it can be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "rigging_jobs",
        "rigging_job",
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
        "rigging_jobs",
        "rigging_job",
        job_id,
        get_job,
        "scheduled",
        "cancelled",
        "cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, labour plus items, as a draft."""
    with jobs_common.invoicing(
        conn, "rigging_job", job_id, get_job, due_date, "done", "rigging_job_not_done"
    ) as job:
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
        jobs_common.link_invoice(
            conn,
            actor,
            "rigging_jobs",
            "rigging_job",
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
        (
            "SELECT j.*, v.name AS vessel_name, c.name AS customer_name "
            "FROM rigging_jobs j JOIN vessels v ON v.id = j.vessel_id "
            "JOIN customers c ON c.id = j.customer_id"
        ),
        jobs_common.require_today(today),
        "j.status = 'scheduled'",
        "j.scheduled_on",
        "j.scheduled_on, j.id",
    )


def rigging_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, and revenue broken down by kind.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use labour plus
    items. Every kind is reported, zero-filled, even with no jobs.
    """
    checked = jobs_common.require_today(today)
    jobs_by_status = jobs_common.status_counts(conn, "rigging_jobs", JOB_STATUSES)
    by_kind = jobs_common.kind_breakdown(
        conn,
        "rigging_jobs",
        JOB_KINDS,
        "j.price_cents + (SELECT COALESCE(SUM(i.quantity * i.unit_cents), 0) "
        "FROM rigging_items i WHERE i.job_id = j.id)",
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
        "overdue_jobs": jobs_common.overdue_count(conn, "rigging_jobs", checked),
        "invoiced_jobs": totals["invoiced_jobs"],
        "invoiced_revenue_cents": totals["invoiced_revenue_cents"],
        "uninvoiced_done_jobs": totals["uninvoiced_done_jobs"],
        "uninvoiced_done_cents": totals["uninvoiced_done_cents"],
    }
