"""Marina services: pump-out, laundry, battery charging, crane lifts.

Each booking is priced per unit at booking time: the marina's default
rate for the kind, unless the office overrides it for that one job. The
crane is the scarce resource, so at most four lifts may be booked on any
calendar day; cancelling a lift frees its slot.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import get_customer, get_vessel

SERVICE_KINDS = ("pump_out", "laundry", "battery_charge", "crane_lift")
SERVICE_STATUSES = ("booked", "done", "cancelled")
SERVICE_UNIT_CENTS = {
    "pump_out": 2500,
    "laundry": 800,
    "battery_charge": 1200,
    "crane_lift": 15000,
}
MAX_CRANE_LIFTS_PER_DAY = 4

_SELECT = (
    "SELECT s.*, c.name AS customer_name, v.name AS vessel_name "
    "FROM service_bookings s JOIN customers c ON c.id = s.customer_id "
    "LEFT JOIN vessels v ON v.id = s.vessel_id"
)


def book_service(
    conn: sqlite3.Connection,
    actor: str,
    *,
    kind: str,
    customer_id: int,
    scheduled_at: str,
    vessel_id: int = 0,
    units: int = 1,
    unit_cents: int = 0,
) -> dict[str, object]:
    """Book one service job; ``unit_cents=0`` takes the default rate."""
    clean_kind = validate.require_choice(kind, "kind", SERVICE_KINDS)
    moment = parse_datetime(scheduled_at, "scheduled_at")
    clean_units = validate.require_positive(units, "units")
    validate.require_non_negative(unit_cents, "unit_cents")
    price = unit_cents or SERVICE_UNIT_CENTS[clean_kind]
    if clean_kind == "crane_lift" and not vessel_id:
        raise ValidationError("vessel_required", "a crane lift requires a vessel")
    stamp = moment.strftime("%Y-%m-%dT%H:%M")
    with store.write_transaction(conn):
        # Re-read inside the lock so the capacity and duplicate checks
        # below cannot race another booking for the same slot.
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if vessel_id:
            vessel = get_vessel(conn, vessel_id)
            if store.as_int(vessel["customer_id"]) != customer_id:
                raise ValidationError(
                    "vessel_customer_mismatch",
                    f"vessel {vessel_id} does not belong to customer {customer_id}",
                )
        store.require_no_clash(
            conn,
            "SELECT id FROM service_bookings WHERE kind = ? AND vessel_id IS ? "
            "AND customer_id = ? AND scheduled_at = ? AND status = 'booked'",
            (clean_kind, vessel_id or None, customer_id, stamp),
            "duplicate_service_booking",
            f"{clean_kind} is already booked at {stamp} (booking {{clash}})",
        )
        if clean_kind == "crane_lift":
            booked = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM service_bookings WHERE kind = 'crane_lift' "
                "AND status = 'booked' AND substr(scheduled_at, 1, 10) = ?",
                (stamp[:10],),
            )
            if booked >= MAX_CRANE_LIFTS_PER_DAY:
                raise ConflictError(
                    "crane_capacity_reached",
                    f"the crane already has {MAX_CRANE_LIFTS_PER_DAY} lifts "
                    f"booked on {stamp[:10]}",
                )
        service_id = store.insert_row(
            conn,
            "INSERT INTO service_bookings (kind, vessel_id, customer_id, "
            "scheduled_at, units, unit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)",
            (
                clean_kind,
                vessel_id or None,
                customer_id,
                stamp,
                clean_units,
                price,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", "service_booking", service_id, clean_kind)
    return get_service(conn, service_id)


def get_service(conn: sqlite3.Connection, service_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _SELECT + " WHERE s.id = ?", service_id, "service_id", "service_booking"
    )


def list_services(
    conn: sqlite3.Connection,
    *,
    kind: str = "",
    status: str = "",
    date: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (kind, "kind", SERVICE_KINDS), (status, "status", SERVICE_STATUSES)
    )
    day = validate.parse_date(date, "date").isoformat() if date else ""
    return store.fetch_all(
        conn,
        _SELECT + " WHERE (? = '' OR s.kind = ?) AND (? = '' OR s.status = ?) "
        "AND (? = '' OR substr(s.scheduled_at, 1, 10) = ?) "
        "ORDER BY s.scheduled_at, s.id LIMIT ?",
        (kind, kind, status, status, day, day, limit),
    )


def transition_service(
    conn: sqlite3.Connection, actor: str, service_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", ("done", "cancelled"))
    with store.write_transaction(conn):
        current = get_service(conn, service_id)
        store.require_state(
            current, "booked", "invalid_service_transition", "service booking", service_id, target
        )
        store.set_status(
            conn, actor, "service_bookings", service_id, target, action=target, detail=""
        )
    return get_service(conn, service_id)


def invoice_service(
    conn: sqlite3.Connection, actor: str, *, service_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for one completed job, exactly once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        service = get_service(conn, service_id)
        store.require_state(service, "done", "service_not_done", "service booking", service_id)
        store.require_not_invoiced(
            service, "service_already_invoiced", "service booking", service_id
        )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(service["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{service['kind']} on {service['scheduled_at']}",
                    store.as_int(service["units"]),
                    store.as_int(service["unit_cents"]),
                )
            ],
        )
        store.mark_invoiced(
            conn, actor, "service_bookings", service_id, store.as_int(invoice["id"])
        )
    return invoice


def services_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Booking counts by status and invoiced revenue by kind and month."""
    counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM service_bookings GROUP BY status", SERVICE_STATUSES
    )
    revenue = store.fetch_all(
        conn,
        "SELECT s.kind AS kind, substr(s.scheduled_at, 1, 7) AS month, "
        "SUM(l.quantity * l.unit_cents) AS revenue_cents "
        "FROM service_bookings s "
        "JOIN invoice_lines l ON l.invoice_id = s.invoiced_invoice_id "
        "GROUP BY s.kind, month ORDER BY month, s.kind",
    )
    return {
        "counts_by_status": counts,
        "revenue_by_kind_month": revenue,
        "total_revenue_cents": sum(store.as_int(row["revenue_cents"]) for row in revenue),
    }
