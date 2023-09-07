"""Guest and vehicle access passes for the marina gate.

A pass is valid for an inclusive date window of at most 30 days. The
office rules that keep the gate list honest live here: a customer may
hold at most five active passes overlapping any one window, and one
vehicle plate may hold only one active pass at a time.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer
from moorwise.store import audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import parse_date, require_choice, require_positive, require_text

PASS_KINDS = ("guest", "vehicle")
PASS_STATUSES = ("active", "revoked")
MAX_WINDOW_DAYS = 30
MAX_ACTIVE_PER_CUSTOMER = 5
EXPIRING_SOON_DAYS = 7

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS access_passes (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    holder_name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('guest', 'vehicle')),
    plate TEXT NOT NULL DEFAULT '',
    valid_from TEXT NOT NULL,
    valid_to TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked')),
    created_at TEXT NOT NULL,
    CHECK (valid_to >= valid_from)
);
CREATE INDEX IF NOT EXISTS access_passes_customer_window
    ON access_passes (customer_id, status, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS access_passes_plate_window
    ON access_passes (plate, status, valid_from, valid_to);
"""

_SELECT = (
    "SELECT p.*, c.name AS customer_name FROM access_passes p "
    "JOIN customers c ON c.id = p.customer_id"
)


def _normalise_plate(plate: str, kind: str) -> str:
    """Plates compare equal regardless of case or spacing at the gate."""
    normalised = "".join(plate.split()).upper()
    if kind == "vehicle":
        if not normalised:
            raise ValidationError("plate_required", "a vehicle pass requires a plate")
        if len(normalised) > 16:
            raise ValidationError("plate_too_long", "plate must be at most 16 characters")
        return normalised
    if normalised:
        raise ValidationError("plate_not_allowed_for_guest", "a guest pass must not carry a plate")
    return ""


def issue_pass(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    holder_name: str,
    kind: str,
    plate: str = "",
    valid_from: str,
    valid_to: str,
) -> dict[str, object]:
    clean_holder = require_text(holder_name, "holder_name")
    clean_kind = require_choice(kind, "kind", PASS_KINDS)
    clean_plate = _normalise_plate(plate, clean_kind)
    start = parse_date(valid_from, "valid_from")
    end = parse_date(valid_to, "valid_to")
    if end < start:
        raise ValidationError(
            "invalid_pass_window",
            f"valid_to {end.isoformat()} is before valid_from {start.isoformat()}",
        )
    # The window is inclusive at both ends: a same-day pass is one day.
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise ValidationError(
            "pass_window_too_long",
            f"a pass may cover at most {MAX_WINDOW_DAYS} days " f"(got {(end - start).days + 1})",
        )
    with write_transaction(conn):
        # Re-read inside the lock so the counts below cannot race another
        # issue for the same customer or plate.
        customer = get_customer(conn, customer_id)
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active",
                f"customer {customer_id} is {customer['status']}; "
                "passes are issued to active customers only",
            )
        overlapping = conn.execute(
            "SELECT COUNT(*) FROM access_passes WHERE customer_id = ? "
            "AND status = 'active' AND valid_from <= ? AND valid_to >= ?",
            (customer_id, end.isoformat(), start.isoformat()),
        ).fetchone()[0]
        if int(overlapping) >= MAX_ACTIVE_PER_CUSTOMER:
            raise ConflictError(
                "pass_limit_reached",
                f"customer {customer_id} already holds "
                f"{MAX_ACTIVE_PER_CUSTOMER} active passes overlapping "
                f"{start.isoformat()}..{end.isoformat()}",
            )
        if clean_plate:
            clash = conn.execute(
                "SELECT id FROM access_passes WHERE plate = ? "
                "AND status = 'active' AND valid_from <= ? AND valid_to >= ?",
                (clean_plate, end.isoformat(), start.isoformat()),
            ).fetchone()
            if clash:
                raise ConflictError(
                    "plate_already_passed",
                    f"plate {clean_plate} already holds active pass {clash[0]} "
                    "overlapping this window",
                )
        cur = conn.execute(
            "INSERT INTO access_passes (customer_id, holder_name, kind, plate, "
            "valid_from, valid_to, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                customer_id,
                clean_holder,
                clean_kind,
                clean_plate,
                start.isoformat(),
                end.isoformat(),
                utc_now(),
            ),
        )
        pass_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "issue",
            "access_pass",
            pass_id,
            f"{clean_kind} {clean_plate or clean_holder} "
            f"{start.isoformat()}..{end.isoformat()}",
        )
    return get_pass(conn, pass_id)


def get_pass(conn: sqlite3.Connection, pass_id: int) -> dict[str, object]:
    require_positive(pass_id, "pass_id")
    return fetch_one(conn, f"{_SELECT} WHERE p.id = ?", pass_id, "access_pass")


def list_passes(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if customer_id:
        require_positive(customer_id, "customer_id")
    if status:
        require_choice(status, "status", PASS_STATUSES)
    rows = conn.execute(
        f"{_SELECT} WHERE (? = 0 OR p.customer_id = ?) "
        "AND (? = '' OR p.status = ?) ORDER BY p.valid_from, p.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def revoke_pass(conn: sqlite3.Connection, actor: str, pass_id: int) -> dict[str, object]:
    with write_transaction(conn):
        current = get_pass(conn, pass_id)
        if current["status"] != "active":
            raise StateError(
                "invalid_pass_transition",
                f"pass {pass_id} is {current['status']}; only an active " "pass can be revoked",
            )
        conn.execute("UPDATE access_passes SET status = 'revoked' WHERE id = ?", (pass_id,))
        audit(conn, actor, "revoke", "access_pass", pass_id)
    return get_pass(conn, pass_id)


def check_pass(conn: sqlite3.Connection, *, pass_id: int, on_date: str) -> dict[str, object]:
    """Answer the gate question for one pass on one date, with the reason."""
    day = parse_date(on_date, "on_date")
    found = get_pass(conn, pass_id)
    if found["status"] == "revoked":
        valid, reason = False, "revoked"
    elif day.isoformat() < str(found["valid_from"]):
        valid, reason = False, "not_yet_started"
    elif day.isoformat() > str(found["valid_to"]):
        valid, reason = False, "expired"
    else:
        valid, reason = True, "valid"
    return {"pass_id": pass_id, "on_date": day.isoformat(), "valid": valid, "reason": reason}


def passes_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Passes live today by kind, plus those expiring within a week."""
    horizon = (today + timedelta(days=EXPIRING_SOON_DAYS)).isoformat()
    counts = {"guest": 0, "vehicle": 0}
    for row in conn.execute(
        "SELECT kind, COUNT(*) FROM access_passes WHERE status = 'active' "
        "AND valid_from <= ? AND valid_to >= ? GROUP BY kind",
        (today.isoformat(), today.isoformat()),
    ).fetchall():
        counts[str(row[0])] = int(row[1])
    expiring = rows_to_dicts(
        conn.execute(
            f"{_SELECT} WHERE p.status = 'active' AND p.valid_to >= ? "
            "AND p.valid_to <= ? ORDER BY p.valid_to, p.id",
            (today.isoformat(), horizon),
        ).fetchall()
    )
    return {
        "as_of": today.isoformat(),
        "active_today": {**counts, "total": counts["guest"] + counts["vehicle"]},
        "expiring_within_7_days": expiring,
    }
