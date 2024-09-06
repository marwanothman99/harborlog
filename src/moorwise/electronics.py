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
from datetime import date, datetime, timedelta

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.lockers import add_months
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS electronics_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    device TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (kind IN ('install', 'repair', 'calibrate')),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    warranty_months INTEGER NOT NULL DEFAULT 12
        CHECK (warranty_months >= 0),
    completed_on TEXT,
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'done') = (completed_on IS NOT NULL)),
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS electronics_jobs_status_date
    ON electronics_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS electronics_jobs_vessel_date
    ON electronics_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS electronics_jobs_customer_status
    ON electronics_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS electronics_jobs_kind_status
    ON electronics_jobs (kind, status);
"""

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


def _require_day(day: date | None, field: str = "today") -> date:
    if day is None:
        return date.today()
    if isinstance(day, datetime) or not isinstance(day, date):
        raise ValidationError("invalid_date", f"{field} must be a date (YYYY-MM-DD)")
    return day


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
    job = store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "electronics_job"
    )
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
    rows = store.fetch_all(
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
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job,
            "scheduled",
            "invalid_electronics_job_transition",
            "electronics_job",
            job_id,
            "done",
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute(
            "UPDATE electronics_jobs SET status = 'done', completed_on = ? WHERE id = ?",
            (completed.isoformat(), job_id),
        )
        store.audit(conn, actor, "complete", "electronics_job", job_id, completed.isoformat())
    return get_job(conn, job_id)


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job,
            "scheduled",
            "invalid_electronics_job_transition",
            "electronics_job",
            job_id,
            "cancelled",
        )
        conn.execute("UPDATE electronics_jobs SET status = 'cancelled' WHERE id = ?", (job_id,))
        store.audit(conn, actor, "cancel", "electronics_job", job_id)
    return get_job(conn, job_id)


def warranty_check(
    conn: sqlite3.Connection, job_id: int, on: date | None = None
) -> dict[str, object]:
    """Whether a job's warranty covers ``on`` (default today).

    Coverage is the half-open window ``[completed_on, warranty_until)``;
    the reason distinguishes a job never completed from one whose
    warranty has not started, is running, or has lapsed.
    """
    checked = _require_day(on, "on")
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
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "electronics_job_not_done", "electronics_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "electronics_job_already_invoiced",
                f"electronics_job {job_id} was already invoiced as " f"invoice {job['invoice_id']}",
            )
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_electronics_fee", f"electronics job {job_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Electronics {_KIND_LABELS[str(job['kind'])]} {job['device']} "
                    f"{job['vessel_name']} {job['completed_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE electronics_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id)
        )
        store.audit(conn, actor, "invoice", "electronics_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_day(today)
    rows = store.fetch_all(
        conn,
        "SELECT j.*, v.name AS vessel_name, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM electronics_jobs j JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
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
    checked = _require_day(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM electronics_jobs GROUP BY status", JOB_STATUSES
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
        "JOIN electronics_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        "FROM electronics_jobs j GROUP BY j.kind",
    )
    fields = (
        "jobs",
        "done_jobs",
        "invoiced_jobs",
        "invoiced_revenue_cents",
        "uninvoiced_done_jobs",
        "uninvoiced_done_cents",
    )
    by_kind: dict[str, dict[str, int]] = {kind: dict.fromkeys(fields, 0) for kind in JOB_KINDS}
    for row in kind_rows:
        by_kind[str(row["kind"])] = {field: store.as_int(row[field]) for field in fields}
    in_warranty = 0
    expiring_soon = 0
    horizon = checked + timedelta(days=30)
    for row in store.fetch_all(
        conn,
        "SELECT completed_on, warranty_months FROM electronics_jobs " "WHERE status = 'done'",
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
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM electronics_jobs "
            "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "in_warranty_jobs": in_warranty,
        "warranty_expiring_within_30_days": expiring_soon,
        "invoiced_jobs": sum(entry["invoiced_jobs"] for entry in by_kind.values()),
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_kind.values()
        ),
        "uninvoiced_done_jobs": sum(entry["uninvoiced_done_jobs"] for entry in by_kind.values()),
        "uninvoiced_done_cents": sum(entry["uninvoiced_done_cents"] for entry in by_kind.values()),
    }
