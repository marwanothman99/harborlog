"""Security deposits ledger.

A deposit is held against a source booking (a contract, a reservation, or
another named source) and is then settled in pieces: part may be returned
to the customer, part forfeited with a reason, and part applied to an
invoice as a payment. The three dispositions are tracked separately and
their sum can never exceed the amount held; asking for more than the
remaining balance is refused, never clamped.

Status is derived from the disposition amounts on every change:

- ``held``: nothing settled yet, the full amount remains.
- ``partially_returned``: some amount settled. This covers both a partial
  settlement with money still held and a fully settled deposit that was
  split between forfeiture and return/application.
- ``returned``: fully settled with no forfeiture (returned in cash and/or
  applied to invoices).
- ``forfeited``: the whole amount was forfeited.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import get_invoice, record_payment
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import get_customer
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS deposits (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    source TEXT NOT NULL CHECK (source IN ('contract', 'reservation', 'other')),
    source_id INTEGER NOT NULL DEFAULT 0 CHECK (source_id >= 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'held'
        CHECK (status IN ('held', 'partially_returned', 'returned', 'forfeited')),
    returned_cents INTEGER NOT NULL DEFAULT 0 CHECK (returned_cents >= 0),
    forfeited_cents INTEGER NOT NULL DEFAULT 0 CHECK (forfeited_cents >= 0),
    applied_cents INTEGER NOT NULL DEFAULT 0 CHECK (applied_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (returned_cents + forfeited_cents + applied_cents <= amount_cents)
);
CREATE INDEX IF NOT EXISTS deposits_customer_status
    ON deposits (customer_id, status);
"""

DEPOSIT_SOURCES = ("contract", "reservation", "other")
DEPOSIT_STATUSES = ("held", "partially_returned", "returned", "forfeited")


def _remaining(deposit: dict[str, object]) -> int:
    settled = (
        as_int(deposit["returned_cents"])
        + as_int(deposit["forfeited_cents"])
        + as_int(deposit["applied_cents"])
    )
    return as_int(deposit["amount_cents"]) - settled


def _status_for(amount: int, returned: int, forfeited: int, applied: int) -> str:
    settled = returned + forfeited + applied
    if settled == 0:
        return "held"
    if settled < amount:
        return "partially_returned"
    if forfeited == amount:
        return "forfeited"
    if forfeited == 0:
        return "returned"
    return "partially_returned"


def _with_remaining(deposit: dict[str, object]) -> dict[str, object]:
    deposit["remaining_cents"] = _remaining(deposit)
    return deposit


def _settle(
    conn: sqlite3.Connection,
    actor: str,
    deposit: dict[str, object],
    *,
    returned: int = 0,
    forfeited: int = 0,
    applied: int = 0,
    action: str,
    detail: str,
) -> None:
    """Add one disposition inside the caller's transaction and re-derive status."""
    deposit_id = as_int(deposit["id"])
    amount = returned + forfeited + applied
    remaining = _remaining(deposit)
    if amount > remaining:
        raise ConflictError(
            "deposit_insufficient",
            f"deposit {deposit_id} has {remaining} cents remaining; " f"cannot settle {amount}",
        )
    new_returned = as_int(deposit["returned_cents"]) + returned
    new_forfeited = as_int(deposit["forfeited_cents"]) + forfeited
    new_applied = as_int(deposit["applied_cents"]) + applied
    status = _status_for(as_int(deposit["amount_cents"]), new_returned, new_forfeited, new_applied)
    conn.execute(
        "UPDATE deposits SET returned_cents = ?, forfeited_cents = ?, "
        "applied_cents = ?, status = ? WHERE id = ?",
        (new_returned, new_forfeited, new_applied, status, deposit_id),
    )
    audit(conn, actor, action, "deposit", deposit_id, detail)


def hold_deposit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    source: str,
    amount_cents: int,
    source_id: int = 0,
) -> dict[str, object]:
    """Hold a new deposit. ``source_id`` names the contract/reservation row."""
    clean_source = require_choice(source, "source", DEPOSIT_SOURCES)
    require_positive(amount_cents, "amount_cents")
    require_non_negative(source_id, "source_id")
    if clean_source != "other" and source_id == 0:
        raise ValidationError("source_id_required", f"a {clean_source} deposit needs its source_id")
    with write_transaction(conn):
        get_customer(conn, customer_id)
        cur = conn.execute(
            "INSERT INTO deposits (customer_id, source, source_id, amount_cents, "
            "status, created_at) VALUES (?, ?, ?, ?, 'held', ?)",
            (customer_id, clean_source, source_id, amount_cents, utc_now()),
        )
        deposit_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "hold",
            "deposit",
            deposit_id,
            f"{amount_cents} for {clean_source} {source_id}",
        )
    return get_deposit(conn, deposit_id)


def get_deposit(conn: sqlite3.Connection, deposit_id: int) -> dict[str, object]:
    require_positive(deposit_id, "deposit_id")
    found = fetch_one(
        conn,
        "SELECT d.*, cu.name AS customer_name FROM deposits d "
        "JOIN customers cu ON cu.id = d.customer_id WHERE d.id = ?",
        deposit_id,
        "deposit",
    )
    return _with_remaining(found)


def list_deposits(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", DEPOSIT_STATUSES)
    rows = conn.execute(
        "SELECT d.*, cu.name AS customer_name FROM deposits d "
        "JOIN customers cu ON cu.id = d.customer_id "
        "WHERE (? = 0 OR d.customer_id = ?) AND (? = '' OR d.status = ?) "
        "ORDER BY d.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    ).fetchall()
    return [_with_remaining(row) for row in rows_to_dicts(rows)]


def return_deposit(
    conn: sqlite3.Connection, actor: str, deposit_id: int, amount_cents: int
) -> dict[str, object]:
    """Return part or all of the remaining balance to the customer."""
    require_positive(amount_cents, "amount_cents")
    with write_transaction(conn):
        deposit = get_deposit(conn, deposit_id)
        _settle(
            conn,
            actor,
            deposit,
            returned=amount_cents,
            action="return",
            detail=f"returned {amount_cents}",
        )
    return get_deposit(conn, deposit_id)


def forfeit_deposit(
    conn: sqlite3.Connection,
    actor: str,
    deposit_id: int,
    amount_cents: int,
    reason: str,
) -> dict[str, object]:
    """Forfeit part or all of the remaining balance; a reason is required."""
    require_positive(amount_cents, "amount_cents")
    clean_reason = require_text(reason, "reason")
    with write_transaction(conn):
        deposit = get_deposit(conn, deposit_id)
        _settle(
            conn,
            actor,
            deposit,
            forfeited=amount_cents,
            action="forfeit",
            detail=f"forfeited {amount_cents}: {clean_reason}",
        )
    return get_deposit(conn, deposit_id)


def apply_deposit_to_invoice(
    conn: sqlite3.Connection,
    actor: str,
    *,
    deposit_id: int,
    invoice_id: int,
    amount_cents: int,
    received_date: str = "",
) -> dict[str, object]:
    """Settle part of a deposit against an invoice as a payment.

    The payment is recorded with method ``other`` and a ``deposit <id>``
    reference, so invoice status recomputes exactly as for cash. The
    amount counts as applied, not returned.
    """
    require_positive(amount_cents, "amount_cents")
    when = received_date or date.today().isoformat()
    parse_date(when, "received_date")
    with write_transaction(conn):
        deposit = get_deposit(conn, deposit_id)
        if amount_cents > _remaining(deposit):
            raise ConflictError(
                "deposit_insufficient",
                f"deposit {deposit_id} has {_remaining(deposit)} cents "
                f"remaining; cannot apply {amount_cents}",
            )
        invoice = get_invoice(conn, invoice_id)
        if as_int(invoice["customer_id"]) != as_int(deposit["customer_id"]):
            raise ValidationError(
                "invoice_customer_mismatch",
                f"invoice {invoice_id} belongs to customer "
                f"{invoice['customer_id']}, not {deposit['customer_id']}",
            )
        paid_invoice = record_payment(
            conn,
            actor,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            method="other",
            received_date=when,
            reference=f"deposit {deposit_id}",
        )
        _settle(
            conn,
            actor,
            deposit,
            applied=amount_cents,
            action="apply",
            detail=f"applied {amount_cents} to invoice {invoice_id}",
        )
    return {"deposit": get_deposit(conn, deposit_id), "invoice": paid_invoice}


def deposits_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Money still held per customer, largest first, plus settled totals."""
    rows = conn.execute(
        "SELECT d.customer_id, cu.name AS customer_name, COUNT(*) AS deposits, "
        "SUM(d.amount_cents - d.returned_cents - d.forfeited_cents "
        "- d.applied_cents) AS held_cents FROM deposits d "
        "JOIN customers cu ON cu.id = d.customer_id "
        "WHERE d.amount_cents > d.returned_cents + d.forfeited_cents + d.applied_cents "
        "GROUP BY d.customer_id ORDER BY held_cents DESC, d.customer_id"
    ).fetchall()
    customers = rows_to_dicts(rows)
    totals = conn.execute(
        "SELECT COALESCE(SUM(returned_cents), 0) AS returned_cents, "
        "COALESCE(SUM(forfeited_cents), 0) AS forfeited_cents, "
        "COALESCE(SUM(applied_cents), 0) AS applied_cents FROM deposits"
    ).fetchone()
    return {
        "customers": customers,
        "total_held_cents": sum(as_int(row["held_cents"]) for row in customers),
        "total_returned_cents": int(totals["returned_cents"]),
        "total_forfeited_cents": int(totals["forfeited_cents"]),
        "total_applied_cents": int(totals["applied_cents"]),
    }
