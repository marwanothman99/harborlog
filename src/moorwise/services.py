"""Marina services: pump-out, laundry, battery charging, crane lifts.

Each booking is priced per unit at booking time: the marina's default
rate for the kind, unless the office overrides it for that one job. The
crane is the scarce resource, so at most four lifts may be booked on any
calendar day; cancelling a lift frees its slot.
"""

from __future__ import annotations

import sqlite3

from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import parse_date, require_choice, require_non_negative, require_positive

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS service_bookings (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN
        ('pump_out', 'laundry', 'battery_charge', 'crane_lift')),
    vessel_id INTEGER REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    scheduled_at TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'done', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS service_bookings_kind_time
    ON service_bookings (kind, status, scheduled_at);
"""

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
    clean_kind = require_choice(kind, "kind", SERVICE_KINDS)
    moment = parse_datetime(scheduled_at, "scheduled_at")
    clean_units = require_positive(units, "units")
    require_non_negative(unit_cents, "unit_cents")
    price = unit_cents or SERVICE_UNIT_CENTS[clean_kind]
    if clean_kind == "crane_lift" and not vessel_id:
        raise ValidationError("vessel_required", "a crane lift requires a vessel")
    stamp = moment.strftime("%Y-%m-%dT%H:%M")
    with write_transaction(conn):
        # Re-read inside the lock so the capacity and duplicate checks
        # below cannot race another booking for the same slot.
        customer = get_customer(conn, customer_id)
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active",
                f"customer {customer_id} is {customer['status']}; "
                "services are booked for active customers only",
            )
        if vessel_id:
            vessel = get_vessel(conn, vessel_id)
            if as_int(vessel["customer_id"]) != customer_id:
                raise ValidationError(
                    "vessel_customer_mismatch",
                    f"vessel {vessel_id} does not belong to customer {customer_id}",
                )
        duplicate = conn.execute(
            "SELECT id FROM service_bookings WHERE kind = ? AND vessel_id IS ? "
            "AND customer_id = ? AND scheduled_at = ? AND status = 'booked'",
            (clean_kind, vessel_id or None, customer_id, stamp),
        ).fetchone()
        if duplicate:
            raise ConflictError(
                "duplicate_service_booking",
                f"{clean_kind} is already booked at {stamp} " f"(booking {duplicate[0]})",
            )
        if clean_kind == "crane_lift":
            booked = int(
                conn.execute(
                    "SELECT COUNT(*) FROM service_bookings WHERE kind = 'crane_lift' "
                    "AND status = 'booked' AND substr(scheduled_at, 1, 10) = ?",
                    (stamp[:10],),
                ).fetchone()[0]
            )
            if booked >= MAX_CRANE_LIFTS_PER_DAY:
                raise ConflictError(
                    "crane_capacity_reached",
                    f"the crane already has {MAX_CRANE_LIFTS_PER_DAY} lifts "
                    f"booked on {stamp[:10]}",
                )
        cur = conn.execute(
            "INSERT INTO service_bookings (kind, vessel_id, customer_id, "
            "scheduled_at, units, unit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)",
            (clean_kind, vessel_id or None, customer_id, stamp, clean_units, price, utc_now()),
        )
        service_id = int(cur.lastrowid or 0)
        audit(conn, actor, "book", "service_booking", service_id, clean_kind)
    return get_service(conn, service_id)


def get_service(conn: sqlite3.Connection, service_id: int) -> dict[str, object]:
    require_positive(service_id, "service_id")
    return fetch_one(conn, _SELECT + " WHERE s.id = ?", service_id, "service_booking")


def list_services(
    conn: sqlite3.Connection,
    *,
    kind: str = "",
    status: str = "",
    date: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if kind:
        require_choice(kind, "kind", SERVICE_KINDS)
    if status:
        require_choice(status, "status", SERVICE_STATUSES)
    day = parse_date(date, "date").isoformat() if date else ""
    rows = conn.execute(
        _SELECT + " WHERE (? = '' OR s.kind = ?) AND (? = '' OR s.status = ?) "
        "AND (? = '' OR substr(s.scheduled_at, 1, 10) = ?) "
        "ORDER BY s.scheduled_at, s.id LIMIT ?",
        (kind, kind, status, status, day, day, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_service(
    conn: sqlite3.Connection, actor: str, service_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", ("done", "cancelled"))
    with write_transaction(conn):
        current = get_service(conn, service_id)
        if current["status"] != "booked":
            raise StateError(
                "invalid_service_transition",
                f"service booking {service_id} is {current['status']}; "
                f"only a booked service can become {target}",
            )
        conn.execute("UPDATE service_bookings SET status = ? WHERE id = ?", (target, service_id))
        audit(conn, actor, target, "service_booking", service_id)
    return get_service(conn, service_id)


def invoice_service(
    conn: sqlite3.Connection, actor: str, *, service_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for one completed job, exactly once."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        service = get_service(conn, service_id)
        if service["status"] != "done":
            raise StateError(
                "service_not_done",
                f"service booking {service_id} is {service['status']}; "
                "only a done service can be invoiced",
            )
        if service["invoiced_invoice_id"] is not None:
            raise StateError(
                "service_already_invoiced",
                f"service booking {service_id} was already invoiced as "
                f"invoice {service['invoiced_invoice_id']}",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(service["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{service['kind']} on {service['scheduled_at']}",
                    as_int(service["units"]),
                    as_int(service["unit_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE service_bookings SET invoiced_invoice_id = ? WHERE id = ?",
            (as_int(invoice["id"]), service_id),
        )
        audit(conn, actor, "invoice", "service_booking", service_id)
    return invoice


def services_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Booking counts by status and invoiced revenue by kind and month."""
    counts = {status: 0 for status in SERVICE_STATUSES}
    for row in conn.execute(
        "SELECT status, COUNT(*) FROM service_bookings GROUP BY status"
    ).fetchall():
        counts[str(row[0])] = int(row[1])
    revenue = rows_to_dicts(
        conn.execute(
            "SELECT s.kind AS kind, substr(s.scheduled_at, 1, 7) AS month, "
            "SUM(l.quantity * l.unit_cents) AS revenue_cents "
            "FROM service_bookings s "
            "JOIN invoice_lines l ON l.invoice_id = s.invoiced_invoice_id "
            "GROUP BY s.kind, month ORDER BY month, s.kind"
        ).fetchall()
    )
    return {
        "counts_by_status": counts,
        "revenue_by_kind_month": revenue,
        "total_revenue_cents": sum(as_int(row["revenue_cents"]) for row in revenue),
    }
