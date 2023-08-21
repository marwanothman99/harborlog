"""Marina staff and shifts: rostering rules and payroll arithmetic.

Shift times are naive local datetimes in ISO ``YYYY-MM-DDTHH:MM`` form.
No shift runs longer than sixteen hours, and at least eight hours of
rest separate any two shifts worked by the same person. Payroll divides
by sixty exactly once per person and reports the remainder.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta

from moorwise.errors import ConflictError, StateError, ValidationError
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
    require_email,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN
        ('dockhand', 'mechanic', 'fuel_attendant', 'manager', 'cleaner')),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shifts (
    id INTEGER PRIMARY KEY,
    staff_id INTEGER NOT NULL REFERENCES staff(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    created_at TEXT NOT NULL,
    CHECK (ends_at > starts_at)
);
CREATE INDEX IF NOT EXISTS shifts_staff_time ON shifts (staff_id, starts_at);
"""

STAFF_ROLES = ("dockhand", "mechanic", "fuel_attendant", "manager", "cleaner")
STAFF_STATUSES = ("active", "inactive")
SHIFT_STATUSES = ("scheduled", "completed", "cancelled")
MAX_SHIFT = timedelta(hours=16)
MIN_REST = timedelta(hours=8)
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def parse_datetime(value: str, field: str) -> datetime:
    """Parse a strict ``YYYY-MM-DDTHH:MM`` datetime; no silent correction."""
    try:
        parsed = datetime.strptime(value.strip(), _DATETIME_FORMAT)
    except ValueError:
        raise ValidationError(
            "invalid_datetime",
            f"{field} must be an ISO datetime (YYYY-MM-DDTHH:MM): {value!r}",
        ) from None
    if parsed.strftime(_DATETIME_FORMAT) != value.strip():
        raise ValidationError(
            "invalid_datetime",
            f"{field} must be an ISO datetime (YYYY-MM-DDTHH:MM): {value!r}",
        )
    return parsed


def create_staff(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    email: str,
    role: str,
    hourly_cents: int,
) -> dict[str, object]:
    clean_name = require_text(name, "name")
    clean_email = require_email(email)
    require_choice(role, "role", STAFF_ROLES)
    require_non_negative(hourly_cents, "hourly_cents")
    with write_transaction(conn):
        duplicate = conn.execute("SELECT id FROM staff WHERE email = ?", (clean_email,)).fetchone()
        if duplicate:
            raise ConflictError("duplicate_email", f"staff email already exists: {clean_email}")
        cur = conn.execute(
            "INSERT INTO staff (name, email, role, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, 'active', ?)",
            (clean_name, clean_email, role, hourly_cents, utc_now()),
        )
        staff_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "staff", staff_id)
    return get_staff(conn, staff_id)


def get_staff(conn: sqlite3.Connection, staff_id: int) -> dict[str, object]:
    require_positive(staff_id, "staff_id")
    return fetch_one(conn, "SELECT * FROM staff WHERE id = ?", staff_id, "staff")


def list_staff(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    role: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", STAFF_STATUSES)
    if role:
        require_choice(role, "role", STAFF_ROLES)
    rows = conn.execute(
        "SELECT * FROM staff WHERE (? = '' OR status = ?) "
        "AND (? = '' OR role = ?) ORDER BY name, id LIMIT ?",
        (status, status, role, role, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_staff_status(
    conn: sqlite3.Connection, actor: str, staff_id: int, status: str
) -> dict[str, object]:
    require_choice(status, "status", STAFF_STATUSES)
    with write_transaction(conn):
        get_staff(conn, staff_id)
        conn.execute("UPDATE staff SET status = ? WHERE id = ?", (status, staff_id))
        audit(conn, actor, status, "staff", staff_id)
    return get_staff(conn, staff_id)


def schedule_shift(
    conn: sqlite3.Connection,
    actor: str,
    *,
    staff_id: int,
    starts_at: str,
    ends_at: str,
) -> dict[str, object]:
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError(
            "invalid_shift_interval",
            f"ends_at must be after starts_at (got {starts_at} to {ends_at})",
        )
    if end - start > MAX_SHIFT:
        raise ValidationError(
            "shift_too_long",
            f"a shift may not exceed 16 hours (got {starts_at} to {ends_at})",
        )
    with write_transaction(conn):
        member = get_staff(conn, staff_id)
        if member["status"] != "active":
            raise StateError(
                "staff_inactive", f"staff {staff_id} is inactive and cannot be rostered"
            )
        # Re-read the person's shifts inside the write lock so two
        # schedulers cannot both pass the overlap and rest checks.
        for row in conn.execute(
            "SELECT id, starts_at, ends_at FROM shifts WHERE staff_id = ? "
            "AND status IN ('scheduled', 'completed') ORDER BY starts_at",
            (staff_id,),
        ).fetchall():
            other_start = parse_datetime(str(row[1]), "starts_at")
            other_end = parse_datetime(str(row[2]), "ends_at")
            if start < other_end and other_start < end:
                raise ConflictError(
                    "shift_overlap",
                    f"staff {staff_id} already works shift {row[0]} " f"({row[1]} to {row[2]})",
                )
            gap = start - other_end if start >= other_end else other_start - end
            if gap < MIN_REST:
                raise ConflictError(
                    "insufficient_rest",
                    f"staff {staff_id} needs 8 hours of rest around shift {row[0]} "
                    f"({row[1]} to {row[2]})",
                )
        cur = conn.execute(
            "INSERT INTO shifts (staff_id, starts_at, ends_at, status, created_at) "
            "VALUES (?, ?, ?, 'scheduled', ?)",
            (staff_id, starts_at, ends_at, utc_now()),
        )
        shift_id = int(cur.lastrowid or 0)
        audit(conn, actor, "schedule", "shift", shift_id)
    return get_shift(conn, shift_id)


def get_shift(conn: sqlite3.Connection, shift_id: int) -> dict[str, object]:
    require_positive(shift_id, "shift_id")
    return fetch_one(
        conn,
        "SELECT s.*, st.name AS staff_name FROM shifts s "
        "JOIN staff st ON st.id = s.staff_id WHERE s.id = ?",
        shift_id,
        "shift",
    )


def list_shifts(
    conn: sqlite3.Connection,
    *,
    staff_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", SHIFT_STATUSES)
    rows = conn.execute(
        "SELECT s.*, st.name AS staff_name FROM shifts s "
        "JOIN staff st ON st.id = s.staff_id "
        "WHERE (? = 0 OR s.staff_id = ?) AND (? = '' OR s.status = ?) "
        "ORDER BY s.starts_at, s.id LIMIT ?",
        (staff_id, staff_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_shift(
    conn: sqlite3.Connection, actor: str, shift_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", SHIFT_STATUSES)
    with write_transaction(conn):
        shift = get_shift(conn, shift_id)
        if shift["status"] != "scheduled" or target == "scheduled":
            raise StateError(
                "invalid_shift_transition",
                f"shift {shift_id} is {shift['status']}; only a scheduled shift "
                "can be completed or cancelled",
            )
        conn.execute("UPDATE shifts SET status = ? WHERE id = ?", (target, shift_id))
        audit(conn, actor, target, "shift", shift_id)
    return get_shift(conn, shift_id)


def _clipped_minutes(
    start: datetime, end: datetime, window_start: datetime, window_end: datetime
) -> int:
    clipped_start = max(start, window_start)
    clipped_end = min(end, window_end)
    if clipped_end <= clipped_start:
        return 0
    return int((clipped_end - clipped_start).total_seconds()) // 60


def weekly_hours(conn: sqlite3.Connection, week_start: str) -> dict[str, object]:
    """Scheduled/completed minutes per staff member in one Mon-Sun week.

    ``week_start`` may be any date in the week; it is normalised to that
    week's Monday, and boundary-crossing shifts are clipped.
    """
    any_day: date = parse_date(week_start, "week_start")
    monday = any_day - timedelta(days=any_day.weekday())
    window_start = datetime.combine(monday, time.min)
    window_end = window_start + timedelta(days=7)
    minutes: dict[int, int] = {}
    for row in conn.execute(
        "SELECT staff_id, starts_at, ends_at FROM shifts "
        "WHERE status IN ('scheduled', 'completed') "
        "AND starts_at < ? AND ? < ends_at",
        (
            window_end.strftime(_DATETIME_FORMAT),
            window_start.strftime(_DATETIME_FORMAT),
        ),
    ).fetchall():
        staff_id = int(row[0])
        minutes[staff_id] = minutes.get(staff_id, 0) + _clipped_minutes(
            parse_datetime(str(row[1]), "starts_at"),
            parse_datetime(str(row[2]), "ends_at"),
            window_start,
            window_end,
        )
    staff_rows = conn.execute("SELECT id, name FROM staff ORDER BY name, id").fetchall()
    return {
        "week_start": monday.isoformat(),
        "week_end": (monday + timedelta(days=7)).isoformat(),
        "staff": [
            {
                "staff_id": int(row[0]),
                "name": row[1],
                "minutes": minutes.get(int(row[0]), 0),
            }
            for row in staff_rows
        ],
    }


def payroll_report(
    conn: sqlite3.Connection, period_start: str, period_end: str
) -> dict[str, object]:
    """Pay for completed shifts in a period, exact to the cent.

    Minutes are clipped to the period; the leftover sixtieths of a cent
    are reported, so ``pay_cents*60 + remainder == minutes*hourly_cents``.
    """
    start = parse_datetime(period_start, "period_start")
    end = parse_datetime(period_end, "period_end")
    if end <= start:
        raise ValidationError("invalid_period", "period_end must be after period_start")
    minutes: dict[int, int] = {}
    for row in conn.execute(
        "SELECT staff_id, starts_at, ends_at FROM shifts "
        "WHERE status = 'completed' AND starts_at < ? AND ? < ends_at",
        (period_end, period_start),
    ).fetchall():
        staff_id = int(row[0])
        minutes[staff_id] = minutes.get(staff_id, 0) + _clipped_minutes(
            parse_datetime(str(row[1]), "starts_at"),
            parse_datetime(str(row[2]), "ends_at"),
            start,
            end,
        )
    entries: list[dict[str, object]] = []
    for member in list_staff(conn, limit=100000):
        staff_id = as_int(member["id"])
        worked = minutes.get(staff_id, 0)
        if not worked:
            continue
        hourly = as_int(member["hourly_cents"])
        entries.append(
            {
                "staff_id": staff_id,
                "name": member["name"],
                "minutes": worked,
                "hourly_cents": hourly,
                "pay_cents": worked * hourly // 60,
                "remainder_sixtieths": worked * hourly % 60,
            }
        )
    return {
        "period_start": period_start,
        "period_end": period_end,
        "staff": entries,
        "total_minutes": sum(as_int(entry["minutes"]) for entry in entries),
        "total_pay_cents": sum(as_int(entry["pay_cents"]) for entry in entries),
    }
