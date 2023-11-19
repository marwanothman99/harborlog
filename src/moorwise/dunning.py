"""Dunning reminders for overdue invoices.

An issued or partially paid invoice enters dunning once it is at least
seven days past its due date. The stage is a pure function of days
overdue (stage 1 at 7 days, stage 2 at 30, stage 3 at 60), and each
stage is sent at most once per invoice: the ``UNIQUE(invoice_id, stage)``
constraint plus the candidate query's exclusion of already-sent stages
make a rerun a no-op. A notice snapshots the balance chased at send
time, so later payments never rewrite what the customer was told.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise.errors import ValidationError
from moorwise.store import audit, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import require_actor, require_positive

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dunning_notices (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    stage INTEGER NOT NULL CHECK (stage BETWEEN 1 AND 3),
    sent_on TEXT NOT NULL,
    balance_cents INTEGER NOT NULL CHECK (balance_cents >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (invoice_id, stage)
);
CREATE INDEX IF NOT EXISTS dunning_notices_customer
    ON dunning_notices (customer_id, sent_on);
"""

# Stage -> minimum days overdue. Checked highest first so an invoice
# first seen at 60+ days goes straight to stage 3.
STAGE_THRESHOLDS = ((3, 60), (2, 30), (1, 7))
DUNNING_STAGES = (1, 2, 3)


def dunning_stage(days_overdue: int) -> int:
    """Stage for a days-overdue count; 0 means not yet in dunning."""
    if isinstance(days_overdue, bool) or not isinstance(days_overdue, int):
        raise ValidationError("invalid_days_overdue", "days_overdue must be an integer")
    for stage, threshold in STAGE_THRESHOLDS:
        if days_overdue >= threshold:
            return stage
    return 0


def _require_today(today: date) -> date:
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date (YYYY-MM-DD)")
    return today


def dunning_candidates(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Overdue issued/partial invoices whose current stage is unsent.

    One set-based query: balances are line totals minus payments, and
    invoices whose computed stage already has a notice are excluded.
    Oldest due date first, so a run chases the stalest debt first.
    """
    checked = _require_today(today)
    # Stage 1 starts at 7 days overdue, so nothing due after this
    # cutoff can be a candidate.
    cutoff = (checked - timedelta(days=7)).isoformat()
    rows = conn.execute(
        "WITH balances AS ("
        "SELECT i.id AS invoice_id, i.customer_id, c.name AS customer_name, "
        "i.due_date, i.status AS invoice_status, "
        "CAST(julianday(?) - julianday(i.due_date) AS INTEGER) AS days_overdue, "
        "COALESCE((SELECT SUM(quantity * unit_cents) FROM invoice_lines "
        "WHERE invoice_id = i.id), 0) AS total_cents, "
        "COALESCE((SELECT SUM(amount_cents) FROM payments "
        "WHERE invoice_id = i.id), 0) AS paid_cents "
        "FROM invoices i JOIN customers c ON c.id = i.customer_id "
        "WHERE i.status IN ('issued', 'partial') AND i.due_date <= ?"
        "), staged AS ("
        "SELECT *, total_cents - paid_cents AS balance_cents, "
        "CASE WHEN days_overdue >= 60 THEN 3 "
        "WHEN days_overdue >= 30 THEN 2 ELSE 1 END AS stage "
        "FROM balances"
        ") "
        "SELECT * FROM staged WHERE balance_cents > 0 "
        "AND NOT EXISTS (SELECT 1 FROM dunning_notices n "
        "WHERE n.invoice_id = staged.invoice_id AND n.stage = staged.stage) "
        "ORDER BY due_date, invoice_id",
        (checked.isoformat(), cutoff),
    ).fetchall()
    return rows_to_dicts(rows)


def run_dunning(conn: sqlite3.Connection, actor: str, today: date) -> list[dict[str, object]]:
    """Send the current stage notice for every candidate; return created.

    Candidates are re-read inside the write transaction, so the balance
    snapshot and the already-sent check cannot race a payment or a
    concurrent run. Rerunning on the same day (or any day before the
    next stage threshold) creates nothing.
    """
    checked = _require_today(today)
    clean_actor = require_actor(actor)
    created: list[dict[str, object]] = []
    with write_transaction(conn):
        sent_on = checked.isoformat()
        created_at = utc_now()
        for candidate in dunning_candidates(conn, checked):
            cur = conn.execute(
                "INSERT INTO dunning_notices (invoice_id, customer_id, stage, "
                "sent_on, balance_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    candidate["invoice_id"],
                    candidate["customer_id"],
                    candidate["stage"],
                    sent_on,
                    candidate["balance_cents"],
                    created_at,
                ),
            )
            notice_id = int(cur.lastrowid or 0)
            audit(
                conn,
                clean_actor,
                "send",
                "dunning_notice",
                notice_id,
                f"invoice {candidate['invoice_id']} stage {candidate['stage']} "
                f"balance {candidate['balance_cents']}",
            )
            created.append(
                {
                    "id": notice_id,
                    "invoice_id": candidate["invoice_id"],
                    "customer_id": candidate["customer_id"],
                    "customer_name": candidate["customer_name"],
                    "stage": candidate["stage"],
                    "sent_on": sent_on,
                    "balance_cents": candidate["balance_cents"],
                    "days_overdue": candidate["days_overdue"],
                    "due_date": candidate["due_date"],
                    "created_at": created_at,
                }
            )
    return created


def list_notices(
    conn: sqlite3.Connection,
    *,
    invoice_id: int = 0,
    customer_id: int = 0,
    stage: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    """Sent notices, oldest first, optionally filtered."""
    require_positive(limit, "limit")
    if invoice_id:
        require_positive(invoice_id, "invoice_id")
    if customer_id:
        require_positive(customer_id, "customer_id")
    if stage and stage not in DUNNING_STAGES:
        raise ValidationError("invalid_stage", f"stage must be one of {DUNNING_STAGES}")
    rows = conn.execute(
        "SELECT n.*, c.name AS customer_name, i.due_date, "
        "i.status AS invoice_status "
        "FROM dunning_notices n "
        "JOIN customers c ON c.id = n.customer_id "
        "JOIN invoices i ON i.id = n.invoice_id "
        "WHERE (? = 0 OR n.invoice_id = ?) "
        "AND (? = 0 OR n.customer_id = ?) "
        "AND (? = 0 OR n.stage = ?) "
        "ORDER BY n.sent_on, n.id LIMIT ?",
        (invoice_id, invoice_id, customer_id, customer_id, stage, stage, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def dunning_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Notice counts and chased balance by stage, zero-filled."""
    rows = conn.execute(
        "SELECT stage, COUNT(*) AS notices, "
        "COALESCE(SUM(balance_cents), 0) AS balance_cents "
        "FROM dunning_notices GROUP BY stage"
    ).fetchall()
    by_stage = {int(row["stage"]): row for row in rows}
    stages = [
        {
            "stage": stage,
            "notices": int(by_stage[stage]["notices"]) if stage in by_stage else 0,
            "balance_cents": (int(by_stage[stage]["balance_cents"]) if stage in by_stage else 0),
        }
        for stage in DUNNING_STAGES
    ]
    return {
        "stages": stages,
        "total_notices": sum(int(entry["notices"]) for entry in stages),
        "total_balance_chased_cents": sum(int(entry["balance_cents"]) for entry in stages),
    }
