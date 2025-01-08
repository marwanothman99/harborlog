"""Towage: moving a vessel under tow behind a named tug.

A tow is booked for one vessel and its owner, quoted up front as whole
kilometres times a per-kilometre rate in integer cents, then moves
booked -> in_tow -> delivered (or booked -> cancelled; a vessel already
under tow cannot be cancelled out from behind the tug). A tug can work
only one tow a day and a vessel can be towed only once a day, so two
bookings for the same tug or the same vessel on the same date clash
while either is still booked or in tow; cancelling or delivering frees
the day. Only a delivered tow can be invoiced, exactly once, at the
quoted distance and rate: the invoice line is ``distance_km`` units at
``rate_cents_per_km``, so the invoiced total always equals the quote
the customer accepted. A zero-rate tow (a goodwill move across the
harbour, say) has nothing to invoice and is refused rather than billed
at zero.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import jobs_common, store, validate
from moorwise.errors import StateError, ValidationError

TOW_STATUSES = ("booked", "in_tow", "delivered", "cancelled")

_SELECT = (
    "SELECT t.*, v.name AS vessel_name, v.registration AS vessel_registration, "
    "c.name AS customer_name FROM tow_jobs t "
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
    tug_name: str,
    origin: str,
    destination: str,
    distance_km: int,
    scheduled_on: str,
    rate_cents_per_km: int,
) -> dict[str, object]:
    """Book a tow; the returned row carries ``quote_cents``."""
    clean_tug = validate.require_text(tug_name, "tug_name")
    clean_origin = validate.require_text(origin, "origin")
    clean_destination = validate.require_text(destination, "destination")
    if clean_origin.casefold() == clean_destination.casefold():
        raise ValidationError(
            "same_origin_destination",
            f"origin and destination are both {clean_origin!r}; there is nothing to tow",
        )
    validate.require_positive(distance_km, "distance_km")
    validate.require_non_negative(rate_cents_per_km, "rate_cents_per_km")
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    with store.write_transaction(conn):
        vessel = jobs_common.require_owned_vessel(
            conn, vessel_id, customer_id, customer_first=True, mismatch_error=StateError
        )
        # One tow a day per tug and per vessel: the clash probes run
        # inside the write transaction so two bookings racing for the
        # same tug cannot both slip through.
        store.require_no_clash(
            conn,
            "SELECT id FROM tow_jobs WHERE tug_name = ? COLLATE NOCASE "
            "AND scheduled_on = ? AND status IN ('booked', 'in_tow')",
            (clean_tug, scheduled.isoformat()),
            "tug_already_booked",
            f"tug {clean_tug} already has tow_job {{clash}} on {scheduled.isoformat()}",
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM tow_jobs WHERE vessel_id = ? "
            "AND scheduled_on = ? AND status IN ('booked', 'in_tow')",
            (vessel_id, scheduled.isoformat()),
            "vessel_already_booked_tow",
            f"vessel {vessel_id} already has tow_job {{clash}} on {scheduled.isoformat()}",
        )
        job_id = store.insert_row(
            conn,
            "INSERT INTO tow_jobs (vessel_id, customer_id, tug_name, origin, "
            "destination, distance_km, scheduled_on, status, "
            "rate_cents_per_km, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', ?, NULL, ?)",
            (
                vessel_id,
                customer_id,
                clean_tug,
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
            "tow_job",
            job_id,
            f"{clean_tug} towing {vessel['name']} {clean_origin} -> "
            f"{clean_destination} {distance_km}km on {scheduled.isoformat()}, "
            f"quote {quote} cents",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    found = jobs_common.get_record(conn, _SELECT, job_id, "job_id", "tow_job", alias="t")
    return _with_quote(found)


def list_jobs(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    customer_id: int = 0,
    vessel_id: int = 0,
    tug_name: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", TOW_STATUSES))
    if customer_id:
        validate.require_positive(customer_id, "customer_id")
    if vessel_id:
        validate.require_positive(vessel_id, "vessel_id")
    clean_tug = tug_name.strip()
    rows = store.fetch_all(
        conn,
        _SELECT + " WHERE (? = '' OR t.status = ?) "
        "AND (? = 0 OR t.customer_id = ?) "
        "AND (? = 0 OR t.vessel_id = ?) "
        "AND (? = '' OR t.tug_name = ? COLLATE NOCASE) "
        "ORDER BY t.scheduled_on, t.id LIMIT ?",
        (
            status,
            status,
            customer_id,
            customer_id,
            vessel_id,
            vessel_id,
            clean_tug,
            clean_tug,
            limit,
        ),
    )
    return [_with_quote(row) for row in rows]


def job_quote(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    """The accepted quote for a tow: distance times rate, in cents."""
    job = get_job(conn, job_id)
    return {
        "job_id": store.as_int(job["id"]),
        "tug_name": str(job["tug_name"]),
        "distance_km": store.as_int(job["distance_km"]),
        "rate_cents_per_km": store.as_int(job["rate_cents_per_km"]),
        "quote_cents": store.as_int(job["quote_cents"]),
    }


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Take a booked tow under way."""
    return jobs_common.transition(
        conn,
        actor,
        "tow_jobs",
        "tow_job",
        job_id,
        get_job,
        "booked",
        "in_tow",
        "start",
        code="invalid_tow_transition",
        detail="in_tow",
    )


def deliver_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Mark an in-tow job delivered; only then can it be invoiced."""
    return jobs_common.transition(
        conn,
        actor,
        "tow_jobs",
        "tow_job",
        job_id,
        get_job,
        "in_tow",
        "delivered",
        "deliver",
        code="invalid_tow_transition",
        detail="delivered",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel a booked tow; a vessel already in tow cannot be cancelled."""
    return jobs_common.transition(
        conn,
        actor,
        "tow_jobs",
        "tow_job",
        job_id,
        get_job,
        "booked",
        "cancelled",
        "cancel",
        code="invalid_tow_transition",
        detail="cancelled",
    )


def invoice_job(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    due_date: str,
) -> dict[str, object]:
    """Invoice a delivered tow once, at its quoted distance and rate."""
    with jobs_common.invoicing(
        conn, "tow_job", job_id, get_job, due_date, "delivered", "tow_job_not_delivered"
    ) as job:
        if store.as_int(job["quote_cents"]) == 0:
            raise StateError(
                "no_towage_charge",
                f"tow_job {job_id} moved at a zero rate; there is nothing to invoice",
            )
        invoice = jobs_common.link_invoice(
            conn,
            actor,
            "tow_jobs",
            "tow_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            [
                (
                    f"Towage by {job['tug_name']}: {job['vessel_name']} "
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


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Booked tows whose scheduled day has passed, oldest first."""
    rows = jobs_common.overdue_records(
        conn,
        _SELECT,
        jobs_common.require_today(today),
        "t.status = 'booked'",
        "t.scheduled_on",
        "t.scheduled_on, t.id",
    )
    return [_with_quote(row) for row in rows]


def towage_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Jobs by status, kilometres towed, pipeline quote, invoiced revenue."""
    counts = jobs_common.status_counts(conn, "tow_jobs", TOW_STATUSES)
    delivered_km = jobs_common.aggregate(
        conn, "tow_jobs", "COALESCE(SUM(distance_km), 0)", "WHERE status = 'delivered'"
    )
    pipeline_cents = jobs_common.aggregate(
        conn,
        "tow_jobs",
        "COALESCE(SUM(distance_km * rate_cents_per_km), 0)",
        "WHERE status IN ('booked', 'in_tow')",
    )
    # Revenue and kilometres are summed separately: joining jobs to
    # invoice lines would recount a job's kilometres once per line if
    # its invoice ever gained a second line.
    revenue = jobs_common.invoiced_revenue(conn, "tow_jobs")
    invoiced_km = jobs_common.aggregate(
        conn, "tow_jobs", "COALESCE(SUM(distance_km), 0)", "WHERE invoice_id IS NOT NULL"
    )
    by_tug = store.fetch_all(
        conn,
        "SELECT tug_name, COUNT(*) AS jobs, "
        "COALESCE(SUM(CASE WHEN status = 'delivered' THEN distance_km END), 0) "
        "AS delivered_km, "
        "COALESCE(SUM(CASE WHEN status IN ('booked', 'in_tow') "
        "THEN distance_km * rate_cents_per_km END), 0) AS pipeline_quote_cents "
        "FROM tow_jobs GROUP BY tug_name COLLATE NOCASE ORDER BY tug_name COLLATE NOCASE",
        (),
    )
    return {
        "by_status": counts,
        "delivered_km": delivered_km,
        "pipeline_quote_cents": pipeline_cents,
        "invoiced_jobs": jobs_common.invoiced_count(conn, "tow_jobs"),
        "invoiced_revenue_cents": revenue,
        "invoiced_km": invoiced_km,
        # Floored whole cents per invoiced kilometre; None until a tow
        # has actually been invoiced, never a fabricated zero rate.
        "revenue_per_km_cents": revenue // invoiced_km if invoiced_km else None,
        "by_tug": by_tug,
    }
