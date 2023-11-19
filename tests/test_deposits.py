import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.billing import create_invoice, issue_invoice
from moorwise.deposits import (
    SCHEMA_SQL,
    apply_deposit_to_invoice,
    deposits_report,
    forfeit_deposit,
    get_deposit,
    hold_deposit,
    list_deposits,
    return_deposit,
)
from moorwise.errors import ConflictError, ValidationError
from moorwise.registry import create_customer
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def _issued_invoice(conn: sqlite3.Connection, customer_id: int, total: int) -> int:
    invoice = create_invoice(
        conn,
        ACTOR,
        customer_id=customer_id,
        due_date="2027-02-01",
        lines=[("Berthing", 1, total)],
    )
    invoice_id = int(invoice["id"])  # type: ignore[arg-type]
    issue_invoice(conn, ACTOR, invoice_id, "2027-01-12")
    return invoice_id


def test_hold_and_partial_return_then_full_return(conn: sqlite3.Connection) -> None:
    deposit = hold_deposit(
        conn, ACTOR, customer_id=1, source="contract", source_id=7, amount_cents=60000
    )
    assert deposit["status"] == "held"
    assert deposit["remaining_cents"] == 60000

    deposit = return_deposit(conn, ACTOR, 1, 25000)
    assert deposit["status"] == "partially_returned"
    assert deposit["returned_cents"] == 25000
    assert deposit["remaining_cents"] == 35000

    deposit = return_deposit(conn, ACTOR, 1, 35000)
    assert deposit["status"] == "returned"
    assert deposit["remaining_cents"] == 0

    with pytest.raises(ConflictError) as excinfo:
        return_deposit(conn, ACTOR, 1, 1)
    assert excinfo.value.code == "deposit_insufficient"


def test_forfeit_requires_reason_and_full_forfeit_status(
    conn: sqlite3.Connection,
) -> None:
    hold_deposit(conn, ACTOR, customer_id=1, source="reservation", source_id=3, amount_cents=10000)
    with pytest.raises(ValidationError):
        forfeit_deposit(conn, ACTOR, 1, 4000, "  ")

    deposit = forfeit_deposit(conn, ACTOR, 1, 4000, "damaged cleat")
    assert deposit["status"] == "partially_returned"
    assert deposit["forfeited_cents"] == 4000
    assert deposit["remaining_cents"] == 6000

    deposit = forfeit_deposit(conn, ACTOR, 1, 6000, "unpaid fuel")
    assert deposit["status"] == "forfeited"
    assert deposit["remaining_cents"] == 0


def test_mixed_settlement_is_partially_returned_when_exhausted(
    conn: sqlite3.Connection,
) -> None:
    hold_deposit(conn, ACTOR, customer_id=1, source="other", amount_cents=20000)
    forfeit_deposit(conn, ACTOR, 1, 5000, "late checkout cleaning")
    deposit = return_deposit(conn, ACTOR, 1, 15000)
    assert deposit["status"] == "partially_returned"
    assert deposit["remaining_cents"] == 0
    assert deposit["returned_cents"] == 15000
    assert deposit["forfeited_cents"] == 5000


def test_never_settle_more_than_remaining(conn: sqlite3.Connection) -> None:
    hold_deposit(conn, ACTOR, customer_id=1, source="contract", source_id=1, amount_cents=8000)
    return_deposit(conn, ACTOR, 1, 3000)
    for action in (
        lambda: return_deposit(conn, ACTOR, 1, 5001),
        lambda: forfeit_deposit(conn, ACTOR, 1, 5001, "damage"),
    ):
        with pytest.raises(ConflictError) as excinfo:
            action()
        assert excinfo.value.code == "deposit_insufficient"
    deposit = get_deposit(conn, 1)
    assert deposit["returned_cents"] == 3000
    assert deposit["forfeited_cents"] == 0
    assert deposit["remaining_cents"] == 5000


def test_apply_to_invoice_records_payment_and_applied_cents(
    conn: sqlite3.Connection,
) -> None:
    invoice_id = _issued_invoice(conn, 1, 9000)
    hold_deposit(conn, ACTOR, customer_id=1, source="contract", source_id=2, amount_cents=12000)

    result = apply_deposit_to_invoice(
        conn,
        ACTOR,
        deposit_id=1,
        invoice_id=invoice_id,
        amount_cents=9000,
        received_date="2027-01-20",
    )
    deposit = result["deposit"]
    invoice = result["invoice"]
    assert isinstance(deposit, dict) and isinstance(invoice, dict)
    assert deposit["applied_cents"] == 9000
    assert deposit["returned_cents"] == 0
    assert deposit["remaining_cents"] == 3000
    assert deposit["status"] == "partially_returned"
    assert invoice["status"] == "paid"
    assert invoice["balance_cents"] == 0

    payment = conn.execute(
        "SELECT amount_cents, method, reference FROM payments WHERE invoice_id = ?",
        (invoice_id,),
    ).fetchone()
    assert (payment["amount_cents"], payment["method"], payment["reference"]) == (
        9000,
        "other",
        "deposit 1",
    )

    # Returning the rest with no forfeiture settles as returned.
    deposit = return_deposit(conn, ACTOR, 1, 3000)
    assert deposit["status"] == "returned"


def test_apply_refuses_other_customers_invoice_and_overdraw(
    conn: sqlite3.Connection,
) -> None:
    other_invoice = _issued_invoice(conn, 2, 5000)
    own_invoice = _issued_invoice(conn, 1, 5000)
    hold_deposit(conn, ACTOR, customer_id=1, source="other", amount_cents=4000)

    with pytest.raises(ValidationError) as excinfo:
        apply_deposit_to_invoice(
            conn, ACTOR, deposit_id=1, invoice_id=other_invoice, amount_cents=1000
        )
    assert excinfo.value.code == "invoice_customer_mismatch"

    with pytest.raises(ConflictError) as excinfo:
        apply_deposit_to_invoice(
            conn, ACTOR, deposit_id=1, invoice_id=own_invoice, amount_cents=4001
        )
    assert excinfo.value.code == "deposit_insufficient"

    # Nothing was recorded by either refusal.
    assert conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0
    assert get_deposit(conn, 1)["applied_cents"] == 0


def test_hold_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        hold_deposit(conn, ACTOR, customer_id=1, source="contract", amount_cents=1000)
    with pytest.raises(ValidationError):
        hold_deposit(conn, ACTOR, customer_id=1, source="vault", source_id=1, amount_cents=1000)
    with pytest.raises(ValidationError):
        hold_deposit(conn, ACTOR, customer_id=1, source="other", amount_cents=0)
    assert list_deposits(conn) == []


def test_list_filters_and_report(conn: sqlite3.Connection) -> None:
    hold_deposit(conn, ACTOR, customer_id=1, source="contract", source_id=1, amount_cents=60000)
    hold_deposit(conn, ACTOR, customer_id=1, source="reservation", source_id=9, amount_cents=10000)
    hold_deposit(conn, ACTOR, customer_id=2, source="contract", source_id=4, amount_cents=30000)
    return_deposit(conn, ACTOR, 2, 10000)
    forfeit_deposit(conn, ACTOR, 3, 5000, "damage")

    assert [d["id"] for d in list_deposits(conn, customer_id=1)] == [1, 2]
    assert [d["id"] for d in list_deposits(conn, status="held")] == [1]
    assert [d["id"] for d in list_deposits(conn, status="returned")] == [2]

    report = deposits_report(conn)
    assert report["total_held_cents"] == 85000
    assert report["total_returned_cents"] == 10000
    assert report["total_forfeited_cents"] == 5000
    assert report["total_applied_cents"] == 0
    customers = report["customers"]
    assert isinstance(customers, list)
    assert [(row["customer_id"], row["held_cents"]) for row in customers] == [
        (1, 60000),
        (2, 25000),
    ]


def test_mutations_are_audited(conn: sqlite3.Connection) -> None:
    invoice_id = _issued_invoice(conn, 1, 2000)
    hold_deposit(conn, ACTOR, customer_id=1, source="contract", source_id=5, amount_cents=10000)
    return_deposit(conn, ACTOR, 1, 3000)
    forfeit_deposit(conn, ACTOR, 1, 1000, "damage")
    apply_deposit_to_invoice(conn, ACTOR, deposit_id=1, invoice_id=invoice_id, amount_cents=2000)
    actions = [
        row["action"]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'deposit' ORDER BY id"
        ).fetchall()
    ]
    assert actions == ["hold", "return", "forfeit", "apply"]
