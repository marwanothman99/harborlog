"""Access key and fob management.

Physical access devices (fobs, keys, cards) are tracked individually by
code. A device is either on the shelf (``available``), out with a customer
(``issued``), ``lost``, or ``retired``. Every outing is a row in
``key_issues`` carrying the dates and the deposit taken; the device row
only mirrors the current state so the shelf can be listed without a join.

Rules are enforced inside the write transaction, re-reading under the
lock: only an available device can be issued, a customer may hold at most
four issued devices at once, returning frees the device, and a lost
device can be retired but never re-issued. Deposits are recorded, not
moved; ``keys_report`` totals the deposits held against devices that are
still out.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_non_negative,
    require_positive,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS access_keys (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('fob', 'key', 'card')),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'issued', 'lost', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS key_issues (
    id INTEGER PRIMARY KEY,
    key_id INTEGER NOT NULL REFERENCES access_keys(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    issued_on TEXT NOT NULL,
    due_on TEXT NOT NULL,
    returned_on TEXT,
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'issued'
        CHECK (status IN ('issued', 'returned', 'lost')),
    created_at TEXT NOT NULL,
    CHECK (due_on >= issued_on)
);
CREATE INDEX IF NOT EXISTS key_issues_customer_status
    ON key_issues (customer_id, status);
CREATE INDEX IF NOT EXISTS key_issues_key_status
    ON key_issues (key_id, status);
"""

KEY_KINDS = ("fob", "key", "card")
KEY_STATUSES = ("available", "issued", "lost", "retired")
ISSUE_STATUSES = ("issued", "returned", "lost")
MAX_ISSUED_PER_CUSTOMER = 4

_KEY_QUERY = "SELECT * FROM access_keys WHERE id = ?"
_ISSUE_QUERY = """
SELECT i.*, k.code AS key_code, k.kind AS key_kind, c.name AS customer_name
FROM key_issues i
JOIN access_keys k ON k.id = i.key_id
JOIN customers c ON c.id = i.customer_id
WHERE i.id = ?
"""


def create_key(conn: sqlite3.Connection, actor: str, *, code: str, kind: str) -> dict[str, object]:
    clean_code = require_code(code, "code")
    clean_kind = require_choice(kind, "kind", KEY_KINDS)
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM access_keys WHERE code = ?", (clean_code,)).fetchone()
        if clash is not None:
            raise ConflictError(
                "duplicate_key_code", f"an access key with code {clean_code} already exists"
            )
        cursor = conn.execute(
            "INSERT INTO access_keys (code, kind, status, created_at) "
            "VALUES (?, ?, 'available', ?)",
            (clean_code, clean_kind, utc_now()),
        )
        key_id = as_int(cursor.lastrowid)
        audit(conn, actor, "create", "access_key", key_id, clean_code)
    return get_key(conn, key_id)


def get_key(conn: sqlite3.Connection, key_id: int) -> dict[str, object]:
    return fetch_one(conn, _KEY_QUERY, require_positive(key_id, "key_id"), "access_key")


def list_keys(
    conn: sqlite3.Connection, *, kind: str = "", status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if kind:
        require_choice(kind, "kind", KEY_KINDS)
    if status:
        require_choice(status, "status", KEY_STATUSES)
    rows = conn.execute(
        "SELECT * FROM access_keys "
        "WHERE (? = '' OR kind = ?) AND (? = '' OR status = ?) "
        "ORDER BY code LIMIT ?",
        (kind, kind, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def issue_key(
    conn: sqlite3.Connection,
    actor: str,
    *,
    key_id: int,
    customer_id: int,
    issued_on: str,
    due_on: str,
    deposit_cents: int = 0,
) -> dict[str, object]:
    issued = parse_date(issued_on, "issued_on")
    due = parse_date(due_on, "due_on")
    if due < issued:
        raise ValidationError("due_before_issued", "due_on must not be before issued_on")
    require_non_negative(deposit_cents, "deposit_cents")
    with write_transaction(conn):
        key = get_key(conn, key_id)
        customer = get_customer(conn, customer_id)
        if customer["status"] != "active":
            raise StateError(
                "customer_not_active", f"customer {customer_id} is {customer['status']}"
            )
        if key["status"] != "available":
            raise StateError(
                "key_not_available", f"access key {key_id} is {key['status']}, not available"
            )
        held = conn.execute(
            "SELECT COUNT(*) FROM key_issues WHERE customer_id = ? AND status = 'issued'",
            (customer_id,),
        ).fetchone()
        if held is not None and as_int(held[0]) >= MAX_ISSUED_PER_CUSTOMER:
            raise ConflictError(
                "customer_key_limit",
                f"customer {customer_id} already holds {MAX_ISSUED_PER_CUSTOMER} issued keys",
            )
        cursor = conn.execute(
            "INSERT INTO key_issues "
            "(key_id, customer_id, issued_on, due_on, deposit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'issued', ?)",
            (key_id, customer_id, issued.isoformat(), due.isoformat(), deposit_cents, utc_now()),
        )
        issue_id = as_int(cursor.lastrowid)
        conn.execute("UPDATE access_keys SET status = 'issued' WHERE id = ?", (key_id,))
        audit(
            conn,
            actor,
            "issue",
            "key_issue",
            issue_id,
            f"key {key['code']} to customer {customer_id} due {due.isoformat()}",
        )
    return get_issue(conn, issue_id)


def get_issue(conn: sqlite3.Connection, issue_id: int) -> dict[str, object]:
    return fetch_one(conn, _ISSUE_QUERY, require_positive(issue_id, "issue_id"), "key_issue")


def list_issues(
    conn: sqlite3.Connection, *, customer_id: int = 0, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", ISSUE_STATUSES)
    rows = conn.execute(
        "SELECT i.*, k.code AS key_code, k.kind AS key_kind, c.name AS customer_name "
        "FROM key_issues i "
        "JOIN access_keys k ON k.id = i.key_id "
        "JOIN customers c ON c.id = i.customer_id "
        "WHERE (? = 0 OR i.customer_id = ?) AND (? = '' OR i.status = ?) "
        "ORDER BY i.due_on, i.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def return_key(
    conn: sqlite3.Connection, actor: str, issue_id: int, returned_on: str = ""
) -> dict[str, object]:
    returned = parse_date(returned_on, "returned_on") if returned_on else date.today()
    with write_transaction(conn):
        issue = get_issue(conn, issue_id)
        if issue["status"] != "issued":
            raise StateError(
                "invalid_issue_transition",
                f"key issue {issue_id} is {issue['status']}, not issued",
            )
        if returned < parse_date(str(issue["issued_on"]), "issued_on"):
            raise ValidationError(
                "returned_before_issued", "returned_on must not be before issued_on"
            )
        conn.execute(
            "UPDATE key_issues SET status = 'returned', returned_on = ? WHERE id = ?",
            (returned.isoformat(), issue_id),
        )
        conn.execute(
            "UPDATE access_keys SET status = 'available' WHERE id = ?",
            (as_int(issue["key_id"]),),
        )
        audit(conn, actor, "return", "key_issue", issue_id, f"key {issue['key_code']} returned")
    return get_issue(conn, issue_id)


def mark_lost(conn: sqlite3.Connection, actor: str, key_id: int) -> dict[str, object]:
    """Mark a device lost, whether it was on the shelf or out with a customer."""
    with write_transaction(conn):
        key = get_key(conn, key_id)
        if key["status"] not in ("available", "issued"):
            raise StateError(
                "key_not_loseable", f"access key {key_id} is {key['status']}, cannot mark lost"
            )
        open_issue = conn.execute(
            "SELECT id FROM key_issues WHERE key_id = ? AND status = 'issued'", (key_id,)
        ).fetchone()
        if open_issue is not None:
            conn.execute(
                "UPDATE key_issues SET status = 'lost' WHERE id = ?", (as_int(open_issue[0]),)
            )
            audit(conn, actor, "lost", "key_issue", as_int(open_issue[0]), f"key {key['code']}")
        conn.execute("UPDATE access_keys SET status = 'lost' WHERE id = ?", (key_id,))
        audit(conn, actor, "lost", "access_key", key_id, str(key["code"]))
    return get_key(conn, key_id)


def retire_key(conn: sqlite3.Connection, actor: str, key_id: int) -> dict[str, object]:
    """Retire a device permanently; only shelf or lost devices can retire."""
    with write_transaction(conn):
        key = get_key(conn, key_id)
        if key["status"] not in ("available", "lost"):
            raise StateError(
                "key_not_retireable",
                f"access key {key_id} is {key['status']}; only available or lost keys retire",
            )
        conn.execute("UPDATE access_keys SET status = 'retired' WHERE id = ?", (key_id,))
        audit(conn, actor, "retire", "access_key", key_id, str(key["code"]))
    return get_key(conn, key_id)


def overdue_issues(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Issued devices past their due date, most overdue first."""
    if not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    rows = conn.execute(
        "SELECT i.*, k.code AS key_code, k.kind AS key_kind, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(i.due_on) AS INTEGER) AS days_overdue "
        "FROM key_issues i "
        "JOIN access_keys k ON k.id = i.key_id "
        "JOIN customers c ON c.id = i.customer_id "
        "WHERE i.status = 'issued' AND i.due_on < ? "
        "ORDER BY i.due_on, i.id",
        (today.isoformat(), today.isoformat()),
    ).fetchall()
    return rows_to_dicts(rows)


def keys_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Shelf counts by status/kind, overdue count, and deposits still held."""
    by_status = {status: 0 for status in KEY_STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) FROM access_keys GROUP BY status").fetchall():
        by_status[str(row[0])] = as_int(row[1])
    by_kind = {kind: 0 for kind in KEY_KINDS}
    for row in conn.execute("SELECT kind, COUNT(*) FROM access_keys GROUP BY kind").fetchall():
        by_kind[str(row[0])] = as_int(row[1])
    held = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(deposit_cents), 0) FROM key_issues "
        "WHERE status = 'issued'"
    ).fetchone()
    overdue = conn.execute(
        "SELECT COUNT(*) FROM key_issues WHERE status = 'issued' AND due_on < ?",
        (today.isoformat(),),
    ).fetchone()
    return {
        "total_keys": sum(by_status.values()),
        "by_status": by_status,
        "by_kind": by_kind,
        "issued": by_status["issued"],
        "overdue": as_int(overdue[0]) if overdue is not None else 0,
        "deposits_held_cents": as_int(held[1]) if held is not None else 0,
    }
