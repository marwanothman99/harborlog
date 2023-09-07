"""Clubhouse and venue event bookings.

A venue is booked for a half-open window ``[starts_at, ends_at)``, so an
event ending at 18:00 and another starting at 18:00 do not clash. Billing
is per started hour: a 90-minute event bills two hours.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS venues (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event_bookings (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    guests INTEGER NOT NULL CHECK (guests > 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_at > starts_at)
);
CREATE INDEX IF NOT EXISTS event_bookings_venue_time
    ON event_bookings (venue_id, status, starts_at);
"""

VENUE_STATUSES = ("available", "maintenance", "closed")
EVENT_STATUSES = ("booked", "cancelled", "completed")
MAX_EVENT = timedelta(hours=12)


def create_venue(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    hourly_cents: int,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    clean_name = require_text(name, "name")
    require_positive(capacity, "capacity")
    require_non_negative(hourly_cents, "hourly_cents")
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM venues WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError("duplicate_venue_code", f"venue code {clean_code} is taken")
        cur = conn.execute(
            "INSERT INTO venues (code, name, capacity, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, 'available', ?)",
            (clean_code, clean_name, capacity, hourly_cents, utc_now()),
        )
        venue_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "venue", venue_id, clean_code)
    return get_venue(conn, venue_id)


def get_venue(conn: sqlite3.Connection, venue_id: int) -> dict[str, object]:
    require_positive(venue_id, "venue_id")
    return fetch_one(conn, "SELECT * FROM venues WHERE id = ?", venue_id, "venue")


def list_venues(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", VENUE_STATUSES)
    rows = conn.execute(
        "SELECT * FROM venues WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_venue_status(
    conn: sqlite3.Connection, actor: str, venue_id: int, status: str
) -> dict[str, object]:
    require_choice(status, "status", VENUE_STATUSES)
    with write_transaction(conn):
        get_venue(conn, venue_id)
        if status != "available":
            now = datetime.now().strftime("%Y-%m-%dT%H:%M")
            booked = int(
                conn.execute(
                    "SELECT COUNT(*) FROM event_bookings WHERE venue_id = ? "
                    "AND status = 'booked' AND ends_at > ?",
                    (venue_id, now),
                ).fetchone()[0]
            )
            if booked:
                raise StateError(
                    "venue_has_future_events",
                    f"venue {venue_id} has {booked} current/future booked event(s)",
                )
        conn.execute("UPDATE venues SET status = ? WHERE id = ?", (status, venue_id))
        audit(conn, actor, "status", "venue", venue_id, status)
    return get_venue(conn, venue_id)


def book_event(
    conn: sqlite3.Connection,
    actor: str,
    *,
    venue_id: int,
    customer_id: int,
    title: str,
    starts_at: str,
    ends_at: str,
    guests: int,
) -> dict[str, object]:
    clean_title = require_text(title, "title")
    require_positive(guests, "guests")
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError("invalid_event_interval", "ends_at must be after starts_at")
    if end - start > MAX_EVENT:
        raise ValidationError("event_too_long", "events are at most 12 hours")
    with write_transaction(conn):
        venue = get_venue(conn, venue_id)
        customer = get_customer(conn, customer_id)
        if venue["status"] != "available":
            raise StateError("venue_not_available", f"venue {venue['code']} is {venue['status']}")
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active", f"customer {customer_id} is {customer['status']}"
            )
        if guests > as_int(venue["capacity"]):
            raise ValidationError(
                "guests_exceed_capacity",
                f"{guests} guests exceed venue capacity {venue['capacity']}",
            )
        clash = conn.execute(
            "SELECT id FROM event_bookings WHERE venue_id = ? AND status = 'booked' "
            "AND starts_at < ? AND ? < ends_at ORDER BY starts_at LIMIT 1",
            (venue_id, ends_at, starts_at),
        ).fetchone()
        if clash:
            raise ConflictError(
                "venue_occupied",
                f"venue {venue['code']} already has event {clash[0]} in that window",
            )
        cur = conn.execute(
            "INSERT INTO event_bookings (venue_id, customer_id, title, starts_at, "
            "ends_at, guests, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)",
            (venue_id, customer_id, clean_title, starts_at, ends_at, guests, utc_now()),
        )
        event_id = int(cur.lastrowid or 0)
        audit(conn, actor, "book", "event_booking", event_id, clean_title)
    return get_event(conn, event_id)


def get_event(conn: sqlite3.Connection, event_id: int) -> dict[str, object]:
    require_positive(event_id, "event_id")
    return fetch_one(
        conn,
        "SELECT e.*, v.code AS venue_code, v.hourly_cents AS hourly_cents, "
        "c.name AS customer_name FROM event_bookings e "
        "JOIN venues v ON v.id = e.venue_id JOIN customers c ON c.id = e.customer_id "
        "WHERE e.id = ?",
        event_id,
        "event_booking",
    )


def list_events(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", EVENT_STATUSES)
    rows = conn.execute(
        "SELECT e.*, v.code AS venue_code, c.name AS customer_name "
        "FROM event_bookings e JOIN venues v ON v.id = e.venue_id "
        "JOIN customers c ON c.id = e.customer_id "
        "WHERE (? = '' OR e.status = ?) ORDER BY e.starts_at, e.id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_event(
    conn: sqlite3.Connection, actor: str, event_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", ("cancelled", "completed"))
    with write_transaction(conn):
        current = get_event(conn, event_id)
        if current["status"] != "booked":
            raise StateError(
                "invalid_event_transition",
                f"event {event_id} is {current['status']}; cannot become {target}",
            )
        conn.execute("UPDATE event_bookings SET status = ? WHERE id = ?", (target, event_id))
        audit(conn, actor, target, "event_booking", event_id)
    return get_event(conn, event_id)


def invoice_event(
    conn: sqlite3.Connection, actor: str, *, event_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour; a completed event invoices once."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        event = get_event(conn, event_id)
        if event["status"] != "completed":
            raise StateError(
                "event_not_completed",
                f"event {event_id} is {event['status']}; only completed events invoice",
            )
        if event["invoiced_invoice_id"] is not None:
            raise StateError(
                "event_already_invoiced",
                f"event {event_id} was already invoiced as {event['invoiced_invoice_id']}",
            )
        start = parse_datetime(str(event["starts_at"]), "starts_at")
        end = parse_datetime(str(event["ends_at"]), "ends_at")
        minutes = int((end - start).total_seconds()) // 60
        hours = -(-minutes // 60)
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(event["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Event {event['title']} at {event['venue_code']} "
                    f"{event['starts_at']}..{event['ends_at']}",
                    hours,
                    as_int(event["hourly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE event_bookings SET invoiced_invoice_id = ? WHERE id = ?",
            (as_int(invoice["id"]), event_id),
        )
        audit(conn, actor, "invoice", "event_booking", event_id)
    return invoice


def events_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = {
        str(row[0]): int(row[1])
        for row in conn.execute(
            "SELECT status, COUNT(*) FROM event_bookings GROUP BY status"
        ).fetchall()
    }
    revenue_rows = conn.execute(
        "SELECT substr(e.starts_at, 1, 7) AS month, "
        "SUM(l.quantity * l.unit_cents) AS revenue_cents "
        "FROM event_bookings e JOIN invoice_lines l "
        "ON l.invoice_id = e.invoiced_invoice_id "
        "GROUP BY month ORDER BY month"
    ).fetchall()
    return {
        "booked": counts.get("booked", 0),
        "completed": counts.get("completed", 0),
        "cancelled": counts.get("cancelled", 0),
        "revenue_by_month": [
            {"month": str(row[0]), "revenue_cents": int(row[1] or 0)} for row in revenue_rows
        ],
    }
