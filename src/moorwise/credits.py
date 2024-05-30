"""Credit notes and payment allocation across a customer's invoices.

A credit note is applied whole or not at all: if it exceeds the target
invoice balance it is refused, never partially applied or clamped.
Applying a credit records a payment row (method ``other`` with a credit
note reference, because the payments table CHECK does not allow a
``credit`` method), so invoice status recomputes exactly as for cash.

Payment allocation pays the oldest due invoices first and reports any
unallocated remainder explicitly; the remainder is not recorded anywhere.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.billing import PAYMENT_METHODS, get_invoice, record_payment
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import get_customer

CREDIT_STATUSES = ("open", "applied", "void")


def issue_credit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    amount_cents: int,
    reason: str,
    invoice_id: int = 0,
) -> dict[str, object]:
    validate.require_positive(amount_cents, "amount_cents")
    clean_reason = validate.require_text(reason, "reason")
    with store.write_transaction(conn):
        get_customer(conn, customer_id)
        if invoice_id:
            invoice = get_invoice(conn, invoice_id)
            if store.as_int(invoice["customer_id"]) != customer_id:
                raise ValidationError(
                    "invoice_customer_mismatch",
                    f"invoice {invoice_id} belongs to customer "
                    f"{invoice['customer_id']}, not {customer_id}",
                )
        credit_id = store.insert_row(
            conn,
            "INSERT INTO credit_notes (customer_id, invoice_id, amount_cents, "
            "reason, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
            (customer_id, invoice_id or None, amount_cents, clean_reason, store.utc_now()),
        )
        store.audit(conn, actor, "issue", "credit_note", credit_id, clean_reason)
    return get_credit(conn, credit_id)


def get_credit(conn: sqlite3.Connection, credit_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT c.*, cu.name AS customer_name FROM credit_notes c "
        "JOIN customers cu ON cu.id = c.customer_id WHERE c.id = ?",
        credit_id,
        "credit_id",
        "credit_note",
    )


def list_credits(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CREDIT_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT c.*, cu.name AS customer_name FROM credit_notes c "
        "JOIN customers cu ON cu.id = c.customer_id "
        "WHERE (? = 0 OR c.customer_id = ?) AND (? = '' OR c.status = ?) "
        "ORDER BY c.id LIMIT ?",
        (customer_id, customer_id, status, status, limit),
    )


def void_credit(conn: sqlite3.Connection, actor: str, credit_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        credit = get_credit(conn, credit_id)
        store.require_state(credit, "open", "credit_not_open", "credit note", credit_id, "void")
        store.set_status(conn, actor, "credit_notes", credit_id, "void", action="void", detail="")
    return get_credit(conn, credit_id)


def apply_credit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    credit_id: int,
    invoice_id: int,
    received_date: str = "",
) -> dict[str, object]:
    """Apply an open credit whole to one issued/partial invoice."""
    when = received_date or date.today().isoformat()
    validate.parse_date(when, "received_date")
    with store.write_transaction(conn):
        credit = get_credit(conn, credit_id)
        store.require_state(credit, "open", "credit_not_open", "credit note", credit_id, "applied")
        invoice = get_invoice(conn, invoice_id)
        if store.as_int(invoice["customer_id"]) != store.as_int(credit["customer_id"]):
            raise ValidationError(
                "invoice_customer_mismatch",
                f"invoice {invoice_id} belongs to customer "
                f"{invoice['customer_id']}, not {credit['customer_id']}",
            )
        store.require_state(
            invoice, ("issued", "partial"), "invoice_not_payable", "invoice", invoice_id
        )
        amount = store.as_int(credit["amount_cents"])
        balance = store.as_int(invoice["balance_cents"])
        if amount > balance:
            raise ConflictError(
                "credit_exceeds_balance",
                f"credit {amount} exceeds balance {balance} on invoice "
                f"{invoice_id}; credits apply whole or not at all",
            )
        paid_invoice = record_payment(
            conn,
            actor,
            invoice_id=invoice_id,
            amount_cents=amount,
            method="other",
            received_date=when,
            reference=f"credit note {credit_id}",
        )
        conn.execute(
            "UPDATE credit_notes SET status = 'applied', applied_invoice_id = ? " "WHERE id = ?",
            (invoice_id, credit_id),
        )
        store.audit(conn, actor, "apply", "credit_note", credit_id, f"invoice {invoice_id}")
    return {"credit": get_credit(conn, credit_id), "invoice": paid_invoice}


def allocate_payment(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    amount_cents: int,
    method: str,
    received_date: str,
) -> dict[str, object]:
    """Pay oldest-due issued/partial invoices first; report the remainder."""
    validate.require_positive(amount_cents, "amount_cents")
    validate.require_choice(method, "method", PAYMENT_METHODS)
    validate.parse_date(received_date, "received_date")
    allocations: list[dict[str, object]] = []
    remaining = amount_cents
    with store.write_transaction(conn):
        get_customer(conn, customer_id)
        rows = store.fetch_all(
            conn,
            "SELECT i.id, "
            "COALESCE((SELECT SUM(quantity * unit_cents) FROM invoice_lines "
            "WHERE invoice_id = i.id), 0) - "
            "COALESCE((SELECT SUM(amount_cents) FROM payments "
            "WHERE invoice_id = i.id), 0) AS balance_cents "
            "FROM invoices i WHERE i.customer_id = ? "
            "AND i.status IN ('issued', 'partial') "
            "ORDER BY i.due_date, i.id",
            (customer_id,),
        )
        for row in rows:
            if remaining <= 0:
                break
            balance = store.as_int(row["balance_cents"])
            if balance <= 0:
                continue
            applied = min(balance, remaining)
            invoice = record_payment(
                conn,
                actor,
                invoice_id=store.as_int(row["id"]),
                amount_cents=applied,
                method=method,
                received_date=received_date,
            )
            allocations.append(
                {
                    "invoice_id": store.as_int(row["id"]),
                    "applied_cents": applied,
                    "invoice_status": invoice["status"],
                    "balance_cents": invoice["balance_cents"],
                }
            )
            remaining -= applied
        store.audit(
            conn,
            actor,
            "allocate_payment",
            "customer",
            customer_id,
            f"{amount_cents} via {method}, unallocated {remaining}",
        )
    return {
        "customer_id": customer_id,
        "amount_cents": amount_cents,
        "allocations": allocations,
        "unallocated_cents": remaining,
    }


def credits_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Open credit totals per customer, largest first."""
    customers = store.fetch_all(
        conn,
        "SELECT c.customer_id, cu.name AS customer_name, COUNT(*) AS open_notes, "
        "SUM(c.amount_cents) AS open_cents FROM credit_notes c "
        "JOIN customers cu ON cu.id = c.customer_id WHERE c.status = 'open' "
        "GROUP BY c.customer_id ORDER BY open_cents DESC, c.customer_id",
    )
    return {
        "customers": customers,
        "total_open_cents": sum(store.as_int(row["open_cents"]) for row in customers),
    }
