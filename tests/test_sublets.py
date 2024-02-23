import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.contracts import create_contract, transition_contract
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_berth, create_customer, create_vessel
from moorwise.store import connect
from moorwise.sublets import (
    SCHEMA_SQL,
    activate_sublet,
    approve_sublet,
    cancel_sublet,
    end_sublet,
    get_sublet,
    invoice_sublet_months,
    list_sublets,
    reject_sublet,
    request_sublet,
    sublets_report,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    """Contract holder Ada (vessel 1), subtenant Ben (vessels 2 and 3).

    Berth A1 is 1200x450; Ada's contract runs 2027-01-01..2028-01-01.
    Ben's vessel 2 fits; vessel 3 is too long for the berth.
    """
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Ben Bova", email="ben@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2028-12-31",
    )
    create_vessel(
        connection,
        ACTOR,
        customer_id=2,
        name="Wanderer",
        registration="REG-2",
        length_cm=900,
        beam_cm=320,
        draft_cm=160,
        insurance_expiry="2028-12-31",
    )
    create_vessel(
        connection,
        ACTOR,
        customer_id=2,
        name="Too Long",
        registration="REG-3",
        length_cm=1300,
        beam_cm=320,
        draft_cm=160,
        insurance_expiry="2028-12-31",
    )
    create_berth(
        connection,
        ACTOR,
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
        has_power=True,
        has_water=True,
    )
    create_contract(
        connection,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-01",
        end="2028-01-01",
        monthly_cents=60000,
        activate=True,
    )
    yield connection
    connection.close()


def _request(
    conn: sqlite3.Connection,
    *,
    starts_on: str = "2027-03-01",
    ends_on: str = "2027-06-01",
    monthly_cents: int = 50000,
    marina_fee_basis_points: int = 1000,
    vessel_id: int = 2,
    subtenant_customer_id: int = 2,
    contract_id: int = 1,
) -> dict[str, object]:
    return request_sublet(
        conn,
        ACTOR,
        contract_id=contract_id,
        subtenant_customer_id=subtenant_customer_id,
        vessel_id=vessel_id,
        starts_on=starts_on,
        ends_on=ends_on,
        monthly_cents=monthly_cents,
        marina_fee_basis_points=marina_fee_basis_points,
    )


def test_request_records_pending_sublet(conn: sqlite3.Connection) -> None:
    sublet = _request(conn)
    assert sublet["id"] == 1
    assert sublet["status"] == "pending"
    assert sublet["berth_code"] == "A1"
    assert sublet["subtenant_name"] == "Ben Bova"
    assert sublet["contract_customer_name"] == "Ada Lovelace"
    assert sublet["monthly_cents"] == 50000
    assert sublet["marina_fee_bp"] == 1000
    assert sublet["invoiced_months"] == 0
    assert sublet["invoiced_fee_cents"] == 0
    rows = conn.execute(
        "SELECT action FROM audit_log WHERE entity = 'sublet' ORDER BY id"
    ).fetchall()
    assert [row["action"] for row in rows] == ["request"]


def test_request_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as caught:
        _request(conn, starts_on="2026-12-01")
    assert caught.value.code == "sublet_outside_contract"
    with pytest.raises(ValidationError) as caught:
        _request(conn, ends_on="2028-01-02")
    assert caught.value.code == "sublet_outside_contract"
    with pytest.raises(ValidationError) as caught:
        _request(conn, subtenant_customer_id=1, vessel_id=1)
    assert caught.value.code == "subtenant_is_contract_holder"
    with pytest.raises(ValidationError) as caught:
        _request(conn, vessel_id=1)
    assert caught.value.code == "vessel_customer_mismatch"
    with pytest.raises(ConflictError) as caught:
        _request(conn, vessel_id=3)
    assert caught.value.code == "vessel_does_not_fit"
    with pytest.raises(ValidationError) as caught:
        _request(conn, marina_fee_basis_points=5001)
    assert caught.value.code == "marina_fee_too_high"
    with pytest.raises(ValidationError):
        _request(conn, marina_fee_basis_points=-1)
    with pytest.raises(ValidationError):
        _request(conn, monthly_cents=-1)
    with pytest.raises(ValidationError):
        _request(conn, starts_on="2027-06-01", ends_on="2027-06-01")
    # The full contract window itself is inside the contract.
    whole = _request(conn, starts_on="2027-01-01", ends_on="2028-01-01")
    assert whole["status"] == "pending"


def test_draft_contract_cannot_be_sublet(conn: sqlite3.Connection) -> None:
    create_berth(
        conn,
        ACTOR,
        code="A2",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
    )
    draft = create_contract(
        conn,
        ACTOR,
        vessel_id=1,
        berth_id=2,
        start="2027-01-01",
        end="2028-01-01",
        monthly_cents=60000,
    )
    assert draft["status"] == "draft"
    with pytest.raises(StateError) as caught:
        _request(conn, contract_id=2)
    assert caught.value.code == "contract_not_active"


def test_approved_sublet_blocks_overlap_but_not_adjacency(
    conn: sqlite3.Connection,
) -> None:
    first = _request(conn)
    # A competing pending request may overlap while neither is approved.
    rival = _request(conn, starts_on="2027-04-01", ends_on="2027-07-01")
    approve_sublet(conn, ACTOR, 1)
    with pytest.raises(ConflictError) as caught:
        approve_sublet(conn, ACTOR, 2)
    assert caught.value.code == "sublet_overlap"
    assert get_sublet(conn, 2)["status"] == "pending"
    with pytest.raises(ConflictError) as caught:
        _request(conn, starts_on="2027-05-01", ends_on="2027-08-01")
    assert caught.value.code == "sublet_overlap"
    # Half-open windows: starting the day the approved sublet ends is free.
    adjacent = _request(conn, starts_on="2027-06-01", ends_on="2027-09-01")
    assert adjacent["status"] == "pending"
    assert first["id"] == 1
    assert rival["id"] == 2


def test_transitions(conn: sqlite3.Connection) -> None:
    _request(conn)
    with pytest.raises(StateError) as caught:
        activate_sublet(conn, ACTOR, 1)
    assert caught.value.code == "invalid_sublet_transition"
    with pytest.raises(StateError):
        end_sublet(conn, ACTOR, 1)
    assert approve_sublet(conn, ACTOR, 1)["status"] == "approved"
    with pytest.raises(StateError):
        reject_sublet(conn, ACTOR, 1)
    assert activate_sublet(conn, ACTOR, 1)["status"] == "active"
    with pytest.raises(StateError):
        cancel_sublet(conn, ACTOR, 1)
    assert end_sublet(conn, ACTOR, 1)["status"] == "ended"
    with pytest.raises(StateError):
        end_sublet(conn, ACTOR, 1)

    _request(conn, starts_on="2027-07-01", ends_on="2027-10-01")
    assert reject_sublet(conn, ACTOR, 2)["status"] == "rejected"
    with pytest.raises(StateError):
        approve_sublet(conn, ACTOR, 2)

    _request(conn, starts_on="2027-07-01", ends_on="2027-10-01")
    approve_sublet(conn, ACTOR, 3)
    assert cancel_sublet(conn, ACTOR, 3)["status"] == "cancelled"
    # Cancelling an approved sublet frees its window for a new request.
    freed = _request(conn, starts_on="2027-08-01", ends_on="2027-11-01")
    assert freed["status"] == "pending"


def test_approval_refused_after_contract_ends(conn: sqlite3.Connection) -> None:
    _request(conn)
    transition_contract(conn, ACTOR, 1, "ended")
    with pytest.raises(StateError) as caught:
        approve_sublet(conn, ACTOR, 1)
    assert caught.value.code == "contract_not_active"


def test_invoice_months_with_marina_fee_line(conn: sqlite3.Connection) -> None:
    _request(conn)  # 2027-03-01..2027-06-01, 50000/month, 10% fee
    with pytest.raises(StateError) as caught:
        invoice_sublet_months(conn, ACTOR, sublet_id=1, months=1, due_date="2027-04-01")
    assert caught.value.code == "sublet_not_billable"
    approve_sublet(conn, ACTOR, 1)
    invoice = invoice_sublet_months(conn, ACTOR, sublet_id=1, months=2, due_date="2027-04-01")
    # Rent 2 x 50000 = 100000, fee 2*50000*1000//10000 = 10000.
    assert invoice["customer_id"] == 2
    assert invoice["total_cents"] == 110000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["quantity"], line["unit_cents"]) for line in lines] == [
        (2, 50000),
        (1, 10000),
    ]
    sublet = get_sublet(conn, 1)
    assert sublet["invoiced_months"] == 2
    assert sublet["invoiced_fee_cents"] == 10000
    last = invoice_sublet_months(conn, ACTOR, sublet_id=1, months=1, due_date="2027-05-01")
    assert last["total_cents"] == 55000
    with pytest.raises(StateError) as caught:
        invoice_sublet_months(conn, ACTOR, sublet_id=1, months=1, due_date="2027-06-01")
    assert caught.value.code == "sublet_months_exceeded"
    sublet = get_sublet(conn, 1)
    assert sublet["invoiced_months"] == 3
    assert sublet["invoiced_fee_cents"] == 15000


def test_invoice_fee_floored_and_zero_fee_has_no_line(
    conn: sqlite3.Connection,
) -> None:
    # 3 months x 33333 at 333bp: fee = 3*33333*333//10000 = 3329 (floored).
    _request(conn, monthly_cents=33333, marina_fee_basis_points=333)
    approve_sublet(conn, ACTOR, 1)
    invoice = invoice_sublet_months(conn, ACTOR, sublet_id=1, months=3, due_date="2027-04-01")
    assert invoice["total_cents"] == 99999 + 3329
    assert get_sublet(conn, 1)["invoiced_fee_cents"] == 3329

    _request(
        conn,
        starts_on="2027-07-01",
        ends_on="2027-09-01",
        monthly_cents=40000,
        marina_fee_basis_points=0,
    )
    approve_sublet(conn, ACTOR, 2)
    free = invoice_sublet_months(conn, ACTOR, sublet_id=2, months=2, due_date="2027-08-01")
    assert free["total_cents"] == 80000
    lines = free["lines"]
    assert isinstance(lines, list)
    assert len(lines) == 1
    assert get_sublet(conn, 2)["invoiced_fee_cents"] == 0


def test_partial_tail_month_not_billable(conn: sqlite3.Connection) -> None:
    # 2027-03-15..2027-06-01 is two whole months plus a partial tail.
    _request(conn, starts_on="2027-03-15", ends_on="2027-06-01")
    approve_sublet(conn, ACTOR, 1)
    activate_sublet(conn, ACTOR, 1)
    end_sublet(conn, ACTOR, 1)
    invoice = invoice_sublet_months(conn, ACTOR, sublet_id=1, months=2, due_date="2027-04-01")
    assert invoice["total_cents"] == 110000
    with pytest.raises(StateError) as caught:
        invoice_sublet_months(conn, ACTOR, sublet_id=1, months=1, due_date="2027-05-01")
    assert caught.value.code == "sublet_months_exceeded"


def test_list_and_report(conn: sqlite3.Connection) -> None:
    _request(conn)
    approve_sublet(conn, ACTOR, 1)
    activate_sublet(conn, ACTOR, 1)
    invoice_sublet_months(conn, ACTOR, sublet_id=1, months=1, due_date="2027-04-01")
    _request(conn, starts_on="2027-07-01", ends_on="2027-09-01", monthly_cents=40000)
    reject_sublet(conn, ACTOR, 2)

    assert [row["id"] for row in list_sublets(conn, contract_id=1)] == [1, 2]
    assert [row["id"] for row in list_sublets(conn, status="active")] == [1]
    with pytest.raises(ValidationError):
        list_sublets(conn, status="bogus")

    report = sublets_report(conn)
    assert report["by_status"] == {
        "pending": 0,
        "approved": 0,
        "active": 1,
        "ended": 0,
        "rejected": 1,
        "cancelled": 0,
    }
    active = report["active_sublets"]
    assert isinstance(active, list)
    assert [row["id"] for row in active] == [1]
    assert report["active_monthly_cents"] == 50000
    assert report["invoiced_months"] == 1
    assert report["invoiced_fee_cents"] == 5000
