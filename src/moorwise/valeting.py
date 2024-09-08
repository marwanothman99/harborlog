"""Boat valeting: wash, polish, and detailing packages booked per vessel.

A package is a priced menu item (a basic wash, a full detail) with a
nominal duration in tenths of an hour, so half-hour jobs stay exact
integers. Booking a job snapshots the package price onto the job:
repricing the package afterwards never changes what an already
booked customer owes. The vessel must belong to the billed customer
at booking time, so an invoice can never land on the wrong account
because ownership moved after the job was scheduled. A job is
invoiced once, only after completion, as a single-line draft
invoice at the snapshot price; a zero-price job (a courtesy wash,
say) completes normally but has nothing to invoice and is refused
rather than raising a zero invoice. Cancelling frees the vessel,
package, and date for a replacement booking.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import billing, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

JOB_STATUSES = ("scheduled", "done", "cancelled")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS valeting_packages (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    hours_x10 INTEGER NOT NULL CHECK (hours_x10 > 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS valeting_jobs (
    id INTEGER PRIMARY KEY,
    package_id INTEGER NOT NULL REFERENCES valeting_packages(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX IF NOT EXISTS valeting_jobs_status_date
    ON valeting_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS valeting_jobs_vessel_date
    ON valeting_jobs (vessel_id, scheduled_on);
CREATE INDEX IF NOT EXISTS valeting_jobs_customer_status
    ON valeting_jobs (customer_id, status);
CREATE INDEX IF NOT EXISTS valeting_jobs_package_status
    ON valeting_jobs (package_id, status);
"""

_JOB_SELECT = (
    "SELECT j.*, p.code AS package_code, p.name AS package_name, "
    "p.hours_x10 AS package_hours_x10, v.name AS vessel_name, "
    "c.name AS customer_name "
    "FROM valeting_jobs j "
    "JOIN valeting_packages p ON p.id = j.package_id "
    "JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _require_today(today: date | None) -> date:
    if today is None:
        return date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def create_package(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    price_cents: int,
    hours_x10: int,
) -> dict[str, object]:
    """Add a valeting package to the menu; codes are unique."""
    checked_code = validate.require_code(code, "code")
    checked_name = validate.require_text(name, "name")
    validate.require_non_negative(price_cents, "price_cents")
    validate.require_positive(hours_x10, "hours_x10")
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(
            conn, "SELECT id FROM valeting_packages WHERE code = ?", (checked_code,)
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_valeting_package_code",
                f"valeting package code {checked_code} already exists (package {clash[0]})",
            )
        package_id = store.insert_row(
            conn,
            "INSERT INTO valeting_packages (code, name, price_cents, hours_x10, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (checked_code, checked_name, price_cents, hours_x10, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "create",
            "valeting_package",
            package_id,
            f"{checked_code} {checked_name} {price_cents} cents",
        )
    return get_package(conn, package_id)


def get_package(conn: sqlite3.Connection, package_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM valeting_packages WHERE id = ?",
        package_id,
        "package_id",
        "valeting_package",
    )


def list_packages(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM valeting_packages ORDER BY code LIMIT ?", (limit,))


def set_package_price(
    conn: sqlite3.Connection, actor: str, package_id: int, price_cents: int
) -> dict[str, object]:
    """Reprice a package; jobs already booked keep their snapshot."""
    validate.require_non_negative(price_cents, "price_cents")
    with store.write_transaction(conn):
        package = get_package(conn, package_id)
        conn.execute(
            "UPDATE valeting_packages SET price_cents = ? WHERE id = ?",
            (price_cents, package_id),
        )
        store.audit(
            conn,
            actor,
            "price",
            "valeting_package",
            package_id,
            f"{package['code']} {package['price_cents']} -> {price_cents} cents",
        )
    return get_package(conn, package_id)


def book_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    package_id: int,
    vessel_id: int,
    customer_id: int,
    scheduled_on: str,
) -> dict[str, object]:
    """Book a valeting job, snapshotting the package price.

    The vessel must be active and owned by an active customer. A
    second still-scheduled booking of the same package for the same
    vessel on the same day is a double booking and is refused; a
    different package that day, or a cancelled/completed booking,
    does not block.
    """
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        package = get_package(conn, package_id)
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
            "SELECT id FROM valeting_jobs WHERE vessel_id = ? AND package_id = ? "
            "AND scheduled_on = ? AND status = 'scheduled'",
            (vessel_id, package_id, scheduled.isoformat()),
            "duplicate_valeting_job",
            f"vessel {vessel_id} already has a scheduled {package['code']} "
            f"valeting job on {scheduled.isoformat()} (job {{clash}})",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO valeting_jobs (package_id, vessel_id, customer_id, "
            "scheduled_on, status, price_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, 'scheduled', ?, NULL, ?)",
            (
                package_id,
                vessel_id,
                customer_id,
                scheduled.isoformat(),
                store.as_int(package["price_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "valeting_job",
            job_id,
            f"{package['code']} {vessel['name']} {scheduled.isoformat()}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "valeting_job"
    )


def list_jobs(
    conn: sqlite3.Connection,
    *,
    package_id: int = 0,
    vessel_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.package_id = ?) AND (? = 0 OR j.vessel_id = ?) "
        "AND (? = 0 OR j.customer_id = ?) AND (? = '' OR j.status = ?) "
        "ORDER BY j.scheduled_on, j.id LIMIT ?",
        (
            package_id,
            package_id,
            vessel_id,
            vessel_id,
            customer_id,
            customer_id,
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
            job,
            "scheduled",
            "invalid_valeting_job_transition",
            "valeting_job",
            job_id,
            target,
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE valeting_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "valeting_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the valeting as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "done", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a scheduled job; it is never billed and frees the slot."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its snapshot price, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "done", "valeting_job_not_done", "valeting_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "valeting_job_already_invoiced",
                f"valeting_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        price = store.as_int(job["price_cents"])
        if price == 0:
            raise StateError("no_valeting_fee", f"valeting job {job_id} has a zero price")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Valeting {job['package_name']} "
                    f"{job['vessel_name']} {job['scheduled_on']}",
                    1,
                    price,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE valeting_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "valeting_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Scheduled jobs whose date is strictly before ``today``, oldest first."""
    checked = _require_today(today)
    return store.fetch_all(
        conn,
        "SELECT j.*, p.code AS package_code, p.name AS package_name, "
        "v.name AS vessel_name, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(j.scheduled_on) AS INTEGER) AS days_overdue "
        "FROM valeting_jobs j "
        "JOIN valeting_packages p ON p.id = j.package_id "
        "JOIN vessels v ON v.id = j.vessel_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.status = 'scheduled' AND j.scheduled_on < ? "
        "ORDER BY j.scheduled_on, j.id",
        (checked.isoformat(), checked.isoformat()),
    )


def valeting_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Job counts, overdue jobs, and revenue broken down by package.

    Every package is reported, zero-filled, even with no jobs at
    all. Invoiced revenue is summed from the invoice lines jobs
    link to, so a voided or repriced invoice is reflected as billed
    rather than as originally quoted; uninvoiced figures use the
    snapshot prices booked on the jobs.
    """
    checked = _require_today(today)
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM valeting_jobs GROUP BY status", JOB_STATUSES
    )
    package_rows = store.fetch_all(
        conn,
        "SELECT p.id AS package_id, p.code AS code, p.name AS name, "
        "COUNT(j.id) AS jobs, "
        "COALESCE(SUM(j.status = 'done'), 0) AS done_jobs, "
        "COALESCE(SUM(j.invoice_id IS NOT NULL), 0) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_done_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'done' AND j.invoice_id IS NULL "
        "THEN j.price_cents ELSE 0 END), 0) AS uninvoiced_done_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN valeting_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.package_id = p.id), 0) AS invoiced_revenue_cents "
        "FROM valeting_packages p "
        "LEFT JOIN valeting_jobs j ON j.package_id = p.id "
        "GROUP BY p.id ORDER BY p.code",
    )
    by_package: list[dict[str, object]] = []
    for row in package_rows:
        entry: dict[str, object] = {
            "package_id": store.as_int(row["package_id"]),
            "code": str(row["code"]),
            "name": str(row["name"]),
        }
        for field in (
            "jobs",
            "done_jobs",
            "invoiced_jobs",
            "invoiced_revenue_cents",
            "uninvoiced_done_jobs",
            "uninvoiced_done_cents",
        ):
            entry[field] = store.as_int(row[field])
        by_package.append(entry)

    def total(field: str) -> int:
        return sum(store.as_int(entry[field]) for entry in by_package)

    return {
        "jobs_by_status": jobs_by_status,
        "by_package": by_package,
        "overdue_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM valeting_jobs " "WHERE status = 'scheduled' AND scheduled_on < ?",
            (checked.isoformat(),),
        ),
        "invoiced_jobs": total("invoiced_jobs"),
        "invoiced_revenue_cents": total("invoiced_revenue_cents"),
        "uninvoiced_done_jobs": total("uninvoiced_done_jobs"),
        "uninvoiced_done_cents": total("uninvoiced_done_cents"),
    }
