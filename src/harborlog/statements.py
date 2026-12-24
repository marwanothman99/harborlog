"""Customer statements and insurance expiry alerts."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from harborlog.billing import days_overdue, list_invoices
from harborlog.registry import get_customer
from harborlog.store import as_int, rows_to_dicts
from harborlog.validate import require_positive


def customer_statement(
    conn: sqlite3.Connection, customer_id: int, today: date
) -> dict[str, object]:
    """Every invoice and payment for one customer, with the open balance."""
    customer = get_customer(conn, customer_id)
    invoices = list_invoices(conn, customer_id=customer_id, limit=100_000)
    payments = rows_to_dicts(
        conn.execute(
            "SELECT p.* FROM payments p JOIN invoices i ON i.id = p.invoice_id "
            "WHERE i.customer_id = ? ORDER BY p.received_date, p.id",
            (customer_id,),
        ).fetchall()
    )
    open_balance = sum(
        as_int(invoice["balance_cents"])
        for invoice in invoices
        if invoice["status"] in ("issued", "partial")
    )
    overdue = sum(
        as_int(invoice["balance_cents"]) for invoice in invoices if days_overdue(invoice, today) > 0
    )
    return {
        "customer_id": customer_id,
        "customer_name": customer["name"],
        "as_of": today.isoformat(),
        "invoices": invoices,
        "payments": payments,
        "open_balance_cents": open_balance,
        "overdue_cents": overdue,
    }


def insurance_alerts(
    conn: sqlite3.Connection, today: date, within_days: int = 30
) -> dict[str, object]:
    """Vessels whose insurance expires soon or already has, worst first."""
    require_positive(within_days, "within_days")
    horizon = (today + timedelta(days=within_days)).isoformat()
    rows = conn.execute(
        "SELECT v.id, v.name, v.registration, v.insurance_expiry, "
        "c.name AS customer_name, "
        "(SELECT COUNT(*) FROM reservations r WHERE r.vessel_id = v.id "
        "AND r.status IN ('booked', 'checked_in') AND r.end_date > ?) "
        "AS upcoming_reservations "
        "FROM vessels v JOIN customers c ON c.id = v.customer_id "
        "WHERE v.status = 'active' AND v.insurance_expiry IS NOT NULL "
        "AND v.insurance_expiry <= ? ORDER BY v.insurance_expiry, v.id",
        (today.isoformat(), horizon),
    ).fetchall()
    alerts: list[dict[str, object]] = []
    for row in rows:
        expiry = date.fromisoformat(str(row["insurance_expiry"]))
        alerts.append(
            {
                "vessel_id": int(row["id"]),
                "vessel_name": row["name"],
                "registration": row["registration"],
                "customer_name": row["customer_name"],
                "insurance_expiry": expiry.isoformat(),
                "days_until_expiry": (expiry - today).days,
                "expired": expiry < today,
                "upcoming_reservations": int(row["upcoming_reservations"]),
            }
        )
    return {"as_of": today.isoformat(), "within_days": within_days, "alerts": alerts}
