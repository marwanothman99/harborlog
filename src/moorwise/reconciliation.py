"""Bank reconciliation: statement lines matched against recorded payments.

Imported statement lines carry a signed amount (credit positive, debit
negative); payments are always positive, so only credit lines can match.
``auto_match`` pairs an unmatched credit line with an unmatched payment of
the same amount received within three days of the statement date, oldest
line and oldest payment first, strictly one-to-one: a payment already
claimed by any line is never reused. ``manual_match`` is the operator
override for lines outside that window, but the amounts must still agree
exactly -- a mismatch is refused, never adjusted. Ignored lines (bank
fees, transfers between own accounts) are terminal and leave the
unmatched totals without pretending to be income.

Imports are all-or-nothing: every line is validated before any row is
written, so a malformed statement file changes nothing. Lines are not
deduplicated on import -- two identical credits on one day can both be
real -- so re-importing the same statement is the operator's error to
avoid, visible immediately in the unmatched totals.
"""

from __future__ import annotations

import sqlite3
from collections import deque
from datetime import date, timedelta

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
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
    require_actor,
    require_choice,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bank_lines (
    id INTEGER PRIMARY KEY,
    statement_date TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents != 0),
    reference TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unmatched'
        CHECK (status IN ('unmatched', 'matched', 'ignored')),
    payment_id INTEGER REFERENCES payments(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'matched') = (payment_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS bank_lines_status_date
    ON bank_lines (status, statement_date, id);
CREATE UNIQUE INDEX IF NOT EXISTS bank_lines_payment_unique
    ON bank_lines (payment_id) WHERE payment_id IS NOT NULL;
"""

BANK_LINE_STATUSES = ("unmatched", "matched", "ignored")
MATCH_WINDOW_DAYS = 3

_LINE_FIELDS = {"statement_date", "description", "amount_cents", "reference"}
_REQUIRED_FIELDS = ("statement_date", "description", "amount_cents")

_SELECT_LINE = (
    "SELECT bl.*, p.invoice_id AS payment_invoice_id, "
    "p.received_date AS payment_received_date, p.method AS payment_method "
    "FROM bank_lines bl LEFT JOIN payments p ON p.id = bl.payment_id"
)


def _clean_line(raw: dict[str, object], position: int) -> tuple[str, str, int, str]:
    """Validate one import dict; ``position`` is 1-based for error messages."""
    unknown = sorted(set(raw) - _LINE_FIELDS)
    if unknown:
        raise ValidationError(
            "unknown_field",
            f"bank line {position} has unknown fields: {', '.join(unknown)}",
        )
    for field in _REQUIRED_FIELDS:
        if field not in raw:
            raise ValidationError("missing_field", f"bank line {position} is missing {field}")
    statement_date = raw["statement_date"]
    if not isinstance(statement_date, str):
        raise ValidationError(
            "invalid_date", f"bank line {position} statement_date must be an ISO date string"
        )
    parsed_date = parse_date(statement_date, f"bank line {position} statement_date")
    description = raw["description"]
    if not isinstance(description, str):
        raise ValidationError("blank_field", f"bank line {position} description must be text")
    clean_description = require_text(
        description, f"bank line {position} description", max_length=500
    )
    amount = raw["amount_cents"]
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise ValidationError(
            "invalid_amount",
            f"bank line {position} amount_cents must be a signed integer of cents",
        )
    if amount == 0:
        raise ValidationError("zero_amount", f"bank line {position} amount_cents must not be zero")
    reference = raw.get("reference", "")
    if not isinstance(reference, str):
        raise ValidationError("invalid_reference", f"bank line {position} reference must be text")
    clean_reference = reference.strip()
    if len(clean_reference) > 200:
        raise ValidationError(
            "field_too_long",
            f"bank line {position} reference must be at most 200 characters",
        )
    return parsed_date.isoformat(), clean_description, amount, clean_reference


def import_bank_lines(
    conn: sqlite3.Connection, actor: str, lines: list[dict[str, object]]
) -> list[dict[str, object]]:
    """Import statement lines as unmatched; all-or-nothing.

    Each line is a dict with ``statement_date`` (ISO date), ``description``,
    signed ``amount_cents`` (credit positive), and optional ``reference``.
    Every line is validated before the first insert, so one bad line
    rejects the whole statement.
    """
    clean_actor = require_actor(actor)
    if not lines:
        raise ValidationError("no_bank_lines", "no bank lines to import")
    cleaned = [_clean_line(raw, position) for position, raw in enumerate(lines, start=1)]
    imported_ids: list[int] = []
    with write_transaction(conn):
        created_at = utc_now()
        for statement_date, description, amount, reference in cleaned:
            cur = conn.execute(
                "INSERT INTO bank_lines (statement_date, description, amount_cents, "
                "reference, status, payment_id, created_at) "
                "VALUES (?, ?, ?, ?, 'unmatched', NULL, ?)",
                (statement_date, description, amount, reference, created_at),
            )
            line_id = int(cur.lastrowid or 0)
            audit(
                conn,
                clean_actor,
                "import",
                "bank_line",
                line_id,
                f"{statement_date} {amount}",
            )
            imported_ids.append(line_id)
    return [get_bank_line(conn, line_id) for line_id in imported_ids]


def get_bank_line(conn: sqlite3.Connection, line_id: int) -> dict[str, object]:
    require_positive(line_id, "line_id")
    return fetch_one(conn, _SELECT_LINE + " WHERE bl.id = ?", line_id, "bank_line")


def list_bank_lines(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    """Statement lines oldest first, optionally filtered by status."""
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", BANK_LINE_STATUSES)
    rows = conn.execute(
        _SELECT_LINE + " WHERE (? = '' OR bl.status = ?) ORDER BY bl.statement_date, bl.id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def auto_match(conn: sqlite3.Connection, actor: str) -> list[dict[str, object]]:
    """Match unmatched credit lines to payments; return the pairs made.

    A payment qualifies when its amount equals the line amount and it was
    received within ``MATCH_WINDOW_DAYS`` of the statement date. Lines are
    considered oldest first and each takes the oldest qualifying payment,
    so the pairing is deterministic and one-to-one. Debit lines never
    match: payments record money in, not out.
    """
    clean_actor = require_actor(actor)
    window = timedelta(days=MATCH_WINDOW_DAYS)
    matched: list[dict[str, object]] = []
    with write_transaction(conn):
        lines = conn.execute(
            "SELECT id, statement_date, amount_cents FROM bank_lines "
            "WHERE status = 'unmatched' AND amount_cents > 0 "
            "ORDER BY statement_date, id"
        ).fetchall()
        payments = conn.execute(
            "SELECT p.id, p.invoice_id, p.amount_cents, p.received_date "
            "FROM payments p WHERE NOT EXISTS "
            "(SELECT 1 FROM bank_lines bl WHERE bl.payment_id = p.id) "
            "ORDER BY p.received_date, p.id"
        ).fetchall()
        # Payments grouped by amount, oldest first. Lines are also oldest
        # first, so a payment received before a line's window opens can
        # never match that line or any later one and is dropped for good.
        by_amount: dict[int, deque[sqlite3.Row]] = {}
        for payment in payments:
            by_amount.setdefault(as_int(payment["amount_cents"]), deque()).append(payment)
        for line in lines:
            amount = as_int(line["amount_cents"])
            queue = by_amount.get(amount)
            if not queue:
                continue
            statement_date = date.fromisoformat(str(line["statement_date"]))
            while queue and date.fromisoformat(str(queue[0]["received_date"])) < (
                statement_date - window
            ):
                queue.popleft()
            if not queue:
                continue
            payment = queue[0]
            received_date = date.fromisoformat(str(payment["received_date"]))
            if received_date > statement_date + window:
                continue
            queue.popleft()
            line_id = as_int(line["id"])
            payment_id = as_int(payment["id"])
            conn.execute(
                "UPDATE bank_lines SET status = 'matched', payment_id = ? WHERE id = ?",
                (payment_id, line_id),
            )
            audit(
                conn,
                clean_actor,
                "match",
                "bank_line",
                line_id,
                f"payment {payment_id} amount {amount} auto",
            )
            matched.append(
                {
                    "bank_line_id": line_id,
                    "payment_id": payment_id,
                    "invoice_id": payment["invoice_id"],
                    "amount_cents": amount,
                    "statement_date": line["statement_date"],
                    "received_date": payment["received_date"],
                }
            )
    return matched


def manual_match(
    conn: sqlite3.Connection, actor: str, line_id: int, payment_id: int
) -> dict[str, object]:
    """Match one unmatched line to one payment, ignoring the date window.

    The amounts must agree exactly. A payment already claimed by another
    line, a line already matched, and an ignored line are all refused.
    """
    clean_actor = require_actor(actor)
    require_positive(line_id, "line_id")
    require_positive(payment_id, "payment_id")
    with write_transaction(conn):
        line = get_bank_line(conn, line_id)
        if line["status"] == "matched":
            raise StateError(
                "bank_line_already_matched",
                f"bank line {line_id} is already matched to payment {line['payment_id']}",
            )
        if line["status"] == "ignored":
            raise StateError(
                "bank_line_ignored", f"bank line {line_id} is ignored and cannot match"
            )
        payment_row = conn.execute(
            "SELECT id, amount_cents FROM payments WHERE id = ?", (payment_id,)
        ).fetchone()
        if payment_row is None:
            raise NotFoundError("payment_not_found", f"payment {payment_id} does not exist")
        claimed = conn.execute(
            "SELECT id FROM bank_lines WHERE payment_id = ?", (payment_id,)
        ).fetchone()
        if claimed is not None:
            raise ConflictError(
                "payment_already_matched",
                f"payment {payment_id} is already matched to bank line {claimed['id']}",
            )
        line_amount = as_int(line["amount_cents"])
        payment_amount = as_int(payment_row["amount_cents"])
        if line_amount != payment_amount:
            raise ConflictError(
                "amount_mismatch",
                f"bank line {line_id} is {line_amount} cents but payment "
                f"{payment_id} is {payment_amount} cents",
            )
        conn.execute(
            "UPDATE bank_lines SET status = 'matched', payment_id = ? WHERE id = ?",
            (payment_id, line_id),
        )
        audit(
            conn,
            clean_actor,
            "match",
            "bank_line",
            line_id,
            f"payment {payment_id} amount {line_amount} manual",
        )
    return get_bank_line(conn, line_id)


def ignore_line(conn: sqlite3.Connection, actor: str, line_id: int) -> dict[str, object]:
    """Mark an unmatched line ignored (fees, own-account transfers)."""
    clean_actor = require_actor(actor)
    require_positive(line_id, "line_id")
    with write_transaction(conn):
        line = get_bank_line(conn, line_id)
        if line["status"] == "matched":
            raise StateError(
                "bank_line_already_matched",
                f"bank line {line_id} is matched and cannot be ignored",
            )
        if line["status"] == "ignored":
            raise StateError("bank_line_ignored", f"bank line {line_id} is already ignored")
        conn.execute("UPDATE bank_lines SET status = 'ignored' WHERE id = ?", (line_id,))
        audit(conn, clean_actor, "ignore", "bank_line", line_id, str(line["amount_cents"]))
    return get_bank_line(conn, line_id)


def reconciliation_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Counts and signed totals per status, plus unmatched payments.

    Unmatched credit and debit totals are reported separately as well as
    netted: a net of zero can hide a missing receipt behind a bank fee.
    """
    rows = conn.execute(
        "SELECT status, COUNT(*) AS lines, "
        "COALESCE(SUM(amount_cents), 0) AS total_cents, "
        "COALESCE(SUM(CASE WHEN amount_cents > 0 THEN amount_cents END), 0) "
        "AS credit_cents, "
        "COALESCE(SUM(CASE WHEN amount_cents < 0 THEN amount_cents END), 0) "
        "AS debit_cents "
        "FROM bank_lines GROUP BY status"
    ).fetchall()
    by_status = {str(row["status"]): row for row in rows}
    statuses = [
        {
            "status": status,
            "lines": int(by_status[status]["lines"]) if status in by_status else 0,
            "total_cents": (int(by_status[status]["total_cents"]) if status in by_status else 0),
            "credit_cents": (int(by_status[status]["credit_cents"]) if status in by_status else 0),
            "debit_cents": (int(by_status[status]["debit_cents"]) if status in by_status else 0),
        }
        for status in BANK_LINE_STATUSES
    ]
    unmatched = statuses[0]
    matched = statuses[1]
    ignored = statuses[2]
    payments_row = conn.execute(
        "SELECT COUNT(*) AS payments, COALESCE(SUM(p.amount_cents), 0) AS total_cents "
        "FROM payments p WHERE NOT EXISTS "
        "(SELECT 1 FROM bank_lines bl WHERE bl.payment_id = p.id)"
    ).fetchone()
    return {
        "statuses": statuses,
        "total_lines": sum(as_int(entry["lines"]) for entry in statuses),
        "unmatched_count": unmatched["lines"],
        "unmatched_total_cents": unmatched["total_cents"],
        "unmatched_credit_cents": unmatched["credit_cents"],
        "unmatched_debit_cents": unmatched["debit_cents"],
        "matched_count": matched["lines"],
        "matched_total_cents": matched["total_cents"],
        "ignored_count": ignored["lines"],
        "ignored_total_cents": ignored["total_cents"],
        "unmatched_payments_count": int(payments_row["payments"]),
        "unmatched_payments_total_cents": int(payments_row["total_cents"]),
    }
