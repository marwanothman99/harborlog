import sqlite3
from datetime import date

import pytest

from harborlog.billing import create_invoice, issue_invoice, record_meter_reading
from harborlog.bookings import berth_availability, book_reservation
from harborlog.contract_billing import (
    invoice_from_contract,
    invoice_late_fee,
    split_draft_invoice,
)
from harborlog.contracts import create_contract
from harborlog.errors import StateError
from harborlog.operations import customers_report, recurring_report, sla_report
from harborlog.registry import create_customer
from tests.conftest import ACTOR


def test_reservation_deposit_is_twenty_percent_ceiled(
    seeded: sqlite3.Connection,
) -> None:
    booked = book_reservation(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-10",
        end="2027-01-17",
    )
    assert booked["quoted_cents"] == 29925
    assert booked["deposit_cents"] == 5985


def test_berth_availability_skips_booked_window(seeded: sqlite3.Connection) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17")
    result = berth_availability(seeded, 1, "2027-01-08", 5)
    assert result["first_available"] == "2027-01-17"
    assert berth_availability(seeded, 1, "2027-01-01", 3)["first_available"] == "2027-01-01"


def test_contract_invoice_prorates_partial_month(seeded: sqlite3.Connection) -> None:
    create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-01",
        end="2027-12-31",
        monthly_cents=31000,
        deposit_cents=31000,
        activate=True,
    )
    invoice = invoice_from_contract(
        seeded,
        ACTOR,
        contract_id=1,
        period_start="2027-01-16",
        period_end="2027-02-01",
        due_date="2027-02-10",
        include_deposit=True,
    )
    # 16 of 31 January days at 31000/month = 16000 exactly, plus deposit.
    assert invoice["total_cents"] == 16000 + 31000
    with pytest.raises(StateError) as exc:
        invoice_from_contract(
            seeded,
            ACTOR,
            contract_id=1,
            period_start="2027-12-01",
            period_end="2028-01-15",
            due_date="2028-01-20",
        )
    assert exc.value.code == "period_outside_contract"


def test_late_fee_invoice_after_grace(seeded: sqlite3.Connection) -> None:
    invoice = create_invoice(
        seeded, ACTOR, customer_id=1, due_date="2027-01-01", lines=[("Berthing", 1, 100000)]
    )
    issue_invoice(seeded, ACTOR, int(str(invoice["id"])), "2026-12-15")
    with pytest.raises(StateError) as exc:
        invoice_late_fee(seeded, ACTOR, invoice_id=1, today=date(2027, 1, 5))
    assert exc.value.code == "no_late_fee_due"
    fee_invoice = invoice_late_fee(
        seeded,
        ACTOR,
        invoice_id=1,
        today=date(2027, 2, 5),
        monthly_basis_points=150,
        grace_days=5,
    )
    # 35 days overdue, 5 forgiven: 100000 * 1.5% * 30/30 = 1500.
    assert fee_invoice["total_cents"] == 1500


def test_split_draft_invoice_by_weight(seeded: sqlite3.Connection) -> None:
    create_customer(seeded, ACTOR, name="Grace", email="grace@example.com")
    invoice = create_invoice(
        seeded,
        ACTOR,
        customer_id=1,
        due_date="2027-02-01",
        lines=[("Shared pontoon repair", 1, 10001)],
    )
    parts = split_draft_invoice(
        seeded,
        ACTOR,
        invoice_id=int(str(invoice["id"])),
        customer_ids=[1, 2],
        weights=[1, 2],
        due_date="2027-02-15",
    )
    assert [p["total_cents"] for p in parts] == [3334, 6667]
    assert sum(int(str(p["total_cents"])) for p in parts) == 10001


def test_invoice_tax_line(seeded: sqlite3.Connection) -> None:
    invoice = create_invoice(
        seeded,
        ACTOR,
        customer_id=1,
        due_date="2027-02-01",
        lines=[("Berthing", 1, 10000)],
        tax_basis_points=2000,
    )
    assert invoice["total_cents"] == 12000


def test_meter_reading_reports_charge(seeded: sqlite3.Connection) -> None:
    record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="electricity", reading=1000, reading_date="2027-01-01"
    )
    second = record_meter_reading(
        seeded, ACTOR, berth_id=1, utility="electricity", reading=1040, reading_date="2027-02-01"
    )
    assert second["charge_cents"] == 1520


def test_customers_and_sla_reports(seeded: sqlite3.Connection) -> None:
    report = customers_report(seeded)
    assert report["collection_rate_basis_points"] == 0
    sla = sla_report(seeded, date.today())
    assert sla["breaches"] == []
    recurring = recurring_report(seeded, date.today())
    assert recurring["due"] == []


def test_contract_period_cannot_bill_twice(seeded: sqlite3.Connection) -> None:
    create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-01",
        end="2027-12-31",
        monthly_cents=31000,
        activate=True,
    )
    invoice_from_contract(
        seeded,
        ACTOR,
        contract_id=1,
        period_start="2027-01-01",
        period_end="2027-02-01",
        due_date="2027-02-10",
    )
    with pytest.raises(StateError) as exc:
        invoice_from_contract(
            seeded,
            ACTOR,
            contract_id=1,
            period_start="2027-01-15",
            period_end="2027-02-15",
            due_date="2027-02-20",
        )
    assert exc.value.code == "contract_period_already_billed"
    # The adjacent period still bills.
    following = invoice_from_contract(
        seeded,
        ACTOR,
        contract_id=1,
        period_start="2027-02-01",
        period_end="2027-03-01",
        due_date="2027-03-10",
    )
    assert following["total_cents"] == 31000
