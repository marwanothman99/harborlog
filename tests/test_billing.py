import sqlite3
from datetime import date

import pytest

from harborlog.billing import (
    create_invoice,
    days_overdue,
    invoice_balance_sql,
    invoice_paid_sql,
    invoice_total_sql,
    issue_invoice,
    list_invoices,
    record_meter_reading,
    record_payment,
    utility_charge_cents,
    void_invoice,
)
from harborlog.errors import ConflictError, StateError
from tests.conftest import ACTOR


def _issued(conn: sqlite3.Connection) -> dict[str, object]:
    invoice = create_invoice(
        conn,
        ACTOR,
        customer_id=1,
        due_date="2027-02-01",
        lines=[("Berth A1, 7 nights", 1, 29925), ("Power", 40, 38)],
    )
    return issue_invoice(conn, ACTOR, int(str(invoice["id"])), "2027-01-17")


def test_invoice_total_derived_from_lines(seeded: sqlite3.Connection) -> None:
    invoice = _issued(seeded)
    assert invoice["total_cents"] == 29925 + 1520
    assert invoice["balance_cents"] == 31445
    assert invoice["status"] == "issued"


def test_payment_flow_partial_then_paid(seeded: sqlite3.Connection) -> None:
    _issued(seeded)
    partial = record_payment(
        seeded, ACTOR, invoice_id=1, amount_cents=1445, method="card", received_date="2027-01-20"
    )
    assert partial["status"] == "partial"
    assert partial["balance_cents"] == 30000
    paid = record_payment(
        seeded,
        ACTOR,
        invoice_id=1,
        amount_cents=30000,
        method="transfer",
        received_date="2027-01-25",
        reference="TXN-1",
    )
    assert paid["status"] == "paid"
    assert paid["balance_cents"] == 0
    with pytest.raises(StateError):
        record_payment(
            seeded, ACTOR, invoice_id=1, amount_cents=1, method="cash", received_date="2027-01-26"
        )


def test_overpayment_refused_not_clamped(seeded: sqlite3.Connection) -> None:
    _issued(seeded)
    with pytest.raises(ConflictError) as exc:
        record_payment(
            seeded,
            ACTOR,
            invoice_id=1,
            amount_cents=31446,
            method="card",
            received_date="2027-01-20",
        )
    assert exc.value.code == "overpayment"


def test_draft_cannot_be_paid_and_void_rules(seeded: sqlite3.Connection) -> None:
    draft = create_invoice(
        seeded, ACTOR, customer_id=1, due_date="2027-02-01", lines=[("Deposit", 1, 5000)]
    )
    with pytest.raises(StateError):
        record_payment(
            seeded,
            ACTOR,
            invoice_id=1,
            amount_cents=5000,
            method="card",
            received_date="2027-01-20",
        )
    voided = void_invoice(seeded, ACTOR, 1, "raised in error")
    assert voided["status"] == "void"
    assert voided["balance_cents"] == 0
    assert draft["status"] == "draft"


def test_invoice_with_payments_cannot_be_voided(seeded: sqlite3.Connection) -> None:
    _issued(seeded)
    record_payment(
        seeded, ACTOR, invoice_id=1, amount_cents=100, method="cash", received_date="2027-01-20"
    )
    with pytest.raises(StateError) as exc:
        void_invoice(seeded, ACTOR, 1, "mistake")
    assert exc.value.code == "invoice_has_payments"


def test_overdue_listing_and_days(seeded: sqlite3.Connection) -> None:
    invoice = _issued(seeded)
    assert days_overdue(invoice, date(2027, 2, 11)) == 10
    assert days_overdue(invoice, date(2027, 1, 20)) == 0
    overdue = list_invoices(seeded, overdue_as_of="2027-02-11")
    assert [i["id"] for i in overdue] == [1]
    assert list_invoices(seeded, overdue_as_of="2027-01-20") == []


def test_meter_readings_and_consumption(seeded: sqlite3.Connection) -> None:
    first = record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="electricity", reading=1000, reading_date="2027-01-01"
    )
    assert first["consumption"] is None
    second = record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="electricity", reading=1040, reading_date="2027-02-01"
    )
    assert second["consumption"] == 40
    assert utility_charge_cents("electricity", 40) == 1520
    assert utility_charge_cents("water", 3) == 630


def test_meter_backwards_and_duplicate_refused(seeded: sqlite3.Connection) -> None:
    record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="water", reading=500, reading_date="2027-01-01"
    )
    with pytest.raises(ConflictError) as exc:
        record_meter_reading(
            seeded, ACTOR, berth_id=1, utility="water", reading=499, reading_date="2027-02-01"
        )
    assert exc.value.code == "meter_went_backwards"
    with pytest.raises(ConflictError) as exc:
        record_meter_reading(
            seeded, ACTOR, berth_id=1, utility="water", reading=500, reading_date="2027-01-01"
        )
    assert exc.value.code == "duplicate_meter_reading"


def test_invoice_totals_sql_allowlist() -> None:
    assert "invoice_lines" in invoice_total_sql()
    assert "payments" in invoice_paid_sql("invoices.id")
    assert invoice_balance_sql().count("COALESCE") == 2
    for builder in (invoice_total_sql, invoice_paid_sql, invoice_balance_sql):
        with pytest.raises(StateError) as exc:
            builder("i.id; DROP TABLE invoices")
        assert exc.value.code == "unknown_invoice_ref"
