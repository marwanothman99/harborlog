import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.billing import create_invoice, get_invoice, issue_invoice, record_payment
from moorwise.credits import (
    SCHEMA_SQL,
    allocate_payment,
    apply_credit,
    credits_report,
    issue_credit,
    list_credits,
    void_credit,
)
from moorwise.errors import ConflictError, StateError
from moorwise.registry import create_customer
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    yield connection
    connection.close()


def issued_invoice(conn: sqlite3.Connection, total: int, due: str) -> int:
    invoice = create_invoice(
        conn, ACTOR, customer_id=1, due_date=due, lines=[("Berthing", 1, total)]
    )
    invoice_id = int(str(invoice["id"]))
    issue_invoice(conn, ACTOR, invoice_id, "2027-01-01")
    return invoice_id


def test_allocate_payment_oldest_first_with_remainder(conn: sqlite3.Connection) -> None:
    later = issued_invoice(conn, 5000, "2027-03-01")
    earlier = issued_invoice(conn, 3000, "2027-02-01")
    result = allocate_payment(
        conn,
        ACTOR,
        customer_id=1,
        amount_cents=6500,
        method="transfer",
        received_date="2027-01-15",
    )
    allocations = result["allocations"]
    assert isinstance(allocations, list)
    assert [(a["invoice_id"], a["applied_cents"]) for a in allocations] == [
        (earlier, 3000),
        (later, 3500),
    ]
    assert result["unallocated_cents"] == 0
    assert get_invoice(conn, earlier)["status"] == "paid"
    assert get_invoice(conn, later)["balance_cents"] == 1500

    over = allocate_payment(
        conn,
        ACTOR,
        customer_id=1,
        amount_cents=2000,
        method="card",
        received_date="2027-01-16",
    )
    assert over["unallocated_cents"] == 500
    assert get_invoice(conn, later)["status"] == "paid"
    payments = conn.execute("SELECT SUM(amount_cents) FROM payments").fetchone()[0]
    assert payments == 8000  # remainder never recorded


def test_apply_credit_exact_balance_pays_invoice(conn: sqlite3.Connection) -> None:
    invoice_id = issued_invoice(conn, 10000, "2027-02-01")
    record_payment(
        conn,
        ACTOR,
        invoice_id=invoice_id,
        amount_cents=4000,
        method="card",
        received_date="2027-01-10",
    )
    credit = issue_credit(
        conn,
        ACTOR,
        customer_id=1,
        amount_cents=6000,
        reason="overcharged electricity",
        invoice_id=invoice_id,
    )
    result = apply_credit(
        conn,
        ACTOR,
        credit_id=int(str(credit["id"])),
        invoice_id=invoice_id,
        received_date="2027-01-12",
    )
    invoice = result["invoice"]
    assert isinstance(invoice, dict)
    assert invoice["status"] == "paid"
    assert invoice["balance_cents"] == 0
    applied = result["credit"]
    assert isinstance(applied, dict)
    assert applied["status"] == "applied"
    assert applied["applied_invoice_id"] == invoice_id
    row = conn.execute("SELECT method, reference FROM payments ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(row) == ("other", f"credit note {credit['id']}")


def test_credit_exceeding_balance_refused_whole(conn: sqlite3.Connection) -> None:
    invoice_id = issued_invoice(conn, 5000, "2027-02-01")
    credit = issue_credit(conn, ACTOR, customer_id=1, amount_cents=5001, reason="goodwill")
    with pytest.raises(ConflictError) as exc:
        apply_credit(conn, ACTOR, credit_id=int(str(credit["id"])), invoice_id=invoice_id)
    assert exc.value.code == "credit_exceeds_balance"
    assert get_invoice(conn, invoice_id)["balance_cents"] == 5000
    assert list_credits(conn, status="open")[0]["id"] == credit["id"]


def test_void_and_report(conn: sqlite3.Connection) -> None:
    first = issue_credit(conn, ACTOR, customer_id=1, amount_cents=1200, reason="a")
    issue_credit(conn, ACTOR, customer_id=1, amount_cents=800, reason="b")
    voided = void_credit(conn, ACTOR, int(str(first["id"])))
    assert voided["status"] == "void"
    with pytest.raises(StateError) as exc:
        void_credit(conn, ACTOR, int(str(first["id"])))
    assert exc.value.code == "credit_not_open"
    report = credits_report(conn)
    assert report["total_open_cents"] == 800
    customers = report["customers"]
    assert isinstance(customers, list)
    assert customers[0]["open_notes"] == 1
