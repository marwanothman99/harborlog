"""Winter storage: indoor sheds and outdoor hardstanding by the month.

A booking snapshots the space's monthly rate at signing, so a later price
change never rewrites an existing agreement. Billing is by whole calendar
months from the start date (shared with locker rentals): partial months at
the end of a booking are not invoiced here, and months already invoiced are
never billed twice. A vessel must fit with 50cm clearance on length and
beam; draft is irrelevant ashore.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.lockers import add_months, whole_months
from moorwise.registry import get_vessel
from moorwise.scheduling import Dimensions, berth_fits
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
CREATE TABLE IF NOT EXISTS winter_spaces (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_beam_cm INTEGER NOT NULL CHECK (max_beam_cm > 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    indoor INTEGER NOT NULL DEFAULT 0 CHECK (indoor IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS winter_bookings (
    id INTEGER PRIMARY KEY,
    space_id INTEGER NOT NULL REFERENCES winter_spaces(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'stored', 'launched', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX IF NOT EXISTS winter_bookings_space_window
    ON winter_bookings (space_id, status, starts_on, ends_on);
"""

SPACE_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "stored", "launched", "cancelled")
_TRANSITIONS = {
    "booked": ("stored", "cancelled"),
    "stored": ("launched",),
    "launched": (),
    "cancelled": (),
}


def create_space(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    max_beam_cm: int,
    monthly_cents: int,
    indoor: bool = False,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    require_positive(max_length_cm, "max_length_cm")
    require_positive(max_beam_cm, "max_beam_cm")
    require_non_negative(monthly_cents, "monthly_cents")
    if not isinstance(indoor, bool):
        raise ValidationError("invalid_indoor", "indoor must be a boolean")
    with write_transaction(conn):
        clash = conn.execute(
            "SELECT id FROM winter_spaces WHERE code = ?", (clean_code,)
        ).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_winter_space_code",
                f"a winter space already uses code {clean_code}",
            )
        cur = conn.execute(
            "INSERT INTO winter_spaces (code, max_length_cm, max_beam_cm, "
            "monthly_cents, indoor, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                max_length_cm,
                max_beam_cm,
                monthly_cents,
                1 if indoor else 0,
                utc_now(),
            ),
        )
        space_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "winter_space", space_id, clean_code)
    return get_space(conn, space_id)


def get_space(conn: sqlite3.Connection, space_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT * FROM winter_spaces WHERE id = ?",
        require_positive(space_id, "space_id"),
        "winter_space",
    )


def list_spaces(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    indoor: bool | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", SPACE_STATUSES)
    if indoor is not None and not isinstance(indoor, bool):
        raise ValidationError("invalid_indoor", "indoor must be a boolean")
    indoor_flag = -1 if indoor is None else (1 if indoor else 0)
    rows = conn.execute(
        "SELECT * FROM winter_spaces WHERE (? = '' OR status = ?) "
        "AND (? = -1 OR indoor = ?) ORDER BY code LIMIT ?",
        (status, status, indoor_flag, indoor_flag, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_space_status(
    conn: sqlite3.Connection,
    actor: str,
    space_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    require_choice(status, "status", SPACE_STATUSES)
    with write_transaction(conn):
        get_space(conn, space_id)
        if status != "available":
            active = int(
                conn.execute(
                    "SELECT COUNT(*) FROM winter_bookings WHERE space_id = ? "
                    "AND status IN ('booked', 'stored') AND ends_on > ?",
                    (space_id, (today or date.today()).isoformat()),
                ).fetchone()[0]
            )
            if active:
                raise StateError(
                    "winter_space_has_future_bookings",
                    f"winter space {space_id} has {active} current/future booking(s)",
                )
        conn.execute("UPDATE winter_spaces SET status = ? WHERE id = ?", (status, space_id))
        audit(conn, actor, "status", "winter_space", space_id, status)
    return get_space(conn, space_id)


def book_winter(
    conn: sqlite3.Connection,
    actor: str,
    *,
    space_id: int,
    vessel_id: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start = parse_date(starts_on, "starts_on")
    end = parse_date(ends_on, "ends_on")
    require_interval(start, end, start_field="starts_on")
    with write_transaction(conn):
        space = get_space(conn, space_id)
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError("vessel_not_active", f"vessel {vessel_id} is {vessel['status']}")
        if space["status"] != "available":
            raise StateError(
                "winter_space_not_available",
                f"winter space {space['code']} is {space['status']}",
            )
        # Draft is meaningless ashore; 1cm on both sides keeps the shared
        # fit check (which requires positive dimensions) neutral on draft.
        fit = berth_fits(
            Dimensions(
                length_cm=as_int(vessel["length_cm"]),
                beam_cm=as_int(vessel["beam_cm"]),
                draft_cm=1,
            ),
            Dimensions(
                length_cm=as_int(space["max_length_cm"]),
                beam_cm=as_int(space["max_beam_cm"]),
                draft_cm=1,
            ),
        )
        if not fit.fits:
            raise ValidationError(
                "vessel_does_not_fit",
                f"vessel does not fit winter space {space['code']}: " + "; ".join(fit.reasons),
            )
        clash = conn.execute(
            "SELECT id FROM winter_bookings WHERE space_id = ? "
            "AND status IN ('booked', 'stored') "
            "AND starts_on < ? AND ? < ends_on LIMIT 1",
            (space_id, end.isoformat(), start.isoformat()),
        ).fetchone()
        if clash:
            raise ConflictError(
                "winter_space_occupied",
                f"winter space {space['code']} is already promised for that window",
            )
        cur = conn.execute(
            "INSERT INTO winter_bookings (space_id, vessel_id, starts_on, "
            "ends_on, status, monthly_cents, invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, 0, ?)",
            (
                space_id,
                vessel_id,
                start.isoformat(),
                end.isoformat(),
                as_int(space["monthly_cents"]),
                utc_now(),
            ),
        )
        booking_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "book",
            "winter_booking",
            booking_id,
            f"space {space['code']} {starts_on}..{ends_on}",
        )
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT b.*, s.code AS space_code, s.indoor AS indoor, "
        "v.name AS vessel_name, v.customer_id AS customer_id "
        "FROM winter_bookings b "
        "JOIN winter_spaces s ON s.id = b.space_id "
        "JOIN vessels v ON v.id = b.vessel_id WHERE b.id = ?",
        require_positive(booking_id, "booking_id"),
        "winter_booking",
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    space_id: int = 0,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", BOOKING_STATUSES)
    rows = conn.execute(
        "SELECT b.*, s.code AS space_code, s.indoor AS indoor, "
        "v.name AS vessel_name, v.customer_id AS customer_id "
        "FROM winter_bookings b "
        "JOIN winter_spaces s ON s.id = b.space_id "
        "JOIN vessels v ON v.id = b.vessel_id "
        "WHERE (? = 0 OR b.space_id = ?) AND (? = 0 OR b.vessel_id = ?) "
        "AND (? = '' OR b.status = ?) ORDER BY b.starts_on, b.id LIMIT ?",
        (space_id, space_id, vessel_id, vessel_id, status, status, limit),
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
                "invalid_winter_booking_transition",
                f"winter booking {booking_id} is {current['status']}; "
                f"it cannot become {target}",
            )
        conn.execute("UPDATE winter_bookings SET status = ? WHERE id = ?", (target, booking_id))
        audit(conn, actor, target, "winter_booking", booking_id)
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
            raise StateError("winter_booking_cancelled", f"booking {booking_id} is cancelled")
        start = parse_date(str(booking["starts_on"]), "starts_on")
        end = parse_date(str(booking["ends_on"]), "ends_on")
        already = as_int(booking["invoiced_months"])
        available = whole_months(start, end)
        if already + months > available:
            raise StateError(
                "winter_months_exceeded",
                f"booking {booking_id} has {available} whole month(s), "
                f"{already} already invoiced; cannot bill {months} more",
            )
        period_start = add_months(start, already)
        period_end = add_months(start, already + months)
        kind = "indoor" if as_int(booking["indoor"]) else "outdoor"
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{kind} winter storage {booking['space_code']} "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    as_int(booking["monthly_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE winter_bookings SET invoiced_months = ? WHERE id = ?",
            (already + months, booking_id),
        )
        audit(conn, actor, "invoice", "winter_booking", booking_id, f"{months} month(s)")
    return invoice


def winter_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Occupancy today split indoor/outdoor, plus recurring monthly revenue."""
    by_kind: list[dict[str, object]] = []
    for indoor, label in ((1, "indoor"), (0, "outdoor")):
        row = conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN s.status = 'available' AND NOT EXISTS ("
            "  SELECT 1 FROM winter_bookings b WHERE b.space_id = s.id "
            "  AND b.status IN ('booked', 'stored') "
            "  AND b.starts_on <= ? AND ? < b.ends_on"
            ") THEN 1 ELSE 0 END) AS free, "
            "SUM(CASE WHEN EXISTS ("
            "  SELECT 1 FROM winter_bookings b WHERE b.space_id = s.id "
            "  AND b.status IN ('booked', 'stored') "
            "  AND b.starts_on <= ? AND ? < b.ends_on"
            ") THEN 1 ELSE 0 END) AS occupied, "
            "SUM(CASE WHEN s.status != 'available' THEN 1 ELSE 0 END) "
            "AS out_of_service "
            "FROM winter_spaces s WHERE s.indoor = ?",
            (today.isoformat(), today.isoformat(), today.isoformat(), today.isoformat(), indoor),
        ).fetchone()
        by_kind.append(
            {
                "kind": label,
                "total": int(row["total"]),
                "free": int(row["free"] or 0),
                "occupied": int(row["occupied"] or 0),
                "out_of_service": int(row["out_of_service"] or 0),
            }
        )
    revenue = conn.execute(
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(monthly_cents), 0) AS mrr "
        "FROM winter_bookings WHERE status IN ('booked', 'stored') "
        "AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    ).fetchone()
    return {
        "as_of": today.isoformat(),
        "by_kind": by_kind,
        "active_bookings": int(revenue["bookings"]),
        "monthly_recurring_cents": int(revenue["mrr"]),
    }
