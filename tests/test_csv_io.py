import sqlite3
from datetime import date

import pytest

from harborlog.billing import create_invoice, issue_invoice, record_payment
from harborlog.csv_io import (
    export_berths_csv,
    export_customers_csv,
    import_berths_csv,
    import_customers_csv,
)
from harborlog.errors import ValidationError
from harborlog.statements import customer_statement, insurance_alerts
from tests.conftest import ACTOR


def test_customer_csv_round_trip_and_partial_import(seeded: sqlite3.Connection) -> None:
    text = export_customers_csv(seeded)
    assert "ada@example.com" in text
    result = import_customers_csv(
        seeded,
        ACTOR,
        "name,email,kind\nGrace,grace@example.com,individual\n"
        "Bad,not-an-email,individual\nAda Again,ada@example.com,company\n",
    )
    assert result["imported"] == 1
    errors = result["errors"]
    assert isinstance(errors, list)
    assert [e["row"] for e in errors] == [3, 4]
    assert errors[0]["error"] == "invalid_email"


def test_berth_csv_import_reports_bad_numbers(seeded: sqlite3.Connection) -> None:
    result = import_berths_csv(
        seeded,
        ACTOR,
        "code,pontoon,length_cm,beam_cm,draft_cm,nightly_cents,has_power,has_water\n"
        "B1,B,1000,400,200,3000,true,false\n"
        "B2,B,wide,400,200,3000,true,false\n",
    )
    assert result["imported"] == 1
    errors = result["errors"]
    assert isinstance(errors, list) and errors[0]["error"] == "invalid_csv_number"
    assert "B1" in export_berths_csv(seeded)


def test_csv_missing_header_column_refused(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        import_customers_csv(seeded, ACTOR, "name,email\nGrace,g@example.com\n")
    assert exc.value.code == "invalid_csv"


def test_customer_statement_balances(seeded: sqlite3.Connection) -> None:
    invoice = create_invoice(
        seeded,
        ACTOR,
        customer_id=1,
        due_date="2027-01-01",
        lines=[("Berthing", 1, 10000)],
    )
    issue_invoice(seeded, ACTOR, int(str(invoice["id"])), "2026-12-15")
    record_payment(
        seeded,
        ACTOR,
        invoice_id=1,
        amount_cents=4000,
        method="card",
        received_date="2026-12-20",
    )
    statement = customer_statement(seeded, 1, date(2027, 1, 10))
    assert statement["open_balance_cents"] == 6000
    assert statement["overdue_cents"] == 6000
    payments = statement["payments"]
    assert isinstance(payments, list) and len(payments) == 1


def test_insurance_alerts(seeded: sqlite3.Connection) -> None:
    seeded.execute("UPDATE vessels SET insurance_expiry = '2027-01-20' WHERE id = 1")
    result = insurance_alerts(seeded, date(2027, 1, 1), within_days=30)
    alerts = result["alerts"]
    assert isinstance(alerts, list) and len(alerts) == 1
    assert alerts[0]["days_until_expiry"] == 19
    assert alerts[0]["expired"] is False
