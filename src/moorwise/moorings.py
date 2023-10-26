"""Swing moorings: inspection-gated stays in the mooring field.

A mooring may only be booked when its ground tackle was inspected within
the year before the stay starts; an uninspected mooring is treated as
overdue, never assumed sound. Stays are half-open ``[starts_on, ends_on)``
like berth reservations, so the departure day is free for the next vessel.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.pricing import discount_percent
from moorwise.registry import get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_interval,
    require_non_negative,
    require_positive,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS moorings (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_weight_kg INTEGER NOT NULL CHECK (max_weight_kg > 0),
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    last_inspected_on TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mooring_stays (
    id INTEGER PRIMARY KEY,
    mooring_id INTEGER NOT NULL REFERENCES moorings(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'occupied', 'completed', 'cancelled')),
    quoted_cents INTEGER NOT NULL CHECK (quoted_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX IF NOT EXISTS mooring_stays_mooring_time
    ON mooring_stays (mooring_id, status, starts_on);
"""

MOORING_STATUSES = ("available", "maintenance", "closed")
STAY_STATUSES = ("booked", "occupied", "completed", "cancelled")
INSPECTION_VALID_DAYS = 365


def create_mooring(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    max_weight_kg: int,
    nightly_cents: int,
    last_inspected_on: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    require_positive(max_length_cm, "max_length_cm")
    require_positive(max_weight_kg, "max_weight_kg")
    require_non_negative(nightly_cents, "nightly_cents")
    inspected = (
        parse_date(last_inspected_on, "last_inspected_on").isoformat()
        if last_inspected_on
        else None
    )
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM moorings WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_mooring_code", f"mooring code {clean_code} already exists"
            )
        cur = conn.execute(
            "INSERT INTO moorings (code, max_length_cm, max_weight_kg, "
            "nightly_cents, status, last_inspected_on, created_at) "
            "VALUES (?, ?, ?, ?, 'available', ?, ?)",
            (clean_code, max_length_cm, max_weight_kg, nightly_cents, inspected, utc_now()),
        )
        mooring_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "mooring", mooring_id, clean_code)
    return get_mooring(conn, mooring_id)


def get_mooring(conn: sqlite3.Connection, mooring_id: int) -> dict[str, object]:
    require_positive(mooring_id, "mooring_id")
    return fetch_one(conn, "SELECT * FROM moorings WHERE id = ?", mooring_id, "mooring")


def list_moorings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", MOORING_STATUSES)
    rows = conn.execute(
        "SELECT * FROM moorings WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def record_inspection(
    conn: sqlite3.Connection,
    actor: str,
    mooring_id: int,
    inspected_on: str,
    today: date | None = None,
) -> dict[str, object]:
    inspected = parse_date(inspected_on, "inspected_on")
    if inspected > (today or date.today()):
        raise ValidationError(
            "inspection_in_future", f"inspection date {inspected_on} is in the future"
        )
    with write_transaction(conn):
        get_mooring(conn, mooring_id)
        conn.execute(
            "UPDATE moorings SET last_inspected_on = ? WHERE id = ?",
            (inspected.isoformat(), mooring_id),
        )
        audit(conn, actor, "inspect", "mooring", mooring_id, inspected.isoformat())
    return get_mooring(conn, mooring_id)


def set_mooring_status(
    conn: sqlite3.Connection,
    actor: str,
    mooring_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    require_choice(status, "status", MOORING_STATUSES)
    with write_transaction(conn):
        get_mooring(conn, mooring_id)
        if status != "available":
            stays = int(
                conn.execute(
                    "SELECT COUNT(*) FROM mooring_stays WHERE mooring_id = ? "
                    "AND status IN ('booked', 'occupied') AND ends_on > ?",
                    (mooring_id, (today or date.today()).isoformat()),
                ).fetchone()[0]
            )
            if stays:
                raise StateError(
                    "mooring_has_future_stays",
                    f"mooring {mooring_id} has {stays} current/future stay(s)",
                )
        conn.execute("UPDATE moorings SET status = ? WHERE id = ?", (status, mooring_id))
        audit(conn, actor, "status", "mooring", mooring_id, status)
    return get_mooring(conn, mooring_id)


def book_mooring(
    conn: sqlite3.Connection,
    actor: str,
    *,
    mooring_id: int,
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
        mooring = get_mooring(conn, mooring_id)
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError("vessel_not_active", f"vessel {vessel_id} is {vessel['status']}")
        if mooring["status"] != "available":
            raise StateError(
                "mooring_not_available",
                f"mooring {mooring['code']} is {mooring['status']}",
            )
        if as_int(vessel["length_cm"]) > as_int(mooring["max_length_cm"]):
            raise ValidationError(
                "vessel_too_long",
                f"vessel is {vessel['length_cm']}cm; mooring {mooring['code']} "
                f"takes at most {mooring['max_length_cm']}cm",
            )
        if vessel_weight_kg > as_int(mooring["max_weight_kg"]):
            raise ValidationError(
                "vessel_too_heavy",
                f"vessel weighs {vessel_weight_kg}kg; mooring {mooring['code']} "
                f"takes at most {mooring['max_weight_kg']}kg",
            )
        inspected_raw = mooring["last_inspected_on"]
        if (
            inspected_raw is None
            or (start - date.fromisoformat(str(inspected_raw))).days > INSPECTION_VALID_DAYS
        ):
            raise StateError(
                "mooring_inspection_overdue",
                f"mooring {mooring['code']} was last inspected "
                f"{inspected_raw or 'never'}; stays starting {starts_on} need an "
                f"inspection within {INSPECTION_VALID_DAYS} days",
            )
        clash = conn.execute(
            "SELECT id FROM mooring_stays WHERE mooring_id = ? "
            "AND status IN ('booked', 'occupied') "
            "AND starts_on < ? AND ? < ends_on LIMIT 1",
            (mooring_id, end.isoformat(), start.isoformat()),
        ).fetchone()
        if clash:
            raise ConflictError(
                "mooring_occupied",
                f"mooring {mooring['code']} is already promised for that window",
            )
        nights = (end - start).days
        subtotal = nights * as_int(mooring["nightly_cents"])
        quoted = subtotal - subtotal * discount_percent(nights) // 100
        cur = conn.execute(
            "INSERT INTO mooring_stays (mooring_id, vessel_id, starts_on, "
            "ends_on, status, quoted_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?)",
            (mooring_id, vessel_id, start.isoformat(), end.isoformat(), quoted, utc_now()),
        )
        stay_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "book",
            "mooring_stay",
            stay_id,
            f"mooring {mooring['code']} {starts_on}..{ends_on} quoted {quoted} cents",
        )
    return get_stay(conn, stay_id)


def get_stay(conn: sqlite3.Connection, stay_id: int) -> dict[str, object]:
    require_positive(stay_id, "stay_id")
    return fetch_one(
        conn,
        "SELECT s.*, m.code AS mooring_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM mooring_stays s "
        "JOIN moorings m ON m.id = s.mooring_id "
        "JOIN vessels v ON v.id = s.vessel_id WHERE s.id = ?",
        stay_id,
        "mooring_stay",
    )


def list_stays(
    conn: sqlite3.Connection,
    *,
    mooring_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", STAY_STATUSES)
    rows = conn.execute(
        "SELECT s.*, m.code AS mooring_code, v.name AS vessel_name "
        "FROM mooring_stays s JOIN moorings m ON m.id = s.mooring_id "
        "JOIN vessels v ON v.id = s.vessel_id "
        "WHERE (? = 0 OR s.mooring_id = ?) AND (? = '' OR s.status = ?) "
        "ORDER BY s.starts_on, s.id LIMIT ?",
        (mooring_id, mooring_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_stay(
    conn: sqlite3.Connection, actor: str, stay_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", STAY_STATUSES)
    with write_transaction(conn):
        current = get_stay(conn, stay_id)
        allowed = {
            "occupied": ("booked",),
            "completed": ("occupied",),
            "cancelled": ("booked",),
            "booked": (),
        }[target]
        if current["status"] not in allowed:
            raise StateError(
                "invalid_stay_transition",
                f"mooring stay {stay_id} is {current['status']}; cannot become {target}",
            )
        conn.execute("UPDATE mooring_stays SET status = ? WHERE id = ?", (target, stay_id))
        audit(conn, actor, target, "mooring_stay", stay_id)
    return get_stay(conn, stay_id)


def moorings_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Field occupancy today, plus inspections falling due within 60 days."""
    moorings = list_moorings(conn, limit=100_000)
    occupied = int(
        conn.execute(
            "SELECT COUNT(DISTINCT mooring_id) FROM mooring_stays "
            "WHERE status IN ('booked', 'occupied') "
            "AND starts_on <= ? AND ? < ends_on",
            (today.isoformat(), today.isoformat()),
        ).fetchone()[0]
    )
    horizon = today + timedelta(days=60)
    due: list[dict[str, object]] = []
    for mooring in moorings:
        raw = mooring["last_inspected_on"]
        due_on = (
            None
            if raw is None
            else date.fromisoformat(str(raw)) + timedelta(days=INSPECTION_VALID_DAYS)
        )
        if due_on is None or due_on <= horizon:
            due.append(
                {
                    "mooring_id": mooring["id"],
                    "code": mooring["code"],
                    "last_inspected_on": raw,
                    "inspection_due_on": due_on.isoformat() if due_on else None,
                    "overdue": due_on is None or due_on < today,
                }
            )
    return {
        "as_of": today.isoformat(),
        "moorings_total": len(moorings),
        "occupied_today": occupied,
        "available_today": sum(1 for m in moorings if m["status"] == "available") - occupied,
        "inspections_due": due,
    }
