"""Charter fleet bookings.

A vessel joins the charter fleet once (``charter_boats.vessel_id`` is
unique) with an hourly rate, a guest limit, and whether a named captain
must be aboard. A booking occupies the half-open window
``[starts_at, ends_at)``, so a charter ending at 12:00 and another
starting at 12:00 do not clash. The quote is frozen at booking time:
started hours (ceiling) times the boat's hourly rate, so a 90-minute
charter quotes two hours.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer, get_vessel

BOAT_STATUSES = ("available", "maintenance", "retired")
BOOKING_STATUSES = ("booked", "completed", "cancelled")
MAX_CHARTER = timedelta(hours=12)


def _billable_hours(start: datetime, end: datetime) -> int:
    """Started hours in the window; any partial hour bills as a whole one."""
    minutes = int((end - start).total_seconds()) // 60
    return -(-minutes // 60)


def create_boat(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    hourly_cents: int,
    max_guests: int,
    captain_required: bool = False,
) -> dict[str, object]:
    validate.require_non_negative(hourly_cents, "hourly_cents")
    validate.require_positive(max_guests, "max_guests")
    if not isinstance(captain_required, bool):
        raise ValidationError("invalid_flag", "captain_required must be a boolean")
    with store.write_transaction(conn):
        get_vessel(conn, vessel_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM charter_boats WHERE vessel_id = ?",
            (vessel_id,),
            "duplicate_charter_boat",
            f"vessel {vessel_id} is already charter boat {{clash}}",
        )
        boat_id = store.insert_row(
            conn,
            "INSERT INTO charter_boats (vessel_id, hourly_cents, max_guests, "
            "captain_required, status, created_at) VALUES (?, ?, ?, ?, 'available', ?)",
            (vessel_id, hourly_cents, max_guests, int(captain_required), store.utc_now()),
        )
        store.audit(conn, actor, "create", "charter_boat", boat_id)
    return get_boat(conn, boat_id)


def get_boat(conn: sqlite3.Connection, boat_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT b.*, v.name AS vessel_name, v.registration AS registration "
        "FROM charter_boats b JOIN vessels v ON v.id = b.vessel_id WHERE b.id = ?",
        boat_id,
        "boat_id",
        "charter_boat",
    )


def list_boats(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOAT_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT b.*, v.name AS vessel_name, v.registration AS registration "
        "FROM charter_boats b JOIN vessels v ON v.id = b.vessel_id "
        "WHERE (? = '' OR b.status = ?) ORDER BY b.id LIMIT ?",
        (status, status, limit),
    )


def set_boat_status(
    conn: sqlite3.Connection,
    actor: str,
    boat_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", BOAT_STATUSES)
    with store.write_transaction(conn):
        get_boat(conn, boat_id)
        if status != "available":
            moment = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M")
            booked = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM charter_bookings WHERE boat_id = ? "
                "AND status = 'booked' AND ends_at > ?",
                (boat_id, moment),
            )
            if booked:
                raise StateError(
                    "boat_has_future_bookings",
                    f"charter boat {boat_id} has {booked} current/future booking(s)",
                )
        store.set_status(conn, actor, "charter_boats", boat_id, status)
    return get_boat(conn, boat_id)


def book_charter(
    conn: sqlite3.Connection,
    actor: str,
    *,
    boat_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
    captain_name: str = "",
) -> dict[str, object]:
    validate.require_positive(guests, "guests")
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError("invalid_charter_interval", "ends_at must be after starts_at")
    if end - start > MAX_CHARTER:
        raise ValidationError("charter_too_long", "charters are at most 12 hours")
    clean_captain = captain_name.strip()
    with store.write_transaction(conn):
        boat = get_boat(conn, boat_id)
        customer = get_customer(conn, customer_id)
        store.require_state(
            boat,
            "available",
            "boat_not_available",
            "charter boat",
            f"{boat_id} ({boat['vessel_name']})",
        )
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if guests > store.as_int(boat["max_guests"]):
            raise ValidationError(
                "guests_exceed_capacity",
                f"{guests} guests exceed charter boat capacity {boat['max_guests']}",
            )
        if store.as_int(boat["captain_required"]) and not clean_captain:
            raise ValidationError(
                "captain_required",
                f"charter boat {boat_id} requires a named captain",
            )
        store.require_no_clash(
            conn,
            "SELECT id FROM charter_bookings WHERE boat_id = ? AND status = 'booked' "
            "AND starts_at < ? AND ? < ends_at ORDER BY starts_at LIMIT 1",
            (boat_id, ends_at, starts_at),
            "boat_occupied",
            f"charter boat {boat_id} already has booking {{clash}} in that window",
        )
        quoted = _billable_hours(start, end) * store.as_int(boat["hourly_cents"])
        booking_id = store.insert_row(
            conn,
            "INSERT INTO charter_bookings (boat_id, customer_id, starts_at, ends_at, "
            "guests, captain_name, status, quoted_cents, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, ?)",
            (
                boat_id,
                customer_id,
                starts_at,
                ends_at,
                guests,
                clean_captain,
                quoted,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", "charter_booking", booking_id)
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT c.*, b.vessel_id AS vessel_id, b.hourly_cents AS hourly_cents, "
        "v.name AS vessel_name, cu.name AS customer_name "
        "FROM charter_bookings c JOIN charter_boats b ON b.id = c.boat_id "
        "JOIN vessels v ON v.id = b.vessel_id "
        "JOIN customers cu ON cu.id = c.customer_id WHERE c.id = ?",
        booking_id,
        "booking_id",
        "charter_booking",
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    boat_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT c.*, v.name AS vessel_name, cu.name AS customer_name "
        "FROM charter_bookings c JOIN charter_boats b ON b.id = c.boat_id "
        "JOIN vessels v ON v.id = b.vessel_id "
        "JOIN customers cu ON cu.id = c.customer_id "
        "WHERE (? = 0 OR c.boat_id = ?) AND (? = '' OR c.status = ?) "
        "ORDER BY c.starts_at, c.id LIMIT ?",
        (boat_id, boat_id, status, status, limit),
    )


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", ("completed", "cancelled"))
    with store.write_transaction(conn):
        current = get_booking(conn, booking_id)
        store.require_state(
            current,
            "booked",
            "invalid_booking_transition",
            "charter booking",
            booking_id,
            target,
        )
        store.set_status(
            conn, actor, "charter_bookings", booking_id, target, action=target, detail=""
        )
    return get_booking(conn, booking_id)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for the frozen quote; a completed charter invoices once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "completed", "booking_not_completed", "charter booking", booking_id
        )
        store.require_not_invoiced(
            booking, "booking_already_invoiced", "charter booking", booking_id
        )
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Charter {booking['vessel_name']} "
                    f"{booking['starts_at']}..{booking['ends_at']}",
                    _billable_hours(start, end),
                    store.as_int(booking["hourly_cents"]),
                )
            ],
        )
        store.mark_invoiced(
            conn, actor, "charter_bookings", booking_id, store.as_int(invoice["id"])
        )
    return invoice


def charters_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM charter_bookings GROUP BY status",
        BOOKING_STATUSES,
    )
    revenue = store.fetch_all(
        conn,
        "SELECT substr(c.starts_at, 1, 7) AS month, "
        "COALESCE(SUM(l.quantity * l.unit_cents), 0) AS revenue_cents "
        "FROM charter_bookings c JOIN invoice_lines l "
        "ON l.invoice_id = c.invoiced_invoice_id "
        "GROUP BY month ORDER BY month",
    )
    return {
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "revenue_by_month": revenue,
        "total_revenue_cents": sum(store.as_int(row["revenue_cents"]) for row in revenue),
    }
