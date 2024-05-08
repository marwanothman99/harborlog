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

from moorwise import store, validate
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import get_customer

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
    clean_code = validate.require_code(code, "code")
    clean_kind = validate.require_choice(kind, "kind", KEY_KINDS)
    with store.write_transaction(conn):
        store.require_unique(conn, "access_keys", "code", clean_code, "duplicate_key_code")
        key_id = store.insert_row(
            conn,
            "INSERT INTO access_keys (code, kind, status, created_at) "
            "VALUES (?, ?, 'available', ?)",
            (clean_code, clean_kind, store.utc_now()),
        )
        store.audit(conn, actor, "create", "access_key", key_id, clean_code)
    return get_key(conn, key_id)


def get_key(conn: sqlite3.Connection, key_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _KEY_QUERY, key_id, "key_id", "access_key")


def list_keys(
    conn: sqlite3.Connection, *, kind: str = "", status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (kind, "kind", KEY_KINDS), (status, "status", KEY_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM access_keys "
        "WHERE (? = '' OR kind = ?) AND (? = '' OR status = ?) "
        "ORDER BY code LIMIT ?",
        (kind, kind, status, status, limit),
    )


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
    issued = validate.parse_date(issued_on, "issued_on")
    due = validate.parse_date(due_on, "due_on")
    if due < issued:
        raise ValidationError("due_before_issued", "due_on must not be before issued_on")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    with store.write_transaction(conn):
        key = get_key(conn, key_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(key, "available", "key_not_available", "access key", key_id)
        held = store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM key_issues WHERE customer_id = ? AND status = 'issued'",
            (customer_id,),
        )
        if held >= MAX_ISSUED_PER_CUSTOMER:
            raise ConflictError(
                "customer_key_limit",
                f"customer {customer_id} already holds {MAX_ISSUED_PER_CUSTOMER} issued keys",
            )
        issue_id = store.insert_row(
            conn,
            "INSERT INTO key_issues "
            "(key_id, customer_id, issued_on, due_on, deposit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'issued', ?)",
            (
                key_id,
                customer_id,
                issued.isoformat(),
                due.isoformat(),
                deposit_cents,
                store.utc_now(),
            ),
        )
        conn.execute("UPDATE access_keys SET status = 'issued' WHERE id = ?", (key_id,))
        store.audit(
            conn,
            actor,
            "issue",
            "key_issue",
            issue_id,
            f"key {key['code']} to customer {customer_id} due {due.isoformat()}",
        )
    return get_issue(conn, issue_id)


def get_issue(conn: sqlite3.Connection, issue_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _ISSUE_QUERY, issue_id, "issue_id", "key_issue")


def list_issues(
    conn: sqlite3.Connection, *, customer_id: int = 0, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ISSUE_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT i.*, k.code AS key_code, k.kind AS key_kind, c.name AS customer_name "
        "FROM key_issues i "
        "JOIN access_keys k ON k.id = i.key_id "
        "JOIN customers c ON c.id = i.customer_id "
        "WHERE (? = 0 OR i.customer_id = ?) AND (? = '' OR i.status = ?) "
        "ORDER BY i.due_on, i.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    )


def return_key(
    conn: sqlite3.Connection, actor: str, issue_id: int, returned_on: str = ""
) -> dict[str, object]:
    returned = validate.parse_date(returned_on, "returned_on") if returned_on else date.today()
    with store.write_transaction(conn):
        issue = get_issue(conn, issue_id)
        store.require_state(issue, "issued", "invalid_issue_transition", "key issue", issue_id)
        if returned < validate.parse_date(str(issue["issued_on"]), "issued_on"):
            raise ValidationError(
                "returned_before_issued", "returned_on must not be before issued_on"
            )
        conn.execute(
            "UPDATE key_issues SET status = 'returned', returned_on = ? WHERE id = ?",
            (returned.isoformat(), issue_id),
        )
        conn.execute(
            "UPDATE access_keys SET status = 'available' WHERE id = ?",
            (store.as_int(issue["key_id"]),),
        )
        store.audit(
            conn, actor, "return", "key_issue", issue_id, f"key {issue['key_code']} returned"
        )
    return get_issue(conn, issue_id)


def mark_lost(conn: sqlite3.Connection, actor: str, key_id: int) -> dict[str, object]:
    """Mark a device lost, whether it was on the shelf or out with a customer."""
    with store.write_transaction(conn):
        key = get_key(conn, key_id)
        store.require_state(key, ("available", "issued"), "key_not_loseable", "access key", key_id)
        open_issue = store.fetch_first(
            conn, "SELECT id FROM key_issues WHERE key_id = ? AND status = 'issued'", (key_id,)
        )
        if open_issue is not None:
            store.set_status(
                conn,
                actor,
                "key_issues",
                store.as_int(open_issue[0]),
                "lost",
                action="lost",
                detail=f"key {key['code']}",
            )
        store.set_status(
            conn, actor, "access_keys", key_id, "lost", action="lost", detail=str(key["code"])
        )
    return get_key(conn, key_id)


def retire_key(conn: sqlite3.Connection, actor: str, key_id: int) -> dict[str, object]:
    """Retire a device permanently; only shelf or lost devices can retire."""
    with store.write_transaction(conn):
        key = get_key(conn, key_id)
        store.require_state(key, ("available", "lost"), "key_not_retireable", "access key", key_id)
        store.set_status(
            conn,
            actor,
            "access_keys",
            key_id,
            "retired",
            action="retire",
            detail=str(key["code"]),
        )
    return get_key(conn, key_id)


def overdue_issues(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Issued devices past their due date, most overdue first."""
    if not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    return store.fetch_all(
        conn,
        "SELECT i.*, k.code AS key_code, k.kind AS key_kind, c.name AS customer_name, "
        "CAST(julianday(?) - julianday(i.due_on) AS INTEGER) AS days_overdue "
        "FROM key_issues i "
        "JOIN access_keys k ON k.id = i.key_id "
        "JOIN customers c ON c.id = i.customer_id "
        "WHERE i.status = 'issued' AND i.due_on < ? "
        "ORDER BY i.due_on, i.id",
        (today.isoformat(), today.isoformat()),
    )


def keys_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Shelf counts by status/kind, overdue count, and deposits still held."""
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM access_keys GROUP BY status", KEY_STATUSES
    )
    by_kind = store.grouped_counts(
        conn, "SELECT kind, COUNT(*) FROM access_keys GROUP BY kind", KEY_KINDS
    )
    return {
        "total_keys": sum(by_status.values()),
        "by_status": by_status,
        "by_kind": by_kind,
        "issued": by_status["issued"],
        "overdue": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM key_issues WHERE status = 'issued' AND due_on < ?",
            (today.isoformat(),),
        ),
        "deposits_held_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(deposit_cents), 0) FROM key_issues WHERE status = 'issued'",
        ),
    }
