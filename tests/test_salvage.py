import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.salvage import (
    SCHEMA_SQL,
    case_award,
    close_case,
    get_case,
    invoice_case,
    list_cases,
    open_case,
    salvage_report,
    settle_case,
)
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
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
    create_vessel(
        connection,
        ACTOR,
        customer_id=2,
        name="Compiler",
        registration="REG-2",
        length_cm=900,
        beam_cm=320,
        draft_cm=160,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def _open(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 1,
    customer_id: int = 1,
    incident_on: str = "2027-03-01",
    description: str = "Grounded on the north shoal, refloated at high water",
    vessel_value_cents: int = 4_800_001,
    award_bp: int = 1500,
) -> dict[str, object]:
    return open_case(
        conn,
        ACTOR,
        vessel_id=vessel_id,
        customer_id=customer_id,
        incident_on=incident_on,
        description=description,
        vessel_value_cents=vessel_value_cents,
        award_bp=award_bp,
    )


def test_award_is_value_times_rate_floored(conn: sqlite3.Connection) -> None:
    case = _open(conn)
    assert case["status"] == "open"
    assert case["settled_cents"] is None
    assert case["invoice_id"] is None
    assert case["vessel_name"] == "Analytical"
    assert case["customer_name"] == "Ada Lovelace"
    # 4,800,001 * 1500 // 10000 = 720,000 (720,000.15 floored).
    assert case["award_cents"] == 720000
    assert case_award(conn, 1) == {
        "case_id": 1,
        "vessel_value_cents": 4800001,
        "award_bp": 1500,
        "award_cents": 720000,
    }
    assert get_case(conn, 1)["award_cents"] == 720000
    with pytest.raises(NotFoundError) as exc:
        get_case(conn, 99)
    assert exc.value.code == "salvage_case_not_found"


def test_open_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _open(conn, award_bp=10001)
    assert exc.value.code == "award_bp_out_of_range"
    with pytest.raises(ValidationError) as exc:
        _open(conn, award_bp=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        _open(conn, award_bp=True)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        _open(conn, vessel_value_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        _open(conn, incident_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        _open(conn, description="  ")
    assert exc.value.code == "blank_field"
    # Boundary rates are legitimate: no award, and the full value.
    assert _open(conn, award_bp=0)["award_cents"] == 0
    settle_case(conn, ACTOR, 1, settled_cents=0)
    close_case(conn, ACTOR, 1)
    assert _open(conn, award_bp=10000)["award_cents"] == 4800001
    assert len(list_cases(conn)) == 2


def test_open_cross_entity_rules(conn: sqlite3.Connection) -> None:
    # Vessel 2 belongs to customer 2, not customer 1.
    with pytest.raises(StateError) as exc:
        _open(conn, vessel_id=2, customer_id=1)
    assert exc.value.code == "vessel_customer_mismatch"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _open(conn, vessel_id=2, customer_id=2)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        _open(conn, vessel_id=99)
    assert exc.value.code == "vessel_not_found"
    assert list_cases(conn) == []


def test_one_open_case_per_vessel(conn: sqlite3.Connection) -> None:
    _open(conn)
    with pytest.raises(ConflictError) as exc:
        _open(conn, incident_on="2027-03-02")
    assert exc.value.code == "salvage_case_already_open"
    # A different vessel may have its own open case meanwhile.
    _open(conn, vessel_id=2, customer_id=2)
    # Settling frees the vessel for a later incident.
    settle_case(conn, ACTOR, 1)
    assert _open(conn, incident_on="2027-05-01")["status"] == "open"
    assert [c["id"] for c in list_cases(conn, status="open")] == [2, 3]


def test_settle_defaults_to_award_and_caps_at_value(conn: sqlite3.Connection) -> None:
    _open(conn)
    with pytest.raises(ValidationError) as exc:
        settle_case(conn, ACTOR, 1, settled_cents=-1)
    assert exc.value.code == "negative_value"
    # One cent over the salved value is refused; the value itself is not.
    with pytest.raises(StateError) as exc:
        settle_case(conn, ACTOR, 1, settled_cents=4800002)
    assert exc.value.code == "settlement_exceeds_value"
    assert get_case(conn, 1)["status"] == "open"
    settled = settle_case(conn, ACTOR, 1)
    assert settled["status"] == "settled"
    assert settled["settled_cents"] == 720000
    with pytest.raises(StateError) as exc:
        settle_case(conn, ACTOR, 1)
    assert exc.value.code == "invalid_salvage_transition"
    # A negotiated amount below the award is recorded as agreed.
    _open(conn, vessel_id=2, customer_id=2, vessel_value_cents=100000, award_bp=2000)
    assert settle_case(conn, ACTOR, 2, settled_cents=15000)["settled_cents"] == 15000
    _open(conn, incident_on="2027-06-01", vessel_value_cents=100000, award_bp=2000)
    assert settle_case(conn, ACTOR, 3, settled_cents=100000)["settled_cents"] == 100000


def test_close_rules(conn: sqlite3.Connection) -> None:
    # An open case may be abandoned.
    _open(conn)
    assert close_case(conn, ACTOR, 1)["status"] == "closed"
    with pytest.raises(StateError) as exc:
        close_case(conn, ACTOR, 1)
    assert exc.value.code == "invalid_salvage_transition"
    # A settled case with money outstanding must be invoiced first.
    _open(conn, incident_on="2027-04-01")
    settle_case(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        close_case(conn, ACTOR, 2)
    assert exc.value.code == "salvage_case_not_invoiced"
    invoice_case(conn, ACTOR, 2, due_date="2027-04-15")
    assert close_case(conn, ACTOR, 2)["status"] == "closed"
    # A zero settlement has nothing to bill and closes directly.
    _open(conn, vessel_id=2, customer_id=2, award_bp=0)
    settle_case(conn, ACTOR, 3)
    assert close_case(conn, ACTOR, 3)["status"] == "closed"


def test_invoice_settled_case_once_at_settled_amount(conn: sqlite3.Connection) -> None:
    _open(conn)
    with pytest.raises(StateError) as exc:
        invoice_case(conn, ACTOR, 1, due_date="2027-03-15")
    assert exc.value.code == "salvage_case_not_settled"
    settle_case(conn, ACTOR, 1, settled_cents=700000)
    invoice = invoice_case(conn, ACTOR, 1, due_date="2027-03-15")
    assert invoice["customer_id"] == 1
    assert invoice["status"] == "draft"
    lines = conn.execute(
        "SELECT description, quantity, unit_cents FROM invoice_lines WHERE invoice_id = ?",
        (invoice["id"],),
    ).fetchall()
    assert [(row[1], row[2]) for row in lines] == [(1, 700000)]
    assert lines[0][0] == "Salvage award Analytical (REG-1) incident 2027-03-01"
    assert get_case(conn, 1)["invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_case(conn, ACTOR, 1, due_date="2027-03-15")
    assert exc.value.code == "salvage_case_already_invoiced"


def test_zero_settlement_has_nothing_to_invoice(conn: sqlite3.Connection) -> None:
    _open(conn, award_bp=0)
    settle_case(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_case(conn, ACTOR, 1, due_date="2027-03-15")
    assert exc.value.code == "no_salvage_charge"
    assert get_case(conn, 1)["invoice_id"] is None


def test_list_cases_filters(conn: sqlite3.Connection) -> None:
    _open(conn, incident_on="2027-03-02")
    _open(
        conn,
        vessel_id=2,
        customer_id=2,
        incident_on="2027-03-01",
        vessel_value_cents=100000,
        award_bp=2000,
    )
    # Ordered by incident date, then id.
    assert [c["id"] for c in list_cases(conn)] == [2, 1]
    assert [c["award_cents"] for c in list_cases(conn)] == [20000, 720000]
    assert [c["id"] for c in list_cases(conn, customer_id=2)] == [2]
    assert [c["id"] for c in list_cases(conn, vessel_id=1)] == [1]
    assert [c["id"] for c in list_cases(conn, limit=1)] == [2]
    with pytest.raises(ValidationError) as exc:
        list_cases(conn, status="missing")
    assert exc.value.code == "invalid_choice"


def test_salvage_report_exact(conn: sqlite3.Connection) -> None:
    assert salvage_report(conn) == {
        "by_status": {"open": 0, "settled": 0, "closed": 0},
        "open_award_cents": 0,
        "settled_cents": 0,
        "uninvoiced_settled_cases": 0,
        "uninvoiced_settled_cents": 0,
        "invoiced_cases": 0,
        "invoiced_revenue_cents": 0,
    }
    # Settled at the award and invoiced: 720,000.
    _open(conn)
    settle_case(conn, ACTOR, 1)
    invoice_case(conn, ACTOR, 1, due_date="2027-03-15")
    close_case(conn, ACTOR, 1)
    # Settled below award, not yet invoiced: 15,000 of a 20,000 award.
    _open(conn, vessel_id=2, customer_id=2, vessel_value_cents=100000, award_bp=2000)
    settle_case(conn, ACTOR, 2, settled_cents=15000)
    # Still open: award 100,001 * 3333 // 10000 = 33,330 (floored).
    _open(conn, incident_on="2027-05-01", vessel_value_cents=100001, award_bp=3333)
    # Abandoned while open: counts only in by_status.
    _open(conn, vessel_id=2, customer_id=2, incident_on="2027-05-02")
    close_case(conn, ACTOR, 4)
    assert salvage_report(conn) == {
        "by_status": {"open": 1, "settled": 1, "closed": 2},
        "open_award_cents": 33330,
        "settled_cents": 720000 + 15000,
        "uninvoiced_settled_cases": 1,
        "uninvoiced_settled_cents": 15000,
        "invoiced_cases": 1,
        "invoiced_revenue_cents": 720000,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _open(conn)
    settle_case(conn, ACTOR, 1, settled_cents=700000)
    invoice_case(conn, ACTOR, 1, due_date="2027-03-15")
    close_case(conn, ACTOR, 1)
    _open(conn, vessel_id=2, customer_id=2, vessel_value_cents=100000, award_bp=2000)
    close_case(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'salvage_case' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (
            ACTOR,
            "open",
            "salvage_case",
            1,
            "Analytical incident 2027-03-01, value 4800001 cents " "at 1500bp, award 720000 cents",
        ),
        (ACTOR, "settle", "salvage_case", 1, "settled 700000 cents, award 720000 cents"),
        (ACTOR, "invoice", "salvage_case", 1, "invoice 1 for 700000 cents"),
        (ACTOR, "close", "salvage_case", 1, "closed"),
        (
            ACTOR,
            "open",
            "salvage_case",
            2,
            "Compiler incident 2027-03-01, value 100000 cents " "at 2000bp, award 20000 cents",
        ),
        (ACTOR, "close", "salvage_case", 2, "closed"),
    ]
