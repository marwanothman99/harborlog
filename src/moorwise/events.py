"""Clubhouse and venue event bookings.

A venue is booked for a half-open window ``[starts_at, ends_at)``, so an
event ending at 18:00 and another starting at 18:00 do not clash. Billing
is per started hour: a 90-minute event bills two hours.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer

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
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    with store.write_transaction(conn):
        store.require_unique(conn, "venues", "code", clean_code, "duplicate_venue_code")
        venue_id = store.insert_row(
            conn,
            "INSERT INTO venues (code, name, capacity, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, 'available', ?)",
            (clean_code, clean_name, capacity, hourly_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "venue", venue_id, clean_code)
    return get_venue(conn, venue_id)


def get_venue(conn: sqlite3.Connection, venue_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM venues WHERE id = ?", venue_id, "venue_id", "venue"
    )


def list_venues(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", VENUE_STATUSES))
    query = "SELECT * FROM venues WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?"
    return store.fetch_all(conn, query, (status, status, limit))


def set_venue_status(
    conn: sqlite3.Connection,
    actor: str,
    venue_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", VENUE_STATUSES)
    with store.write_transaction(conn):
        get_venue(conn, venue_id)
        if status != "available":
            moment = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M")
            booked = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM event_bookings WHERE venue_id = ? "
                "AND status = 'booked' AND ends_at > ?",
                (venue_id, moment),
            )
            if booked:
                raise StateError(
                    "venue_has_future_events",
                    f"venue {venue_id} has {booked} current/future booked event(s)",
                )
        store.set_status(conn, actor, "venues", venue_id, status)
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
    clean_title = validate.require_text(title, "title")
    validate.require_positive(guests, "guests")
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError("invalid_event_interval", "ends_at must be after starts_at")
    if end - start > MAX_EVENT:
        raise ValidationError("event_too_long", "events are at most 12 hours")
    with store.write_transaction(conn):
        venue = get_venue(conn, venue_id)
        customer = get_customer(conn, customer_id)
        store.require_state(venue, "available", "venue_not_available", "venue", venue["code"])
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if guests > store.as_int(venue["capacity"]):
            raise ValidationError(
                "guests_exceed_capacity",
                f"{guests} guests exceed venue capacity {venue['capacity']}",
            )
        store.require_no_clash(
            conn,
            "SELECT id FROM event_bookings WHERE venue_id = ? AND status = 'booked' "
            "AND starts_at < ? AND ? < ends_at ORDER BY starts_at LIMIT 1",
            (venue_id, ends_at, starts_at),
            "venue_occupied",
            f"venue {venue['code']} already has event {{clash}} in that window",
        )
        event_id = store.insert_row(
            conn,
            "INSERT INTO event_bookings (venue_id, customer_id, title, starts_at, "
            "ends_at, guests, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)",
            (venue_id, customer_id, clean_title, starts_at, ends_at, guests, store.utc_now()),
        )
        store.audit(conn, actor, "book", "event_booking", event_id, clean_title)
    return get_event(conn, event_id)


def get_event(conn: sqlite3.Connection, event_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT e.*, v.code AS venue_code, v.hourly_cents AS hourly_cents, "
        "c.name AS customer_name FROM event_bookings e "
        "JOIN venues v ON v.id = e.venue_id JOIN customers c ON c.id = e.customer_id "
        "WHERE e.id = ?",
        event_id,
        "event_id",
        "event_booking",
    )


def list_events(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", EVENT_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT e.*, v.code AS venue_code, c.name AS customer_name "
        "FROM event_bookings e JOIN venues v ON v.id = e.venue_id "
        "JOIN customers c ON c.id = e.customer_id "
        "WHERE (? = '' OR e.status = ?) ORDER BY e.starts_at, e.id LIMIT ?",
        (status, status, limit),
    )


def transition_event(
    conn: sqlite3.Connection, actor: str, event_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", ("cancelled", "completed"))
    with store.write_transaction(conn):
        current = get_event(conn, event_id)
        store.require_state(
            current, "booked", "invalid_event_transition", "event", event_id, target
        )
        store.set_status(conn, actor, "event_bookings", event_id, target, action=target, detail="")
    return get_event(conn, event_id)


def invoice_event(
    conn: sqlite3.Connection, actor: str, *, event_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour; a completed event invoices once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        event = get_event(conn, event_id)
        store.require_state(event, "completed", "event_not_completed", "event", event_id)
        store.require_not_invoiced(event, "event_already_invoiced", "event", event_id)
        start = parse_datetime(str(event["starts_at"]), "starts_at")
        end = parse_datetime(str(event["ends_at"]), "ends_at")
        minutes = int((end - start).total_seconds()) // 60
        hours = -(-minutes // 60)
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(event["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Event {event['title']} at {event['venue_code']} "
                    f"{event['starts_at']}..{event['ends_at']}",
                    hours,
                    store.as_int(event["hourly_cents"]),
                )
            ],
        )
        store.mark_invoiced(conn, actor, "event_bookings", event_id, store.as_int(invoice["id"]))
    return invoice


def events_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM event_bookings GROUP BY status", EVENT_STATUSES
    )
    revenue_rows = store.fetch_all(
        conn,
        "SELECT substr(e.starts_at, 1, 7) AS month, "
        "SUM(l.quantity * l.unit_cents) AS revenue_cents "
        "FROM event_bookings e JOIN invoice_lines l "
        "ON l.invoice_id = e.invoiced_invoice_id "
        "GROUP BY month ORDER BY month",
    )
    return {
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "revenue_by_month": [
            {"month": str(row["month"]), "revenue_cents": store.as_int(row["revenue_cents"] or 0)}
            for row in revenue_rows
        ],
    }
