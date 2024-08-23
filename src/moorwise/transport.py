"""Boat transport: moving a vessel between places by road or water.

A job is booked for one vessel and its owner, quoted up front as whole
kilometres times a per-kilometre rate in integer cents, then moves
booked -> in_transit -> delivered (or booked -> cancelled; a boat
already on the trailer cannot be cancelled out from under the driver).
Only a delivered job can be invoiced, exactly once, at the quoted
distance and rate: the invoice line is ``distance_km`` units at
``rate_cents_per_km``, so the invoiced total always equals the quote
the customer accepted. A zero-rate job (a goodwill move) has nothing
to invoice and is refused rather than billed at zero.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS transport_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    distance_km INTEGER NOT NULL CHECK (distance_km > 0),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'in_transit', 'delivered', 'cancelled')),
    rate_cents_per_km INTEGER NOT NULL CHECK (rate_cents_per_km >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'delivered')
);
CREATE INDEX IF NOT EXISTS transport_jobs_status_scheduled
    ON transport_jobs (status, scheduled_on);
CREATE INDEX IF NOT EXISTS transport_jobs_customer_status
    ON transport_jobs (customer_id, status, scheduled_on);
CREATE INDEX IF NOT EXISTS transport_jobs_vessel_status
    ON transport_jobs (vessel_id, status, scheduled_on);
"""

TRANSPORT_STATUSES = ("booked", "in_transit", "delivered", "cancelled")

_SELECT = (
    "SELECT t.*, v.name AS vessel_name, v.registration AS vessel_registration, "
    "c.name AS customer_name FROM transport_jobs t "
    "JOIN vessels v ON v.id = t.vessel_id "
    "JOIN customers c ON c.id = t.customer_id"
)


def _with_quote(job: dict[str, object]) -> dict[str, object]:
    job["quote_cents"] = store.as_int(job["distance_km"]) * store.as_int(job["rate_cents_per_km"])
    return job


def book_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    customer_id: int,
    origin: str,
    destination: str,
    distance_km: int,
    scheduled_on: str,
    rate_cents_per_km: int,
) -> dict[str, object]:
    """Book a transport job; the returned row carries ``quote_cents``."""
    clean_origin = validate.require_text(origin, "origin")
    clean_destination = validate.require_text(destination, "destination")
    if clean_origin.casefold() == clean_destination.casefold():
        raise ValidationError(
            "same_origin_destination",
            f"origin and destination are both {clean_origin!r}; " "there is nothing to transport",
        )
    validate.require_positive(distance_km, "distance_km")
    validate.require_non_negative(rate_cents_per_km, "rate_cents_per_km")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        if store.as_int(vessel["customer_id"]) != customer_id:
            raise StateError(
                "vessel_customer_mismatch",
                f"vessel {vessel_id} belongs to customer "
                f"{vessel['customer_id']}, not customer {customer_id}",
            )
        job_id = store.insert_row(
            conn,
            "INSERT INTO transport_jobs (vessel_id, customer_id, origin, "
            "destination, distance_km, scheduled_on, status, "
            "rate_cents_per_km, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                clean_origin,
                clean_destination,
                distance_km,
                scheduled.isoformat(),
                rate_cents_per_km,
                store.utc_now(),
            ),
        )
        quote = distance_km * rate_cents_per_km
        store.audit(
            conn,
            actor,
            "book",
            "transport_job",
            job_id,
            f"{vessel['name']} {clean_origin} -> {clean_destination} "
            f"{distance_km}km on {scheduled.isoformat()}, quote {quote} cents",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    found = store.fetch_by_id(conn, _SELECT + " WHERE t.id = ?", job_id, "job_id", "transport_job")
    return _with_quote(found)


def list_jobs(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    customer_id: int = 0,
    vessel_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", TRANSPORT_STATUSES))
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    if vessel_id:
        validate.require_positive(vessel_id, "vessel_id")
    rows = store.fetch_all(
        conn,
        _SELECT + " WHERE (? = '' OR t.status = ?) "
        "AND (? = 0 OR t.customer_id = ?) "
        "AND (? = 0 OR t.vessel_id = ?) "
        "ORDER BY t.scheduled_on, t.id LIMIT ?",
        (status, status, customer_id, customer_id, vessel_id, vessel_id, limit),
    )
    return [_with_quote(row) for row in rows]


def job_quote(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    """The accepted quote for a job: distance times rate, in cents."""
    job = get_job(conn, job_id)
    return {
        "job_id": store.as_int(job["id"]),
        "distance_km": store.as_int(job["distance_km"]),
        "rate_cents_per_km": store.as_int(job["rate_cents_per_km"]),
        "quote_cents": store.as_int(job["quote_cents"]),
    }


def _transition(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    allowed: str,
    target: str,
    action: str,
) -> dict[str, object]:
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job,
            allowed,
            "invalid_transport_transition",
            "transport_job",
            job_id,
            target,
        )
        # transport_jobs is not in store.set_status's allowlist, so the
        # status write is manual here and audited in the same transaction.
        conn.execute("UPDATE transport_jobs SET status = ? WHERE id = ?", (target, job_id))
        store.audit(conn, actor, action, "transport_job", job_id, target)
    return get_job(conn, job_id)


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Mark a booked job as on its way."""
    return _transition(conn, actor, job_id, allowed="booked", target="in_transit", action="start")


def deliver_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Mark an in-transit job delivered; only then can it be invoiced."""
    return _transition(
        conn,
        actor,
        job_id,
        allowed="in_transit",
        target="delivered",
        action="deliver",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a booked job; a job already in transit cannot be cancelled."""
    return _transition(conn, actor, job_id, allowed="booked", target="cancelled", action="cancel")


def invoice_job(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    due_date: str,
) -> dict[str, object]:
    """Invoice a delivered job once, at its quoted distance and rate."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "delivered", "transport_job_not_delivered", "transport_job", job_id
        )
        if job["invoice_id"] is not None:
            raise StateError(
                "transport_job_already_invoiced",
                f"transport_job {job_id} was already invoiced as " f"invoice {job['invoice_id']}",
            )
        if store.as_int(job["quote_cents"]) == 0:
            raise StateError(
                "no_transport_charge",
                f"transport_job {job_id} moved at a zero rate; " "there is nothing to invoice",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(job["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Boat transport {job['vessel_name']} "
                    f"({job['vessel_registration']}) "
                    f"{job['origin']} -> {job['destination']} "
                    f"on {job['scheduled_on']}",
                    store.as_int(job["distance_km"]),
                    store.as_int(job["rate_cents_per_km"]),
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE transport_jobs SET invoice_id = ? WHERE id = ?",
            (invoice_id, job_id),
        )
        store.audit(
            conn,
            actor,
            "invoice",
            "transport_job",
            job_id,
            f"invoice {invoice_id} for {job['quote_cents']} cents",
        )
    return invoice


def transport_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Jobs by status, kilometres moved, pipeline quote, invoiced revenue."""
    counts = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM transport_jobs GROUP BY status",
        TRANSPORT_STATUSES,
    )
    delivered_km = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(distance_km), 0) FROM transport_jobs " "WHERE status = 'delivered'",
    )
    pipeline_cents = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(distance_km * rate_cents_per_km), 0) "
        "FROM transport_jobs WHERE status IN ('booked', 'in_transit')",
    )
    # Revenue and kilometres are summed separately: joining jobs to
    # invoice lines would recount a job's kilometres once per line if
    # its invoice ever gained a second line.
    revenue = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) "
        "FROM transport_jobs t JOIN invoice_lines l "
        "ON l.invoice_id = t.invoice_id",
    )
    invoiced_km = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(distance_km), 0) FROM transport_jobs " "WHERE invoice_id IS NOT NULL",
    )
    return {
        "by_status": counts,
        "delivered_km": delivered_km,
        "pipeline_quote_cents": pipeline_cents,
        "invoiced_jobs": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM transport_jobs WHERE invoice_id IS NOT NULL",
        ),
        "invoiced_revenue_cents": revenue,
        "invoiced_km": invoiced_km,
        # Floored whole cents per invoiced kilometre; None until a job
        # has actually been invoiced, never a fabricated zero rate.
        "revenue_per_km_cents": revenue // invoiced_km if invoiced_km else None,
    }
