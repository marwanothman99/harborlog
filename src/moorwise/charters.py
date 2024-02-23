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

from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS charter_boats (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL UNIQUE REFERENCES vessels(id),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    max_guests INTEGER NOT NULL CHECK (max_guests > 0),
    captain_required INTEGER NOT NULL DEFAULT 0
        CHECK (captain_required IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS charter_bookings (
    id INTEGER PRIMARY KEY,
    boat_id INTEGER NOT NULL REFERENCES charter_boats(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    guests INTEGER NOT NULL CHECK (guests > 0),
    captain_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'completed', 'cancelled')),
    quoted_cents INTEGER NOT NULL CHECK (quoted_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_at > starts_at)
);
CREATE INDEX IF NOT EXISTS charter_bookings_boat_time
    ON charter_bookings (boat_id, status, starts_at);
"""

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
    require_non_negative(hourly_cents, "hourly_cents")
    require_positive(max_guests, "max_guests")
    if not isinstance(captain_required, bool):
        raise ValidationError("invalid_flag", "captain_required must be a boolean")
    with write_transaction(conn):
        get_vessel(conn, vessel_id)
        clash = conn.execute(
            "SELECT id FROM charter_boats WHERE vessel_id = ?", (vessel_id,)
        ).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_charter_boat",
                f"vessel {vessel_id} is already charter boat {clash[0]}",
            )
        cur = conn.execute(
            "INSERT INTO charter_boats (vessel_id, hourly_cents, max_guests, "
            "captain_required, status, created_at) VALUES (?, ?, ?, ?, 'available', ?)",
            (vessel_id, hourly_cents, max_guests, int(captain_required), utc_now()),
        )
        boat_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "charter_boat", boat_id)
    return get_boat(conn, boat_id)


def get_boat(conn: sqlite3.Connection, boat_id: int) -> dict[str, object]:
    require_positive(boat_id, "boat_id")
    return fetch_one(
        conn,
        "SELECT b.*, v.name AS vessel_name, v.registration AS registration "
        "FROM charter_boats b JOIN vessels v ON v.id = b.vessel_id WHERE b.id = ?",
        boat_id,
        "charter_boat",
    )


def list_boats(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", BOAT_STATUSES)
    rows = conn.execute(
        "SELECT b.*, v.name AS vessel_name, v.registration AS registration "
        "FROM charter_boats b JOIN vessels v ON v.id = b.vessel_id "
        "WHERE (? = '' OR b.status = ?) ORDER BY b.id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_boat_status(
    conn: sqlite3.Connection,
    actor: str,
    boat_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    require_choice(status, "status", BOAT_STATUSES)
    with write_transaction(conn):
        get_boat(conn, boat_id)
        if status != "available":
            moment = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M")
            booked = int(
                conn.execute(
                    "SELECT COUNT(*) FROM charter_bookings WHERE boat_id = ? "
                    "AND status = 'booked' AND ends_at > ?",
                    (boat_id, moment),
                ).fetchone()[0]
            )
            if booked:
                raise StateError(
                    "boat_has_future_bookings",
                    f"charter boat {boat_id} has {booked} current/future booking(s)",
                )
        conn.execute("UPDATE charter_boats SET status = ? WHERE id = ?", (status, boat_id))
        audit(conn, actor, "status", "charter_boat", boat_id, status)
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
    require_positive(guests, "guests")
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError("invalid_charter_interval", "ends_at must be after starts_at")
    if end - start > MAX_CHARTER:
        raise ValidationError("charter_too_long", "charters are at most 12 hours")
    clean_captain = captain_name.strip()
    with write_transaction(conn):
        boat = get_boat(conn, boat_id)
        customer = get_customer(conn, customer_id)
        if boat["status"] != "available":
            raise StateError(
                "boat_not_available",
                f"charter boat {boat_id} ({boat['vessel_name']}) is {boat['status']}",
            )
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active", f"customer {customer_id} is {customer['status']}"
            )
        if guests > as_int(boat["max_guests"]):
            raise ValidationError(
                "guests_exceed_capacity",
                f"{guests} guests exceed charter boat capacity {boat['max_guests']}",
            )
        if as_int(boat["captain_required"]) and not clean_captain:
            raise ValidationError(
                "captain_required",
                f"charter boat {boat_id} requires a named captain",
            )
        clash = conn.execute(
            "SELECT id FROM charter_bookings WHERE boat_id = ? AND status = 'booked' "
            "AND starts_at < ? AND ? < ends_at ORDER BY starts_at LIMIT 1",
            (boat_id, ends_at, starts_at),
        ).fetchone()
        if clash:
            raise ConflictError(
                "boat_occupied",
                f"charter boat {boat_id} already has booking {clash[0]} in that window",
            )
        quoted = _billable_hours(start, end) * as_int(boat["hourly_cents"])
        cur = conn.execute(
            "INSERT INTO charter_bookings (boat_id, customer_id, starts_at, ends_at, "
            "guests, captain_name, status, quoted_cents, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, ?)",
            (boat_id, customer_id, starts_at, ends_at, guests, clean_captain, quoted, utc_now()),
        )
        booking_id = int(cur.lastrowid or 0)
        audit(conn, actor, "book", "charter_booking", booking_id)
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    require_positive(booking_id, "booking_id")
    return fetch_one(
        conn,
        "SELECT c.*, b.vessel_id AS vessel_id, b.hourly_cents AS hourly_cents, "
        "v.name AS vessel_name, cu.name AS customer_name "
        "FROM charter_bookings c JOIN charter_boats b ON b.id = c.boat_id "
        "JOIN vessels v ON v.id = b.vessel_id "
        "JOIN customers cu ON cu.id = c.customer_id WHERE c.id = ?",
        booking_id,
        "charter_booking",
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    boat_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", BOOKING_STATUSES)
    rows = conn.execute(
        "SELECT c.*, v.name AS vessel_name, cu.name AS customer_name "
        "FROM charter_bookings c JOIN charter_boats b ON b.id = c.boat_id "
        "JOIN vessels v ON v.id = b.vessel_id "
        "JOIN customers cu ON cu.id = c.customer_id "
        "WHERE (? = 0 OR c.boat_id = ?) AND (? = '' OR c.status = ?) "
        "ORDER BY c.starts_at, c.id LIMIT ?",
        (boat_id, boat_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", ("completed", "cancelled"))
    with write_transaction(conn):
        current = get_booking(conn, booking_id)
        if current["status"] != "booked":
            raise StateError(
                "invalid_booking_transition",
                f"charter booking {booking_id} is {current['status']}; " f"cannot become {target}",
            )
        conn.execute("UPDATE charter_bookings SET status = ? WHERE id = ?", (target, booking_id))
        audit(conn, actor, target, "charter_booking", booking_id)
    return get_booking(conn, booking_id)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for the frozen quote; a completed charter invoices once."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] != "completed":
            raise StateError(
                "booking_not_completed",
                f"charter booking {booking_id} is {booking['status']}; "
                "only completed charters invoice",
            )
        if booking["invoiced_invoice_id"] is not None:
            raise StateError(
                "booking_already_invoiced",
                f"charter booking {booking_id} was already invoiced as "
                f"{booking['invoiced_invoice_id']}",
            )
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Charter {booking['vessel_name']} "
                    f"{booking['starts_at']}..{booking['ends_at']}",
                    _billable_hours(start, end),
                    as_int(booking["hourly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE charter_bookings SET invoiced_invoice_id = ? WHERE id = ?",
            (as_int(invoice["id"]), booking_id),
        )
        audit(conn, actor, "invoice", "charter_booking", booking_id)
    return invoice


def charters_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = {
        str(row[0]): int(row[1])
        for row in conn.execute(
            "SELECT status, COUNT(*) FROM charter_bookings GROUP BY status"
        ).fetchall()
    }
    revenue_rows = conn.execute(
        "SELECT substr(c.starts_at, 1, 7) AS month, "
        "SUM(l.quantity * l.unit_cents) AS revenue_cents "
        "FROM charter_bookings c JOIN invoice_lines l "
        "ON l.invoice_id = c.invoiced_invoice_id "
        "GROUP BY month ORDER BY month"
    ).fetchall()
    revenue = [{"month": str(row[0]), "revenue_cents": int(row[1] or 0)} for row in revenue_rows]
    return {
        "booked": counts.get("booked", 0),
        "completed": counts.get("completed", 0),
        "cancelled": counts.get("cancelled", 0),
        "revenue_by_month": revenue,
        "total_revenue_cents": sum(as_int(row["revenue_cents"]) for row in revenue),
    }
