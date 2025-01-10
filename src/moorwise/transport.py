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

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError, ValidationError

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
        vessel = jobs_common.require_owned_vessel(
            conn, vessel_id, customer_id, customer_first=True, mismatch_error=StateError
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
    found = jobs_common.get_record(conn, _SELECT, job_id, "job_id", "transport_job", alias="t")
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
    rows = jobs_common.list_filtered(
        conn,
        _SELECT,
        [("t.status", status), ("t.customer_id", customer_id), ("t.vessel_id", vessel_id)],
        "t.scheduled_on, t.id",
        limit,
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


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Mark a booked job as on its way."""
    return jobs_common.transition(
        conn,
        actor,
        "transport_jobs",
        "transport_job",
        job_id,
        get_job,
        "booked",
        "in_transit",
        "start",
        code="invalid_transport_transition",
        detail="in_transit",
    )


def deliver_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Mark an in-transit job delivered; only then can it be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "transport_jobs",
        "transport_job",
        job_id,
        get_job,
        "in_transit",
        "delivered",
        "deliver",
        code="invalid_transport_transition",
        detail="delivered",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a booked job; a job already in transit cannot be cancelled."""
    return jobs_common.transition(
        conn,
        actor,
        "transport_jobs",
        "transport_job",
        job_id,
        get_job,
        "booked",
        "cancelled",
        "cancel",
        code="invalid_transport_transition",
        detail="cancelled",
    )


def invoice_job(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    due_date: str,
) -> dict[str, object]:
    """Invoice a delivered job once, at its quoted distance and rate."""
    with jobs_common.invoicing(
        conn, "transport_job", job_id, get_job, due_date, "delivered", "transport_job_not_delivered"
    ) as job:
        if store.as_int(job["quote_cents"]) == 0:
            raise StateError(
                "no_transport_charge",
                f"transport_job {job_id} moved at a zero rate; " "there is nothing to invoice",
            )
        invoice = jobs_common.link_invoice(
            conn,
            actor,
            "transport_jobs",
            "transport_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [
                (
                    f"Boat transport {job['vessel_name']} "
                    f"({job['vessel_registration']}) "
                    f"{job['origin']} -> {job['destination']} "
                    f"on {job['scheduled_on']}",
                    store.as_int(job["distance_km"]),
                    store.as_int(job["rate_cents_per_km"]),
                )
            ],
            audit_detail=lambda invoice_id: f"invoice {invoice_id} for {job['quote_cents']} cents",
        )
    return invoice


def transport_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Jobs by status, kilometres moved, pipeline quote, invoiced revenue."""
    counts = jobs_common.status_counts(conn, "transport_jobs", TRANSPORT_STATUSES)
    delivered_km = jobs_common.aggregate(
        conn, "transport_jobs", "COALESCE(SUM(distance_km), 0)", "WHERE status = 'delivered'"
    )
    pipeline_cents = jobs_common.aggregate(
        conn,
        "transport_jobs",
        "COALESCE(SUM(distance_km * rate_cents_per_km), 0)",
        "WHERE status IN ('booked', 'in_transit')",
    )
    # Revenue and kilometres are summed separately: joining jobs to
    # invoice lines would recount a job's kilometres once per line if
    # its invoice ever gained a second line.
    revenue = jobs_common.invoiced_revenue(conn, "transport_jobs")
    invoiced_km = jobs_common.aggregate(
        conn, "transport_jobs", "COALESCE(SUM(distance_km), 0)", "WHERE invoice_id IS NOT NULL"
    )
    return {
        "by_status": counts,
        "delivered_km": delivered_km,
        "pipeline_quote_cents": pipeline_cents,
        "invoiced_jobs": jobs_common.invoiced_count(conn, "transport_jobs"),
        "invoiced_revenue_cents": revenue,
        "invoiced_km": invoiced_km,
        # Floored whole cents per invoiced kilometre; None until a job
        # has actually been invoiced, never a fabricated zero rate.
        "revenue_per_km_cents": revenue // invoiced_km if invoiced_km else None,
    }
