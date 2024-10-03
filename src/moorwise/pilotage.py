"""Pilotage: harbour pilots guiding vessels between locations.

A pilot job is booked against a vessel and the customer who will be
billed for it, and the two must agree: the vessel has to belong to
that customer at booking time, so an invoice can never land on the
wrong account because ownership moved after the job was booked. The
fee is fixed when the job is booked and never repriced.

The schema records only the scheduled start, so each booking reserves
the pilot for a fixed two-hour window from that start. Two booked
windows for the same pilot may touch but never overlap; pilot names
are compared case-insensitively with repeated whitespace collapsed,
so ``"  Sam   Pilot "`` and ``"sam pilot"`` are the same person for
clash purposes. Completing or cancelling a job releases the window.

A job is invoiced once, only after completion, as a single-line draft
invoice; a zero-fee job (a courtesy movement, say) completes normally
but has nothing to invoice and is refused rather than raising a zero
invoice.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from moorwise import billing, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer, get_vessel

JOB_STATUSES = ("booked", "completed", "cancelled")
JOB_WINDOW = timedelta(hours=2)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS pilot_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    pilot_name TEXT NOT NULL,
    from_location TEXT NOT NULL,
    to_location TEXT NOT NULL,
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'completed', 'cancelled')),
    fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'completed')
);
CREATE INDEX IF NOT EXISTS pilot_jobs_pilot_time
    ON pilot_jobs (pilot_name, status, scheduled_at);
CREATE INDEX IF NOT EXISTS pilot_jobs_status_time
    ON pilot_jobs (status, scheduled_at);
CREATE INDEX IF NOT EXISTS pilot_jobs_vessel_time
    ON pilot_jobs (vessel_id, scheduled_at);
CREATE INDEX IF NOT EXISTS pilot_jobs_customer_status
    ON pilot_jobs (customer_id, status);
"""

_JOB_SELECT = (
    "SELECT j.*, v.name AS vessel_name, c.name AS customer_name "
    "FROM pilot_jobs j JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _clean_name(value: str, field: str) -> str:
    """Trim and collapse internal whitespace in a display name."""
    return " ".join(validate.require_text(value, field).split())


def _pilot_key(name: str) -> str:
    return _clean_name(name, "pilot_name").casefold()


def book_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    pilot_name: str,
    from_location: str,
    to_location: str,
    scheduled_at: str,
    fee_cents: int,
) -> dict[str, object]:
    """Book a pilot for an active vessel owned by an active customer.

    The pilot's two-hour window from ``scheduled_at`` must not overlap
    another booked window for the same pilot; a window starting
    exactly when the previous one ends is allowed.
    """
    pilot = _clean_name(pilot_name, "pilot_name")
    origin = validate.require_text(from_location, "from_location")
    destination = validate.require_text(to_location, "to_location")
    if origin.casefold() == destination.casefold():
        raise ConflictError(
            "same_from_to_location",
            f"from_location and to_location are the same place: {origin!r}",
        )
    validate.require_non_negative(fee_cents, "fee_cents")
    scheduled = parse_datetime(scheduled_at, "scheduled_at")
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
        # Re-read the pilot's booked jobs inside the write lock so two
        # schedulers cannot both pass the overlap check.
        for row in store.fetch_all(
            conn,
            "SELECT id, pilot_name, scheduled_at FROM pilot_jobs "
            "WHERE status = 'booked' ORDER BY scheduled_at, id",
        ):
            if _pilot_key(str(row["pilot_name"])) != pilot.casefold():
                continue
            other = parse_datetime(str(row["scheduled_at"]), "scheduled_at")
            if scheduled < other + JOB_WINDOW and other < scheduled + JOB_WINDOW:
                raise ConflictError(
                    "pilot_overlap",
                    f"pilot {pilot} already has booked job {row['id']} "
                    f"at {row['scheduled_at']}",
                )
        job_id = store.insert_row(
            conn,
            "INSERT INTO pilot_jobs (vessel_id, customer_id, pilot_name, "
            "from_location, to_location, scheduled_at, status, fee_cents, "
            "invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                pilot,
                origin,
                destination,
                scheduled.strftime("%Y-%m-%dT%H:%M"),
                fee_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "pilot_job",
            job_id,
            f"{pilot} {vessel['name']} {origin} to {destination} "
            f"{scheduled.strftime('%Y-%m-%dT%H:%M')}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _JOB_SELECT + " WHERE j.id = ?", job_id, "job_id", "pilot_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    customer_id: int = 0,
    pilot_name: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", JOB_STATUSES))
    jobs = store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE (? = 0 OR j.vessel_id = ?) AND (? = 0 OR j.customer_id = ?) "
        "AND (? = '' OR j.status = ?) "
        "ORDER BY j.scheduled_at, j.id",
        (vessel_id, vessel_id, customer_id, customer_id, status, status),
    )
    if pilot_name:
        key = _pilot_key(pilot_name)
        jobs = [job for job in jobs if _pilot_key(str(job["pilot_name"])) == key]
    return jobs[:limit]


def _transition_job(
    conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "booked", "invalid_pilot_job_transition", "pilot_job", job_id, target
        )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE pilot_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "pilot_job", job_id)
    return get_job(conn, job_id)


def complete_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Record the movement as done; only then can it be invoiced."""
    return _transition_job(conn, actor, job_id, "completed", "complete")


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a booked job; it is never billed and frees the pilot."""
    return _transition_job(conn, actor, job_id, "cancelled", "cancel")


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a completed job once, at its booked fee, as a draft."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(job, "completed", "pilot_job_not_completed", "pilot_job", job_id)
        # The link column is invoice_id, so store.require_not_invoiced
        # (which reads invoiced_invoice_id) does not apply here.
        if job["invoice_id"] is not None:
            raise StateError(
                "pilot_job_already_invoiced",
                f"pilot_job {job_id} was already invoiced as invoice {job['invoice_id']}",
            )
        fee = store.as_int(job["fee_cents"])
        if fee == 0:
            raise StateError("no_pilotage_fee", f"pilot job {job_id} has a zero fee")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Pilotage {job['vessel_name']} {job['from_location']} "
                    f"to {job['to_location']} {job['scheduled_at']}",
                    1,
                    fee,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE pilot_jobs SET invoice_id = ? WHERE id = ?", (invoice_id, job_id))
        store.audit(conn, actor, "invoice", "pilot_job", job_id, f"invoice {invoice_id}")
    return get_job(conn, job_id)


def pilotage_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Job counts, booked pipeline, and revenue broken down by pilot.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; booked and uninvoiced figures use the
    booked fees. Pilots are grouped by normalised name, so spelling
    variants of one pilot report as a single entry under the first
    spelling recorded.
    """
    jobs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM pilot_jobs GROUP BY status", JOB_STATUSES
    )
    pilot_rows = store.fetch_all(
        conn,
        "SELECT j.pilot_name AS pilot_name, COUNT(*) AS jobs, "
        "SUM(j.status = 'booked') AS booked_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'booked' THEN j.fee_cents "
        "ELSE 0 END), 0) AS booked_fee_cents, "
        "SUM(j.status = 'completed') AS completed_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'completed' AND j.invoice_id IS NULL "
        "THEN 1 ELSE 0 END), 0) AS uninvoiced_completed_jobs, "
        "COALESCE(SUM(CASE WHEN j.status = 'completed' AND j.invoice_id IS NULL "
        "THEN j.fee_cents ELSE 0 END), 0) AS uninvoiced_completed_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN pilot_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.pilot_name = j.pilot_name), 0) AS invoiced_revenue_cents "
        "FROM pilot_jobs j GROUP BY j.pilot_name ORDER BY j.pilot_name",
    )
    by_pilot: dict[str, dict[str, int]] = {}
    display_names: dict[str, str] = {}
    fields = (
        "jobs",
        "booked_jobs",
        "booked_fee_cents",
        "completed_jobs",
        "invoiced_jobs",
        "invoiced_revenue_cents",
        "uninvoiced_completed_jobs",
        "uninvoiced_completed_cents",
    )
    for row in pilot_rows:
        key = _pilot_key(str(row["pilot_name"]))
        display_names.setdefault(key, str(row["pilot_name"]))
        entry = by_pilot.setdefault(display_names[key], dict.fromkeys(fields, 0))
        for field in fields:
            entry[field] += store.as_int(row[field])
    return {
        "jobs_by_status": jobs_by_status,
        "by_pilot": by_pilot,
        "booked_jobs": sum(entry["booked_jobs"] for entry in by_pilot.values()),
        "booked_fee_cents": sum(entry["booked_fee_cents"] for entry in by_pilot.values()),
        "invoiced_jobs": sum(entry["invoiced_jobs"] for entry in by_pilot.values()),
        "invoiced_revenue_cents": sum(
            entry["invoiced_revenue_cents"] for entry in by_pilot.values()
        ),
        "uninvoiced_completed_jobs": sum(
            entry["uninvoiced_completed_jobs"] for entry in by_pilot.values()
        ),
        "uninvoiced_completed_cents": sum(
            entry["uninvoiced_completed_cents"] for entry in by_pilot.values()
        ),
    }
