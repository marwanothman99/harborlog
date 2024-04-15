import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.claims import (
    SCHEMA_SQL,
    approve_claim,
    claims_report,
    close_claim,
    deny_claim,
    file_claim,
    get_claim,
    list_claim_payments,
    list_claims,
    record_claim_payment,
    start_review,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def _file(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "policy_number": "POL-100",
        "incident_on": "2027-03-01",
        "description": "Storm damage to the mast",
        "claimed_cents": 500000,
        "deductible_cents": 25000,
        "filed_on": "2027-03-05",
    }
    kwargs.update(overrides)
    return file_claim(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_file_review_approve_and_pay_in_full(conn: sqlite3.Connection) -> None:
    claim = _file(conn)
    assert claim["status"] == "filed"
    assert claim["vessel_name"] == "Analytical"
    assert claim["approved_cents"] is None
    assert claim["payable_cents"] is None
    assert claim["outstanding_cents"] is None
    assert claim["paid_cents"] == 0

    claim = start_review(conn, ACTOR, 1)
    assert claim["status"] == "under_review"

    claim = approve_claim(conn, ACTOR, 1, 400000)
    assert claim["status"] == "approved"
    assert claim["approved_cents"] == 400000
    # Payable is approved less the 25000 deductible.
    assert claim["payable_cents"] == 375000
    assert claim["outstanding_cents"] == 375000

    claim = record_claim_payment(
        conn,
        ACTOR,
        claim_id=1,
        amount_cents=200000,
        paid_on="2027-04-01",
        reference="WIRE-1",
    )
    assert claim["status"] == "approved"
    assert claim["paid_cents"] == 200000
    assert claim["outstanding_cents"] == 175000

    claim = record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=175000, paid_on="2027-04-15")
    assert claim["status"] == "paid"
    assert claim["paid_cents"] == 375000
    assert claim["outstanding_cents"] == 0

    payments = list_claim_payments(conn, 1)
    assert [p["amount_cents"] for p in payments] == [200000, 175000]
    assert payments[0]["reference"] == "WIRE-1"

    claim = close_claim(conn, ACTOR, 1)
    assert claim["status"] == "closed"


def test_approve_full_claimed_amount_and_zero_deductible(
    conn: sqlite3.Connection,
) -> None:
    _file(conn, deductible_cents=0)
    claim = approve_claim(conn, ACTOR, 1, 500000)
    assert claim["payable_cents"] == 500000
    claim = record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=500000, paid_on="2027-03-20")
    assert claim["status"] == "paid"


def test_approve_above_claimed_refused(conn: sqlite3.Connection) -> None:
    _file(conn)
    with pytest.raises(ConflictError) as excinfo:
        approve_claim(conn, ACTOR, 1, 500001)
    assert excinfo.value.code == "approved_exceeds_claimed"
    assert get_claim(conn, 1)["status"] == "filed"
    assert get_claim(conn, 1)["approved_cents"] is None


def test_approve_at_or_below_deductible_settles_paid(
    conn: sqlite3.Connection,
) -> None:
    _file(conn)
    claim = approve_claim(conn, ACTOR, 1, 25000)
    assert claim["status"] == "paid"
    assert claim["payable_cents"] == 0
    assert claim["outstanding_cents"] == 0
    with pytest.raises(ConflictError) as excinfo:
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=1, paid_on="2027-04-01")
    assert excinfo.value.code == "claim_overpayment"
    assert close_claim(conn, ACTOR, 1)["status"] == "closed"


def test_overpayment_refused_and_state_untouched(conn: sqlite3.Connection) -> None:
    _file(conn)
    approve_claim(conn, ACTOR, 1, 100000)  # payable 75000
    with pytest.raises(ConflictError) as excinfo:
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=75001, paid_on="2027-04-01")
    assert excinfo.value.code == "claim_overpayment"
    claim = get_claim(conn, 1)
    assert claim["status"] == "approved"
    assert claim["paid_cents"] == 0
    assert list_claim_payments(conn, 1) == []

    record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=70000, paid_on="2027-04-01")
    with pytest.raises(ConflictError):
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=5001, paid_on="2027-04-02")
    claim = record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=5000, paid_on="2027-04-02")
    assert claim["status"] == "paid"


def test_payment_requires_approved_claim(conn: sqlite3.Connection) -> None:
    _file(conn)
    with pytest.raises(StateError) as excinfo:
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=1000, paid_on="2027-04-01")
    assert excinfo.value.code == "claim_not_payable"

    start_review(conn, ACTOR, 1)
    with pytest.raises(StateError):
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=1000, paid_on="2027-04-01")

    deny_claim(conn, ACTOR, 1, "wear and tear excluded")
    with pytest.raises(StateError):
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=1000, paid_on="2027-04-01")


def test_deny_requires_reason_and_records_it(conn: sqlite3.Connection) -> None:
    _file(conn)
    with pytest.raises(ValidationError):
        deny_claim(conn, ACTOR, 1, "   ")
    claim = deny_claim(conn, ACTOR, 1, "incident outside policy period")
    assert claim["status"] == "denied"
    assert claim["denial_reason"] == "incident outside policy period"
    assert claim["approved_cents"] is None
    assert close_claim(conn, ACTOR, 1)["status"] == "closed"


def test_invalid_transitions_refused(conn: sqlite3.Connection) -> None:
    _file(conn)
    with pytest.raises(StateError) as excinfo:
        close_claim(conn, ACTOR, 1)
    assert excinfo.value.code == "invalid_claim_transition"

    start_review(conn, ACTOR, 1)
    with pytest.raises(StateError):
        start_review(conn, ACTOR, 1)
    with pytest.raises(StateError):
        close_claim(conn, ACTOR, 1)

    approve_claim(conn, ACTOR, 1, 100000)
    with pytest.raises(StateError):
        approve_claim(conn, ACTOR, 1, 100000)
    with pytest.raises(StateError):
        deny_claim(conn, ACTOR, 1, "too late")
    with pytest.raises(StateError):
        close_claim(conn, ACTOR, 1)

    record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=75000, paid_on="2027-04-01")
    with pytest.raises(StateError):
        deny_claim(conn, ACTOR, 1, "too late")
    close_claim(conn, ACTOR, 1)
    with pytest.raises(StateError):
        close_claim(conn, ACTOR, 1)
    with pytest.raises(StateError) as excinfo:
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=1, paid_on="2027-04-02")
    assert excinfo.value.code == "claim_not_payable"


def test_file_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(NotFoundError):
        _file(conn, vessel_id=99)
    with pytest.raises(ValidationError):
        _file(conn, claimed_cents=0)
    with pytest.raises(ValidationError):
        _file(conn, claimed_cents=True)
    with pytest.raises(ValidationError):
        _file(conn, deductible_cents=-1)
    with pytest.raises(ValidationError):
        _file(conn, policy_number="  ")
    with pytest.raises(ValidationError):
        _file(conn, description="")
    with pytest.raises(ValidationError):
        _file(conn, incident_on="2027-3-1")
    with pytest.raises(ValidationError) as excinfo:
        _file(conn, filed_on="2027-02-28")
    assert excinfo.value.code == "filed_before_incident"
    assert list_claims(conn) == []


def test_payment_validation(conn: sqlite3.Connection) -> None:
    _file(conn)
    approve_claim(conn, ACTOR, 1, 100000)
    with pytest.raises(ValidationError):
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=0, paid_on="2027-04-01")
    with pytest.raises(ValidationError):
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=True, paid_on="2027-04-01")
    with pytest.raises(ValidationError) as excinfo:
        record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=1000, paid_on="2027-03-04")
    assert excinfo.value.code == "paid_before_filed"
    with pytest.raises(NotFoundError):
        record_claim_payment(conn, ACTOR, claim_id=99, amount_cents=1000, paid_on="2027-04-01")
    with pytest.raises(NotFoundError):
        get_claim(conn, 99)
    with pytest.raises(NotFoundError):
        list_claim_payments(conn, 99)


def test_list_claims_filters(conn: sqlite3.Connection) -> None:
    _file(conn)
    _file(conn, policy_number="POL-200", incident_on="2027-05-01", filed_on="2027-05-02")
    deny_claim(conn, ACTOR, 2, "duplicate of claim 1")
    assert [c["id"] for c in list_claims(conn)] == [1, 2]
    assert [c["id"] for c in list_claims(conn, vessel_id=1)] == [1, 2]
    assert list_claims(conn, vessel_id=99) == []
    assert [c["id"] for c in list_claims(conn, status="denied")] == [2]
    assert [c["id"] for c in list_claims(conn, status="filed")] == [1]
    with pytest.raises(ValidationError):
        list_claims(conn, status="pending")


def test_claims_report(conn: sqlite3.Connection) -> None:
    assert claims_report(conn) == {
        "by_status": {
            status: {"claims": 0, "claimed_cents": 0, "approved_cents": 0}
            for status in ("filed", "under_review", "approved", "denied", "paid", "closed")
        },
        "total_claims": 0,
        "total_paid_cents": 0,
        "outstanding_claims": 0,
        "outstanding_cents": 0,
    }

    _file(conn)  # 1: approved 400000, payable 375000, paid 200000
    start_review(conn, ACTOR, 1)
    approve_claim(conn, ACTOR, 1, 400000)
    record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=200000, paid_on="2027-04-01")

    _file(conn, claimed_cents=100000, deductible_cents=10000)  # 2: approved, unpaid
    approve_claim(conn, ACTOR, 2, 90000)  # payable 80000

    _file(conn, claimed_cents=50000)  # 3: denied
    deny_claim(conn, ACTOR, 3, "excluded peril")

    _file(conn, claimed_cents=60000, deductible_cents=0)  # 4: paid then closed
    approve_claim(conn, ACTOR, 4, 60000)
    record_claim_payment(conn, ACTOR, claim_id=4, amount_cents=60000, paid_on="2027-04-01")
    close_claim(conn, ACTOR, 4)

    _file(conn, claimed_cents=70000)  # 5: still filed

    report = claims_report(conn)
    assert report["total_claims"] == 5
    assert report["total_paid_cents"] == 260000
    # Outstanding: claim 1 owes 175000, claim 2 owes 80000.
    assert report["outstanding_claims"] == 2
    assert report["outstanding_cents"] == 255000
    by_status = report["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["approved"] == {
        "claims": 2,
        "claimed_cents": 600000,
        "approved_cents": 490000,
    }
    assert by_status["denied"] == {
        "claims": 1,
        "claimed_cents": 50000,
        "approved_cents": 0,
    }
    assert by_status["closed"] == {
        "claims": 1,
        "claimed_cents": 60000,
        "approved_cents": 60000,
    }
    assert by_status["filed"] == {
        "claims": 1,
        "claimed_cents": 70000,
        "approved_cents": 0,
    }
    assert by_status["paid"] == {"claims": 0, "claimed_cents": 0, "approved_cents": 0}
    assert by_status["under_review"] == {
        "claims": 0,
        "claimed_cents": 0,
        "approved_cents": 0,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _file(conn)
    start_review(conn, ACTOR, 1)
    approve_claim(conn, ACTOR, 1, 400000)
    record_claim_payment(conn, ACTOR, claim_id=1, amount_cents=375000, paid_on="2027-04-01")
    close_claim(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, entity, entity_id, actor FROM audit_log "
        "WHERE entity = 'claim' ORDER BY id"
    ).fetchall()
    assert [(r["action"], r["entity_id"], r["actor"]) for r in rows] == [
        ("file", 1, ACTOR),
        ("review", 1, ACTOR),
        ("approve", 1, ACTOR),
        ("payment", 1, ACTOR),
        ("close", 1, ACTOR),
    ]
