"""Contract billing, late fees, and invoice splitting.

Kept apart from billing.py because these compose invoices from other
aggregates (contracts, overdue balances, shared costs) rather than
managing the invoice lifecycle itself.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from harborlog.billing import create_invoice, days_overdue, get_invoice, void_invoice
from harborlog.contracts import get_contract
from harborlog.errors import StateError
from harborlog.pricing import late_fee, prorate_monthly, split_cents
from harborlog.registry import get_customer
from harborlog.store import as_int, utc_now, write_transaction
from harborlog.validate import parse_date


def invoice_from_contract(
    conn: sqlite3.Connection,
    actor: str,
    *,
    contract_id: int,
    period_start: str,
    period_end: str,
    due_date: str,
    include_deposit: bool = False,
) -> dict[str, object]:
    """Draft invoice for one contract period, prorated by calendar month."""
    start = parse_date(period_start, "period_start")
    end = parse_date(period_end, "period_end")
    if end <= start:
        raise StateError("invalid_period", "period_end must be after period_start")
    contract = get_contract(conn, contract_id)
    if contract["status"] != "active":
        raise StateError(
            "contract_not_active",
            f"contract {contract_id} is {contract['status']}; only active contracts bill",
        )
    if period_start < str(contract["start_date"]) or period_end > str(contract["end_date"]):
        raise StateError(
            "period_outside_contract",
            f"period {period_start}..{period_end} is outside contract "
            f"{contract['start_date']}..{contract['end_date']}",
        )
    with write_transaction(conn):
        already = conn.execute(
            "SELECT id, period_start, period_end FROM contract_billing_periods "
            "WHERE contract_id = ? AND period_start < ? AND ? < period_end",
            (contract_id, period_end, period_start),
        ).fetchone()
        if already:
            raise StateError(
                "contract_period_already_billed",
                f"contract {contract_id} period {already[1]}..{already[2]} "
                "was already invoiced; overlapping periods cannot bill twice",
            )
        return _create_contract_invoice(
            conn,
            actor,
            contract,
            contract_id,
            start,
            end,
            period_start,
            period_end,
            due_date,
            include_deposit,
        )


def _create_contract_invoice(
    conn: sqlite3.Connection,
    actor: str,
    contract: dict[str, object],
    contract_id: int,
    start: date,
    end: date,
    period_start: str,
    period_end: str,
    due_date: str,
    include_deposit: bool,
) -> dict[str, object]:
    amount = prorate_monthly(as_int(contract["monthly_cents"]), start, end)
    lines = [
        (
            f"Berth {contract['berth_code']} contract {contract_id} "
            f"{period_start}..{period_end}",
            1,
            amount,
        )
    ]
    if include_deposit and as_int(contract["deposit_cents"]):
        lines.append(("Contract deposit", 1, as_int(contract["deposit_cents"])))
    invoice = create_invoice(
        conn,
        actor,
        customer_id=as_int(contract["customer_id"]),
        due_date=due_date,
        lines=lines,
    )
    conn.execute(
        "INSERT INTO contract_billing_periods "
        "(contract_id, period_start, period_end, invoice_id, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (contract_id, period_start, period_end, as_int(invoice["id"]), utc_now()),
    )
    return invoice


def invoice_late_fee(
    conn: sqlite3.Connection,
    actor: str,
    *,
    invoice_id: int,
    today: date,
    monthly_basis_points: int = 150,
    grace_days: int = 5,
) -> dict[str, object]:
    """Draft invoice for the late fee accrued on an overdue invoice."""
    invoice = get_invoice(conn, invoice_id)
    overdue = days_overdue(invoice, today)
    fee = late_fee(as_int(invoice["balance_cents"]), overdue, monthly_basis_points, grace_days)
    if fee <= 0:
        raise StateError(
            "no_late_fee_due",
            f"invoice {invoice_id} has no late fee due ({overdue} days overdue, "
            f"{grace_days} grace days)",
        )
    return create_invoice(
        conn,
        actor,
        customer_id=as_int(invoice["customer_id"]),
        due_date=today.isoformat(),
        lines=[(f"Late fee on invoice {invoice_id} ({overdue} days overdue)", 1, fee)],
    )


def split_draft_invoice(
    conn: sqlite3.Connection,
    actor: str,
    *,
    invoice_id: int,
    customer_ids: list[int],
    weights: list[int],
    due_date: str,
) -> list[dict[str, object]]:
    """Split a draft invoice across customers by weight; the original is voided."""
    if len(customer_ids) != len(weights) or not customer_ids:
        raise StateError("invalid_split", "customer_ids and weights must be non-empty and aligned")
    with write_transaction(conn):
        invoice = get_invoice(conn, invoice_id)
        if invoice["status"] != "draft":
            raise StateError(
                "invoice_not_draft",
                f"invoice {invoice_id} is {invoice['status']}; only drafts can split",
            )
        shares = split_cents(as_int(invoice["total_cents"]), weights)
        for customer_id in customer_ids:
            get_customer(conn, customer_id)
        void_invoice(conn, actor, invoice_id, f"split across {len(customer_ids)} customers")
        created = [
            create_invoice(
                conn,
                actor,
                customer_id=customer_id,
                due_date=due_date,
                lines=[(f"Share of invoice {invoice_id}", 1, share)],
            )
            for customer_id, share in zip(customer_ids, shares, strict=True)
        ]
    return created
