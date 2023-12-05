"""Dry-stack storage: racked slots by level, billed by the month.

A booking snapshots the slot's monthly rate at signing, so a later price
change never rewrites an existing agreement. Billing is by whole calendar
months from the start date (shared with locker rentals): partial months at
the end of a booking are not invoiced here, and months already invoiced are
never billed twice. High racks are for small boats only: a slot above
level 3 refuses any vessel longer than 800cm, whatever the slot's own
length limit says, because the forklift cannot safely lift a long hull
that high. Every launch or recovery is a recorded move, at most two per
booking per day, so the rack crew's day is auditable.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.lockers import add_months, whole_months
from moorwise.registry import get_vessel
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_interval,
    require_non_negative,
    require_positive,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS stack_slots (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    level INTEGER NOT NULL CHECK (level >= 1),
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_weight_kg INTEGER NOT NULL CHECK (max_weight_kg > 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stack_bookings (
    id INTEGER PRIMARY KEY,
    slot_id INTEGER NOT NULL REFERENCES stack_slots(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    vessel_weight_kg INTEGER NOT NULL CHECK (vessel_weight_kg > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'stored', 'launched', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE IF NOT EXISTS stack_moves (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES stack_bookings(id),
    moved_at TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS stack_bookings_slot_window
    ON stack_bookings (slot_id, status, starts_on, ends_on);
CREATE INDEX IF NOT EXISTS stack_moves_booking_time
    ON stack_moves (booking_id, moved_at);
"""

SLOT_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "stored", "launched", "cancelled")
MOVE_DIRECTIONS = ("in", "out")
HIGH_LEVEL = 3
HIGH_LEVEL_MAX_LENGTH_CM = 800
MAX_MOVES_PER_DAY = 2
_TRANSITIONS = {
    "booked": ("stored", "cancelled"),
    "stored": ("launched",),
    "launched": (),
    "cancelled": (),
}


def create_slot(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    level: int,
    max_length_cm: int,
    max_weight_kg: int,
    monthly_cents: int,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    require_positive(level, "level")
    require_positive(max_length_cm, "max_length_cm")
    require_positive(max_weight_kg, "max_weight_kg")
    require_non_negative(monthly_cents, "monthly_cents")
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM stack_slots WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_stack_slot_code",
                f"a stack slot already uses code {clean_code}",
            )
        cur = conn.execute(
            "INSERT INTO stack_slots (code, level, max_length_cm, "
            "max_weight_kg, monthly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (clean_code, level, max_length_cm, max_weight_kg, monthly_cents, utc_now()),
        )
        slot_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "stack_slot", slot_id, clean_code)
    return get_slot(conn, slot_id)


def get_slot(conn: sqlite3.Connection, slot_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT * FROM stack_slots WHERE id = ?",
        require_positive(slot_id, "slot_id"),
        "stack_slot",
    )


def list_slots(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    level: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", SLOT_STATUSES)
    if level:
        require_positive(level, "level")
    rows = conn.execute(
        "SELECT * FROM stack_slots WHERE (? = '' OR status = ?) "
        "AND (? = 0 OR level = ?) ORDER BY level, code LIMIT ?",
        (status, status, level, level, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_slot_status(
    conn: sqlite3.Connection,
    actor: str,
    slot_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    require_choice(status, "status", SLOT_STATUSES)
    with write_transaction(conn):
        get_slot(conn, slot_id)
        if status != "available":
            active = int(
                conn.execute(
                    "SELECT COUNT(*) FROM stack_bookings WHERE slot_id = ? "
                    "AND status IN ('booked', 'stored') AND ends_on > ?",
                    (slot_id, (today or date.today()).isoformat()),
                ).fetchone()[0]
            )
            if active:
                raise StateError(
                    "stack_slot_has_future_bookings",
                    f"stack slot {slot_id} has {active} current/future booking(s)",
                )
        conn.execute("UPDATE stack_slots SET status = ? WHERE id = ?", (status, slot_id))
        audit(conn, actor, "status", "stack_slot", slot_id, status)
    return get_slot(conn, slot_id)


def book_stack(
    conn: sqlite3.Connection,
    actor: str,
    *,
    slot_id: int,
    vessel_id: int,
    vessel_weight_kg: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start = parse_date(starts_on, "starts_on")
    end = parse_date(ends_on, "ends_on")
    require_interval(start, end, start_field="starts_on")
    require_positive(vessel_weight_kg, "vessel_weight_kg")
    with write_transaction(conn):
        slot = get_slot(conn, slot_id)
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError("vessel_not_active", f"vessel {vessel_id} is {vessel['status']}")
        if slot["status"] != "available":
            raise StateError(
                "stack_slot_not_available",
                f"stack slot {slot['code']} is {slot['status']}",
            )
        length_cm = as_int(vessel["length_cm"])
        level = as_int(slot["level"])
        if level > HIGH_LEVEL and length_cm > HIGH_LEVEL_MAX_LENGTH_CM:
            raise StateError(
                "vessel_too_large_for_level",
                f"vessel is {length_cm}cm; slots above level {HIGH_LEVEL} "
                f"take at most {HIGH_LEVEL_MAX_LENGTH_CM}cm",
            )
        if length_cm > as_int(slot["max_length_cm"]):
            raise ValidationError(
                "vessel_too_long",
                f"vessel is {length_cm}cm; slot {slot['code']} takes "
                f"at most {slot['max_length_cm']}cm",
            )
        if vessel_weight_kg > as_int(slot["max_weight_kg"]):
            raise ValidationError(
                "vessel_too_heavy",
                f"vessel weighs {vessel_weight_kg}kg; slot {slot['code']} "
                f"takes at most {slot['max_weight_kg']}kg",
            )
        clash = conn.execute(
            "SELECT id FROM stack_bookings WHERE slot_id = ? "
            "AND status IN ('booked', 'stored') "
            "AND starts_on < ? AND ? < ends_on LIMIT 1",
            (slot_id, end.isoformat(), start.isoformat()),
        ).fetchone()
        if clash:
            raise ConflictError(
                "stack_slot_occupied",
                f"stack slot {slot['code']} is already promised for that window",
            )
        cur = conn.execute(
            "INSERT INTO stack_bookings (slot_id, vessel_id, "
            "vessel_weight_kg, starts_on, ends_on, status, monthly_cents, "
            "invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'booked', ?, 0, ?)",
            (
                slot_id,
                vessel_id,
                vessel_weight_kg,
                start.isoformat(),
                end.isoformat(),
                as_int(slot["monthly_cents"]),
                utc_now(),
            ),
        )
        booking_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "book",
            "stack_booking",
            booking_id,
            f"slot {slot['code']} level {level} {starts_on}..{ends_on}",
        )
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT b.*, s.code AS slot_code, s.level AS level, "
        "v.name AS vessel_name, v.customer_id AS customer_id "
        "FROM stack_bookings b "
        "JOIN stack_slots s ON s.id = b.slot_id "
        "JOIN vessels v ON v.id = b.vessel_id WHERE b.id = ?",
        require_positive(booking_id, "booking_id"),
        "stack_booking",
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    slot_id: int = 0,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", BOOKING_STATUSES)
    rows = conn.execute(
        "SELECT b.*, s.code AS slot_code, s.level AS level, "
        "v.name AS vessel_name, v.customer_id AS customer_id "
        "FROM stack_bookings b "
        "JOIN stack_slots s ON s.id = b.slot_id "
        "JOIN vessels v ON v.id = b.vessel_id "
        "WHERE (? = 0 OR b.slot_id = ?) AND (? = 0 OR b.vessel_id = ?) "
        "AND (? = '' OR b.status = ?) ORDER BY b.starts_on, b.id LIMIT ?",
        (slot_id, slot_id, vessel_id, vessel_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", BOOKING_STATUSES)
    with write_transaction(conn):
        current = get_booking(conn, booking_id)
        allowed = _TRANSITIONS[str(current["status"])]
        if target not in allowed:
            raise StateError(
                "invalid_stack_booking_transition",
                f"stack booking {booking_id} is {current['status']}; " f"it cannot become {target}",
            )
        conn.execute("UPDATE stack_bookings SET status = ? WHERE id = ?", (target, booking_id))
        audit(conn, actor, target, "stack_booking", booking_id)
    return get_booking(conn, booking_id)


def invoice_booking_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months not yet billed on a booking."""
    require_positive(months, "months")
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] == "cancelled":
            raise StateError("stack_booking_cancelled", f"booking {booking_id} is cancelled")
        start = parse_date(str(booking["starts_on"]), "starts_on")
        end = parse_date(str(booking["ends_on"]), "ends_on")
        already = as_int(booking["invoiced_months"])
        available = whole_months(start, end)
        if already + months > available:
            raise StateError(
                "stack_months_exceeded",
                f"booking {booking_id} has {available} whole month(s), "
                f"{already} already invoiced; cannot bill {months} more",
            )
        period_start = add_months(start, already)
        period_end = add_months(start, already + months)
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"dry-stack slot {booking['slot_code']} "
                    f"level {booking['level']} "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    as_int(booking["monthly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE stack_bookings SET invoiced_months = ? WHERE id = ?",
            (already + months, booking_id),
        )
        audit(conn, actor, "invoice", "stack_booking", booking_id, f"{months} month(s)")
    return invoice


def record_move(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    moved_at: str,
    direction: str,
) -> dict[str, object]:
    """Record one forklift move in or out for a stored booking."""
    moment = parse_datetime(moved_at, "moved_at")
    require_choice(direction, "direction", MOVE_DIRECTIONS)
    with write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] != "stored":
            raise StateError(
                "stack_booking_not_stored",
                f"stack booking {booking_id} is {booking['status']}; " "only stored bookings move",
            )
        day = moment.date().isoformat()
        moves_today = int(
            conn.execute(
                "SELECT COUNT(*) FROM stack_moves WHERE booking_id = ? "
                "AND substr(moved_at, 1, 10) = ?",
                (booking_id, day),
            ).fetchone()[0]
        )
        if moves_today >= MAX_MOVES_PER_DAY:
            raise ConflictError(
                "stack_move_limit_reached",
                f"booking {booking_id} already has {moves_today} move(s) "
                f"on {day}; the limit is {MAX_MOVES_PER_DAY} per day",
            )
        cur = conn.execute(
            "INSERT INTO stack_moves (booking_id, moved_at, direction, "
            "created_at) VALUES (?, ?, ?, ?)",
            (booking_id, moved_at.strip(), direction, utc_now()),
        )
        move_id = int(cur.lastrowid or 0)
        audit(conn, actor, "move", "stack_booking", booking_id, f"{direction} {moved_at}")
    return fetch_one(conn, "SELECT * FROM stack_moves WHERE id = ?", move_id, "stack_move")


def list_moves(
    conn: sqlite3.Connection,
    *,
    booking_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT m.*, b.slot_id AS slot_id, s.code AS slot_code, "
        "s.level AS level FROM stack_moves m "
        "JOIN stack_bookings b ON b.id = m.booking_id "
        "JOIN stack_slots s ON s.id = b.slot_id "
        "WHERE (? = 0 OR m.booking_id = ?) "
        "ORDER BY m.moved_at, m.id LIMIT ?",
        (booking_id, booking_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def drystack_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Occupancy today by level, recurring revenue, and this month's moves."""
    rows = conn.execute(
        "SELECT s.level AS level, COUNT(*) AS total, "
        "SUM(CASE WHEN s.status = 'available' AND NOT EXISTS ("
        "  SELECT 1 FROM stack_bookings b WHERE b.slot_id = s.id "
        "  AND b.status IN ('booked', 'stored') "
        "  AND b.starts_on <= ? AND ? < b.ends_on"
        ") THEN 1 ELSE 0 END) AS free, "
        "SUM(CASE WHEN EXISTS ("
        "  SELECT 1 FROM stack_bookings b WHERE b.slot_id = s.id "
        "  AND b.status IN ('booked', 'stored') "
        "  AND b.starts_on <= ? AND ? < b.ends_on"
        ") THEN 1 ELSE 0 END) AS occupied, "
        "SUM(CASE WHEN s.status != 'available' THEN 1 ELSE 0 END) "
        "AS out_of_service "
        "FROM stack_slots s GROUP BY s.level ORDER BY s.level",
        (today.isoformat(), today.isoformat(), today.isoformat(), today.isoformat()),
    ).fetchall()
    by_level = [
        {
            "level": int(row["level"]),
            "total": int(row["total"]),
            "free": int(row["free"] or 0),
            "occupied": int(row["occupied"] or 0),
            "out_of_service": int(row["out_of_service"] or 0),
        }
        for row in rows
    ]
    revenue = conn.execute(
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(monthly_cents), 0) AS mrr "
        "FROM stack_bookings WHERE status IN ('booked', 'stored') "
        "AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    ).fetchone()
    month = today.isoformat()[:7]
    moves = conn.execute(
        "SELECT COUNT(*) AS total, "
        "SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END) AS moves_in, "
        "SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END) AS moves_out "
        "FROM stack_moves WHERE substr(moved_at, 1, 7) = ?",
        (month,),
    ).fetchone()
    return {
        "as_of": today.isoformat(),
        "by_level": by_level,
        "active_bookings": int(revenue["bookings"]),
        "monthly_recurring_cents": int(revenue["mrr"]),
        "moves_this_month": int(moves["total"]),
        "moves_in_this_month": int(moves["moves_in"] or 0),
        "moves_out_this_month": int(moves["moves_out"] or 0),
    }
