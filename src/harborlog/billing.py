"""Invoices, payments, and utility meter billing.

An invoice total is always derived from its lines, never stored, so the
total and the lines cannot disagree. Status follows payments: issued ->
partial -> paid, recomputed inside the payment transaction.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from harborlog.errors import ConflictError, StateError
from harborlog.pricing import apply_tax
from harborlog.registry import get_berth, get_customer
from harborlog.store import as_int, audit, fetch_one, utc_now, write_transaction
from harborlog.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

INVOICE_STATUSES = ("draft", "issued", "partial", "paid", "void")
PAYMENT_METHODS = ("card", "transfer", "cash", "other")
UTILITIES = ("electricity", "water")
# Cents per meter unit (kWh / cubic metre), set by marina policy.
UTILITY_RATE_CENTS = {"electricity": 38, "water": 210}

# The one home for the derived-total derivation. ``invoice_ref`` is a
# column reference naming the invoice row in the outer query; it is
# interpolated, so only the closed set below is accepted.
_INVOICE_REFS = frozenset({"i.id", "invoices.id"})


def _require_invoice_ref(invoice_ref: str) -> str:
    if invoice_ref not in _INVOICE_REFS:
        raise StateError("unknown_invoice_ref", f"no invoice totals for {invoice_ref!r}")
    return invoice_ref


def invoice_total_sql(invoice_ref: str = "i.id") -> str:
    """Correlated subquery: line total in cents for one invoice row."""
    ref = _require_invoice_ref(invoice_ref)
    return (
        "COALESCE((SELECT SUM(quantity * unit_cents) FROM invoice_lines "  # noqa: S608
        f"WHERE invoice_id = {ref}), 0)"
    )


def invoice_paid_sql(invoice_ref: str = "i.id") -> str:
    """Correlated subquery: payments received for one invoice row."""
    ref = _require_invoice_ref(invoice_ref)
    return f"COALESCE((SELECT SUM(amount_cents) FROM payments WHERE invoice_id = {ref}), 0)"  # noqa: S608


def invoice_balance_sql(invoice_ref: str = "i.id") -> str:
    """Correlated subquery: line total minus payments for one invoice."""
    return f"{invoice_total_sql(invoice_ref)} - {invoice_paid_sql(invoice_ref)}"


def _invoice_totals(conn: sqlite3.Connection, invoice_id: int) -> tuple[int, int]:
    total = conn.execute(
        "SELECT COALESCE(SUM(quantity * unit_cents), 0) FROM invoice_lines " "WHERE invoice_id = ?",
        (invoice_id,),
    ).fetchone()[0]
    paid = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM payments WHERE invoice_id = ?",
        (invoice_id,),
    ).fetchone()[0]
    return int(total), int(paid)


def get_invoice(conn: sqlite3.Connection, invoice_id: int) -> dict[str, object]:
    require_positive(invoice_id, "invoice_id")
    found = fetch_one(
        conn,
        "SELECT i.*, c.name AS customer_name FROM invoices i "
        "JOIN customers c ON c.id = i.customer_id WHERE i.id = ?",
        invoice_id,
        "invoice",
    )
    total, paid = _invoice_totals(conn, invoice_id)
    found["total_cents"] = total
    found["paid_cents"] = paid
    found["balance_cents"] = 0 if found["status"] == "void" else total - paid
    found["lines"] = [
        dict(line)
        for line in conn.execute(
            "SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY id",
            (invoice_id,),
        ).fetchall()
    ]
    return found


def create_invoice(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    due_date: str,
    lines: list[tuple[str, int, int]],
    tax_basis_points: int = 0,
) -> dict[str, object]:
    """Create a draft invoice. ``lines`` are (description, quantity, unit_cents)."""
    parse_date(due_date, "due_date")
    if not lines:
        raise StateError("invoice_has_no_lines", "an invoice needs at least one line")
    clean_lines = []
    for description, quantity, unit_cents in lines:
        clean_lines.append(
            (
                require_text(description, "line description"),
                require_positive(quantity, "quantity"),
                require_non_negative(unit_cents, "unit_cents"),
            )
        )
    if tax_basis_points:
        subtotal = sum(quantity * unit for _, quantity, unit in clean_lines)
        tax = apply_tax(subtotal, tax_basis_points)
        if tax.tax_cents:
            clean_lines.append(("Tax", 1, tax.tax_cents))
    with write_transaction(conn):
        get_customer(conn, customer_id)
        cur = conn.execute(
            "INSERT INTO invoices (customer_id, issued_date, due_date, status, created_at) "
            "VALUES (?, NULL, ?, 'draft', ?)",
            (customer_id, due_date, utc_now()),
        )
        invoice_id = int(cur.lastrowid or 0)
        conn.executemany(
            "INSERT INTO invoice_lines (invoice_id, description, quantity, unit_cents) "
            "VALUES (?, ?, ?, ?)",
            [(invoice_id, d, q, u) for d, q, u in clean_lines],
        )
        audit(conn, actor, "create", "invoice", invoice_id)
    return get_invoice(conn, invoice_id)


def issue_invoice(
    conn: sqlite3.Connection, actor: str, invoice_id: int, issued_date: str
) -> dict[str, object]:
    parse_date(issued_date, "issued_date")
    with write_transaction(conn):
        invoice = get_invoice(conn, invoice_id)
        if invoice["status"] != "draft":
            raise StateError(
                "invoice_not_draft",
                f"invoice {invoice_id} is {invoice['status']}; only drafts can be issued",
            )
        if as_int(invoice["total_cents"]) <= 0:
            raise StateError("invoice_total_not_positive", "cannot issue a zero invoice")
        if issued_date > str(invoice["due_date"]):
            raise StateError("due_before_issue", "due date must not be before the issued date")
        conn.execute(
            "UPDATE invoices SET status = 'issued', issued_date = ? WHERE id = ?",
            (issued_date, invoice_id),
        )
        audit(conn, actor, "issue", "invoice", invoice_id, issued_date)
    return get_invoice(conn, invoice_id)


def void_invoice(
    conn: sqlite3.Connection, actor: str, invoice_id: int, reason: str
) -> dict[str, object]:
    clean_reason = require_text(reason, "reason")
    with write_transaction(conn):
        invoice = get_invoice(conn, invoice_id)
        if invoice["status"] in ("paid", "void"):
            raise StateError(
                "invoice_cannot_be_voided",
                f"invoice {invoice_id} is {invoice['status']}",
            )
        if as_int(invoice["paid_cents"]) > 0:
            raise StateError(
                "invoice_has_payments",
                "an invoice with payments cannot be voided; refund first",
            )
        conn.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (invoice_id,))
        audit(conn, actor, "void", "invoice", invoice_id, clean_reason)
    return get_invoice(conn, invoice_id)


def record_payment(
    conn: sqlite3.Connection,
    actor: str,
    *,
    invoice_id: int,
    amount_cents: int,
    method: str,
    received_date: str,
    reference: str = "",
) -> dict[str, object]:
    require_positive(amount_cents, "amount_cents")
    require_choice(method, "method", PAYMENT_METHODS)
    parse_date(received_date, "received_date")
    with write_transaction(conn):
        invoice = get_invoice(conn, invoice_id)
        if invoice["status"] not in ("issued", "partial"):
            raise StateError(
                "invoice_not_payable",
                f"invoice {invoice_id} is {invoice['status']}; payments need issued/partial",
            )
        balance = as_int(invoice["balance_cents"])
        if amount_cents > balance:
            raise ConflictError(
                "overpayment",
                f"payment {amount_cents} exceeds balance {balance} on invoice {invoice_id}",
            )
        cur = conn.execute(
            "INSERT INTO payments (invoice_id, amount_cents, method, received_date, "
            "reference, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (invoice_id, amount_cents, method, received_date, reference.strip(), utc_now()),
        )
        payment_id = int(cur.lastrowid or 0)
        total, paid = _invoice_totals(conn, invoice_id)
        new_status = "paid" if paid >= total else "partial"
        conn.execute("UPDATE invoices SET status = ? WHERE id = ?", (new_status, invoice_id))
        audit(conn, actor, "payment", "invoice", invoice_id, f"{amount_cents} via {method}")
    result = get_invoice(conn, invoice_id)
    result["payment_id"] = payment_id
    return result


def list_invoices(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    overdue_as_of: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Invoices with totals and lines, in two queries regardless of count."""
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", INVOICE_STATUSES)
    if overdue_as_of:
        parse_date(overdue_as_of, "overdue_as_of")
    rows = conn.execute(
        "SELECT i.*, c.name AS customer_name, "
        + invoice_total_sql()
        + " AS total_cents, "
        + invoice_paid_sql()
        + " AS paid_cents "
        "FROM invoices i JOIN customers c ON c.id = i.customer_id "
        "WHERE (? = 0 OR i.customer_id = ?) "
        "AND (? = '' OR i.status = ?) "
        "AND (? = '' OR (i.status IN ('issued', 'partial') AND i.due_date < ?)) "
        "ORDER BY i.due_date, i.id LIMIT ?",
        (customer_id, customer_id, status, status, overdue_as_of, overdue_as_of, limit),
    ).fetchall()
    invoices: list[dict[str, object]] = []
    for row in rows:
        invoice = dict(row)
        total = as_int(invoice["total_cents"])
        paid = as_int(invoice["paid_cents"])
        invoice["balance_cents"] = 0 if invoice["status"] == "void" else total - paid
        invoice["lines"] = []
        invoices.append(invoice)
    if invoices:
        ids = [as_int(invoice["id"]) for invoice in invoices]
        lines_by_invoice: dict[int, list[dict[str, object]]] = {i: [] for i in ids}
        for line in conn.execute(
            "SELECT * FROM invoice_lines WHERE invoice_id IN "
            "(SELECT value FROM json_each(?)) ORDER BY id",
            (json.dumps(ids),),
        ).fetchall():
            line_dict = dict(line)
            lines_by_invoice[as_int(line_dict["invoice_id"])].append(line_dict)
        for invoice in invoices:
            invoice["lines"] = lines_by_invoice[as_int(invoice["id"])]
    return invoices


def record_meter_reading(
    conn: sqlite3.Connection,
    actor: str,
    *,
    berth_id: int,
    utility: str,
    reading: int,
    reading_date: str,
) -> dict[str, object]:
    require_choice(utility, "utility", UTILITIES)
    require_non_negative(reading, "reading")
    parse_date(reading_date, "reading_date")
    with write_transaction(conn):
        get_berth(conn, berth_id)
        previous = conn.execute(
            "SELECT reading, reading_date FROM meter_readings WHERE berth_id = ? "
            "AND utility = ? AND reading_date < ? ORDER BY reading_date DESC LIMIT 1",
            (berth_id, utility, reading_date),
        ).fetchone()
        if previous and reading < int(previous[0]):
            raise ConflictError(
                "meter_went_backwards",
                f"{utility} reading {reading} is below previous {previous[0]} "
                f"on {previous[1]}; a replaced meter needs a manual correction",
            )
        clash = conn.execute(
            "SELECT id FROM meter_readings WHERE berth_id = ? AND utility = ? "
            "AND reading_date = ?",
            (berth_id, utility, reading_date),
        ).fetchone()
        if clash:
            raise ConflictError(
                "duplicate_meter_reading",
                f"{utility} already read for berth {berth_id} on {reading_date}",
            )
        cur = conn.execute(
            "INSERT INTO meter_readings (berth_id, utility, reading, reading_date, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (berth_id, utility, reading, reading_date, utc_now()),
        )
        reading_id = int(cur.lastrowid or 0)
        audit(conn, actor, "meter", "berth", berth_id, f"{utility}={reading}")
    consumption = reading - int(previous[0]) if previous else None
    return {
        "id": reading_id,
        "berth_id": berth_id,
        "utility": utility,
        "reading": reading,
        "reading_date": reading_date,
        "consumption": consumption,
        "charge_cents": (
            utility_charge_cents(utility, consumption) if consumption is not None else None
        ),
    }


def utility_charge_cents(utility: str, consumption: int) -> int:
    require_choice(utility, "utility", UTILITIES)
    require_non_negative(consumption, "consumption")
    return consumption * UTILITY_RATE_CENTS[utility]


def days_overdue(invoice: dict[str, object], today: date) -> int:
    if invoice["status"] not in ("issued", "partial"):
        return 0
    due = parse_date(str(invoice["due_date"]), "due_date")
    return max(0, (today - due).days)
