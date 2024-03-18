import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from moorwise.tenders import (
    SCHEMA_SQL,
    assign_tender,
    cancel_assignment,
    create_spot,
    end_assignment,
    get_assignment,
    invoice_assignment_months,
    list_assignments,
    list_spots,
    set_spot_status,
    tenders_report,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def _spot(
    conn: sqlite3.Connection, code: str = "T1", monthly_cents: int = 3000
) -> dict[str, object]:
    return create_spot(conn, ACTOR, code=code, max_length_cm=400, monthly_cents=monthly_cents)


def _assign(
    conn: sqlite3.Connection,
    *,
    spot_id: int = 1,
    customer_id: int = 1,
    length_cm: int = 320,
    starts_on: str = "2027-01-01",
    ends_on: str = "2027-04-01",
) -> dict[str, object]:
    return assign_tender(
        conn,
        ACTOR,
        spot_id=spot_id,
        customer_id=customer_id,
        tender_name="Dinghy",
        length_cm=length_cm,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def test_create_spot_and_duplicate_code(conn: sqlite3.Connection) -> None:
    spot = _spot(conn)
    assert spot["status"] == "available"
    assert spot["max_length_cm"] == 400
    _spot(conn, code="T2", monthly_cents=4500)
    assert [row["code"] for row in list_spots(conn)] == ["T1", "T2"]
    with pytest.raises(ConflictError) as exc:
        _spot(conn)
    assert exc.value.code == "duplicate_tender_spot_code"


def test_assign_length_fit_boundary(conn: sqlite3.Connection) -> None:
    _spot(conn)
    exact = _assign(conn, length_cm=400)
    assert exact["monthly_cents"] == 3000
    assert exact["spot_code"] == "T1"
    assert exact["customer_name"] == "Ada Lovelace"
    _spot(conn, code="T2")
    with pytest.raises(ValidationError) as exc:
        _assign(conn, spot_id=2, length_cm=401)
    assert exc.value.code == "tender_too_long"


def test_assign_overlap_adjacency_and_cancel_frees(conn: sqlite3.Connection) -> None:
    _spot(conn)
    _assign(conn)
    with pytest.raises(ConflictError) as exc:
        _assign(conn, customer_id=2, starts_on="2027-03-31", ends_on="2027-06-01")
    assert exc.value.code == "tender_spot_occupied"
    adjacent = _assign(conn, customer_id=2, starts_on="2027-04-01", ends_on="2027-07-01")
    assert adjacent["status"] == "active"
    cancel_assignment(conn, ACTOR, 1)
    freed = _assign(conn, customer_id=2, starts_on="2027-02-01", ends_on="2027-03-01")
    assert freed["status"] == "active"
    assert [row["id"] for row in list_assignments(conn, customer_id=2)] == [3, 2]


def test_customer_limit_two_overlapping(conn: sqlite3.Connection) -> None:
    for code in ("T1", "T2", "T3"):
        _spot(conn, code=code)
    _assign(conn, spot_id=1)
    _assign(conn, spot_id=2)
    with pytest.raises(ConflictError) as exc:
        _assign(conn, spot_id=3)
    assert exc.value.code == "customer_tender_limit"
    # A non-overlapping third assignment is fine, as is another customer.
    later = _assign(conn, spot_id=3, starts_on="2027-04-01", ends_on="2027-07-01")
    assert later["status"] == "active"
    other = _assign(conn, spot_id=3, customer_id=2)
    assert other["customer_id"] == 2
    # Ending one frees a slot in the original window.
    end_assignment(conn, ACTOR, 1)
    _spot(conn, code="T4")
    assert _assign(conn, spot_id=4)["status"] == "active"


def test_assign_guards(conn: sqlite3.Connection) -> None:
    _spot(conn)
    set_spot_status(conn, ACTOR, 1, "maintenance", today=date(2027, 1, 1))
    with pytest.raises(StateError) as exc:
        _assign(conn)
    assert exc.value.code == "tender_spot_not_available"
    set_spot_status(conn, ACTOR, 1, "available", today=date(2027, 1, 1))
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        _assign(conn)
    assert exc.value.code == "customer_not_active"


def test_set_spot_status_guard(conn: sqlite3.Connection) -> None:
    _spot(conn)
    _assign(conn)
    with pytest.raises(StateError) as exc:
        set_spot_status(conn, ACTOR, 1, "closed", today=date(2027, 2, 1))
    assert exc.value.code == "tender_spot_has_active_assignments"
    # An assignment ending exactly today no longer blocks.
    closed = set_spot_status(conn, ACTOR, 1, "closed", today=date(2027, 4, 1))
    assert closed["status"] == "closed"


def test_invoice_whole_months(conn: sqlite3.Connection) -> None:
    _spot(conn)
    _assign(conn, ends_on="2027-04-15")  # 3 whole months, partial tail
    first = invoice_assignment_months(conn, ACTOR, assignment_id=1, months=2, due_date="2027-02-01")
    assert first["total_cents"] == 6000
    assert get_assignment(conn, 1)["invoiced_months"] == 2
    second = invoice_assignment_months(
        conn, ACTOR, assignment_id=1, months=1, due_date="2027-03-01"
    )
    assert second["total_cents"] == 3000
    with pytest.raises(StateError) as exc:
        invoice_assignment_months(conn, ACTOR, assignment_id=1, months=1, due_date="2027-04-01")
    assert exc.value.code == "assignment_months_exceeded"
    # Ended assignments can still be billed; cancelled cannot.
    _spot(conn, code="T2")
    _assign(conn, spot_id=2, customer_id=2)
    cancel_assignment(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_assignment_months(conn, ACTOR, assignment_id=2, months=1, due_date="2027-02-01")
    assert exc.value.code == "assignment_cancelled"


def test_transitions(conn: sqlite3.Connection) -> None:
    _spot(conn)
    _assign(conn)
    assert end_assignment(conn, ACTOR, 1)["status"] == "ended"
    with pytest.raises(StateError) as exc:
        cancel_assignment(conn, ACTOR, 1)
    assert exc.value.code == "invalid_assignment_transition"


def test_report_occupancy_and_mrr(conn: sqlite3.Connection) -> None:
    _spot(conn, code="T1", monthly_cents=3000)
    _spot(conn, code="T2", monthly_cents=4500)
    _spot(conn, code="T3", monthly_cents=6000)
    _assign(conn, spot_id=1)
    _assign(conn, spot_id=2, customer_id=2)
    set_spot_status(conn, ACTOR, 3, "maintenance", today=date(2027, 2, 1))
    report = tenders_report(conn, date(2027, 2, 1))
    assert report == {
        "as_of": "2027-02-01",
        "total_spots": 3,
        "free_spots": 0,
        "occupied_spots": 2,
        "out_of_service_spots": 1,
        "active_assignments": 2,
        "monthly_recurring_cents": 7500,
    }
    after = tenders_report(conn, date(2027, 4, 1))
    assert after["occupied_spots"] == 0
    assert after["free_spots"] == 2
    assert after["monthly_recurring_cents"] == 0


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _spot(conn)
    _assign(conn)
    invoice_assignment_months(conn, ACTOR, assignment_id=1, months=1, due_date="2027-02-01")
    end_assignment(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, entity FROM audit_log WHERE entity LIKE 'tender%' ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["entity"]) for row in rows] == [
        ("create", "tender_spot"),
        ("assign", "tender_assignment"),
        ("invoice", "tender_assignment"),
        ("ended", "tender_assignment"),
    ]
