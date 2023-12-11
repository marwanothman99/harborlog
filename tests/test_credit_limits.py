import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.billing import create_invoice, issue_invoice, record_payment, void_invoice
from moorwise.credit_limits import (
    SCHEMA_SQL,
    assert_credit,
    check_credit,
    credit_report,
    customer_exposure,
    get_credit_limit,
    place_hold,
    release_hold,
    set_credit_limit,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_customer(connection, ACTOR, name="Ben", email="ben@example.com")
    yield connection
    connection.close()


def issued_invoice(conn: sqlite3.Connection, customer_id: int, total: int) -> int:
    invoice = create_invoice(
        conn,
        ACTOR,
        customer_id=customer_id,
        due_date="2027-02-01",
        lines=[("Berthing", 1, total)],
    )
    invoice_id = int(str(invoice["id"]))
    issue_invoice(conn, ACTOR, invoice_id, "2027-01-01")
    return invoice_id


def test_unset_limit_is_none_not_zero(conn: sqlite3.Connection) -> None:
    unset = get_credit_limit(conn, 1)
    assert unset["limit_cents"] is None
    assert unset["configured"] is False
    assert unset["hold"] is False
    assert unset["updated_at"] is None

    set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=0)
    zero = get_credit_limit(conn, 1)
    assert zero["limit_cents"] == 0
    assert zero["configured"] is True
    assert zero["updated_at"] is not None


def test_set_limit_replaces_and_preserves_hold(conn: sqlite3.Connection) -> None:
    place_hold(conn, ACTOR, customer_id=1, reason="two bounced payments")
    result = set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=50000)
    assert result["limit_cents"] == 50000
    assert result["hold"] is True
    assert result["hold_reason"] == "two bounced payments"

    result = set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=75000)
    assert result["limit_cents"] == 75000
    assert result["hold"] is True


def test_hold_before_limit_then_release(conn: sqlite3.Connection) -> None:
    held = place_hold(conn, ACTOR, customer_id=1, reason="  dispute open  ")
    assert held["limit_cents"] is None
    assert held["hold"] is True
    assert held["hold_reason"] == "dispute open"

    with pytest.raises(StateError) as again:
        place_hold(conn, ACTOR, customer_id=1, reason="another reason")
    assert again.value.code == "already_on_hold"

    released = release_hold(conn, ACTOR, customer_id=1)
    assert released["hold"] is False
    assert released["hold_reason"] == ""
    assert released["limit_cents"] is None

    with pytest.raises(StateError) as not_held:
        release_hold(conn, ACTOR, customer_id=1)
    assert not_held.value.code == "not_on_hold"


def test_hold_reason_and_inputs_validated(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        place_hold(conn, ACTOR, customer_id=1, reason="   ")
    with pytest.raises(ValidationError):
        set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=-1)
    with pytest.raises(ValidationError):
        check_credit(conn, 1, -1)
    with pytest.raises(ValidationError):
        set_credit_limit(conn, "  ", customer_id=1, limit_cents=100)
    with pytest.raises(NotFoundError):
        get_credit_limit(conn, 99)
    with pytest.raises(NotFoundError):
        set_credit_limit(conn, ACTOR, customer_id=99, limit_cents=100)
    with pytest.raises(NotFoundError):
        customer_exposure(conn, 99)


def test_exposure_counts_only_open_balances(conn: sqlite3.Connection) -> None:
    issued_invoice(conn, 1, 10000)
    partial = issued_invoice(conn, 1, 6000)
    record_payment(
        conn,
        ACTOR,
        invoice_id=partial,
        amount_cents=2500,
        method="card",
        received_date="2027-01-10",
    )
    paid = issued_invoice(conn, 1, 4000)
    record_payment(
        conn,
        ACTOR,
        invoice_id=paid,
        amount_cents=4000,
        method="card",
        received_date="2027-01-10",
    )
    create_invoice(
        conn,
        ACTOR,
        customer_id=1,
        due_date="2027-02-01",
        lines=[("Draft only", 1, 99999)],
    )
    voided = issued_invoice(conn, 1, 7000)
    void_invoice(conn, ACTOR, voided, "raised in error")
    issued_invoice(conn, 2, 12345)

    # 10000 issued + (6000 - 2500) partial; paid/draft/void excluded.
    assert customer_exposure(conn, 1) == 13500
    assert customer_exposure(conn, 2) == 12345


def test_check_boundary_exact_limit_allowed_one_cent_over_refused(
    conn: sqlite3.Connection,
) -> None:
    set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=20000)
    issued_invoice(conn, 1, 13500)

    exact = check_credit(conn, 1, 6500)
    assert exact["allowed"] is True
    assert exact["reasons"] == []
    assert exact["exposure_cents"] == 13500
    assert exact["headroom_cents"] == 6500

    over = check_credit(conn, 1, 6501)
    assert over["allowed"] is False
    assert over["reasons"] == ["over_limit"]

    assert assert_credit(conn, 1, 6500)["allowed"] is True
    with pytest.raises(ConflictError) as refused:
        assert_credit(conn, 1, 6501)
    assert refused.value.code == "credit_limit_exceeded"


def test_unlimited_and_zero_limit_checks(conn: sqlite3.Connection) -> None:
    issued_invoice(conn, 1, 999999)
    unlimited = check_credit(conn, 1, 999999)
    assert unlimited["allowed"] is True
    assert unlimited["limit_cents"] is None
    assert unlimited["headroom_cents"] is None

    set_credit_limit(conn, ACTOR, customer_id=2, limit_cents=0)
    assert check_credit(conn, 2, 0)["allowed"] is True
    refused = check_credit(conn, 2, 1)
    assert refused["allowed"] is False
    assert refused["reasons"] == ["over_limit"]
    assert refused["headroom_cents"] == 0


def test_hold_blocks_and_both_reasons_reported(conn: sqlite3.Connection) -> None:
    set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=10000)
    issued_invoice(conn, 1, 10000)
    place_hold(conn, ACTOR, customer_id=1, reason="court order")

    decision = check_credit(conn, 1, 1)
    assert decision["allowed"] is False
    assert decision["reasons"] == ["on_hold", "over_limit"]
    assert decision["hold_reason"] == "court order"

    # The hold is the deliberate block, so it is the raised error.
    with pytest.raises(StateError) as held:
        assert_credit(conn, 1, 1)
    assert held.value.code == "credit_hold"

    release_hold(conn, ACTOR, customer_id=1)
    assert check_credit(conn, 1, 0)["allowed"] is True


def test_credit_report_exact_values(conn: sqlite3.Connection) -> None:
    set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=20000)
    issued_invoice(conn, 1, 13500)
    place_hold(conn, ACTOR, customer_id=2, reason="dispute")
    issued_invoice(conn, 2, 30000)
    create_customer(conn, ACTOR, name="Cid", email="cid@example.com")
    set_credit_limit(conn, ACTOR, customer_id=3, limit_cents=0)
    issued_invoice(conn, 3, 500)

    report = credit_report(conn)
    customers = report["customers"]
    assert isinstance(customers, list)
    # Largest exposure first: Ben 30000, Ada 13500, Cid 500.
    assert [c["customer_id"] for c in customers] == [2, 1, 3]
    ben, ada, cid = customers
    assert ben["limit_cents"] is None
    assert ben["hold"] is True
    assert ben["utilisation_basis_points"] is None
    assert ben["over_limit"] is False
    assert ada["utilisation_basis_points"] == 6750  # 13500/20000
    assert ada["over_limit"] is False
    assert cid["limit_cents"] == 0
    assert cid["utilisation_basis_points"] is None
    assert cid["over_limit"] is True

    assert report["total_exposure_cents"] == 44000
    assert report["total_limit_cents"] == 20000
    assert report["customers_on_hold"] == 1
    assert report["customers_over_limit"] == 1


def test_mutations_audited(conn: sqlite3.Connection) -> None:
    set_credit_limit(conn, ACTOR, customer_id=1, limit_cents=10000)
    place_hold(conn, ACTOR, customer_id=1, reason="dispute")
    release_hold(conn, ACTOR, customer_id=1)
    rows = conn.execute(
        "SELECT action, detail FROM audit_log WHERE entity = 'credit_limit' "
        "AND entity_id = 1 ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["detail"]) for row in rows] == [
        ("set_limit", "10000"),
        ("place_hold", "dispute"),
        ("release_hold", ""),
    ]
