import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.rentals import (
    SCHEMA_SQL,
    book_rental,
    cancel_rental,
    checkout_rental,
    create_equipment,
    get_equipment,
    get_rental,
    invoice_rental,
    list_equipment,
    list_rentals,
    overdue_rentals,
    rentals_report,
    return_deposit,
    return_rental,
    set_equipment_status,
)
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


def _equipment(
    conn: sqlite3.Connection,
    code: str = "PW1",
    *,
    kind: str = "pressure washer",
    daily_cents: int = 2500,
    deposit_cents: int = 10000,
) -> dict[str, object]:
    return create_equipment(
        conn,
        ACTOR,
        code=code,
        name=f"Washer {code}",
        kind=kind,
        daily_cents=daily_cents,
        deposit_cents=deposit_cents,
    )


def _rental(
    conn: sqlite3.Connection,
    *,
    equipment_id: int = 1,
    customer_id: int = 1,
    starts_on: str = "2027-01-01",
    ends_on: str = "2027-01-11",
) -> dict[str, object]:
    return book_rental(
        conn,
        ACTOR,
        equipment_id=equipment_id,
        customer_id=customer_id,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def test_equipment_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    equipment = _equipment(conn)
    assert equipment["status"] == "available"
    assert equipment["daily_cents"] == 2500
    assert equipment["deposit_cents"] == 10000
    assert get_equipment(conn, 1)["code"] == "PW1"
    _equipment(conn, "SC1", kind="scaffold")
    assert [e["code"] for e in list_equipment(conn)] == ["PW1", "SC1"]
    assert [e["code"] for e in list_equipment(conn, status="available")] == [
        "PW1",
        "SC1",
    ]
    assert [e["code"] for e in list_equipment(conn, kind="scaffold")] == ["SC1"]
    assert list_equipment(conn, status="retired") == []
    with pytest.raises(ConflictError) as exc:
        _equipment(conn)
    assert exc.value.code == "duplicate_equipment_code"
    with pytest.raises(ValidationError):
        _equipment(conn, "X1", daily_cents=-1)
    with pytest.raises(ValidationError):
        create_equipment(
            conn,
            ACTOR,
            code="X2",
            name="Kit",
            kind="tool",
            daily_cents=True,
        )
    with pytest.raises(ValidationError):
        _equipment(conn, "bad code!")
    with pytest.raises(NotFoundError) as exc:
        get_equipment(conn, 99)
    assert exc.value.code == "equipment_not_found"


def test_equipment_status_guard(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    with pytest.raises(StateError) as exc:
        set_equipment_status(conn, ACTOR, 1, "maintenance", today=date(2027, 1, 5))
    assert exc.value.code == "equipment_has_active_rentals"
    # A rental ending today does not block (half-open window).
    moved = set_equipment_status(conn, ACTOR, 1, "maintenance", today=date(2027, 1, 11))
    assert moved["status"] == "maintenance"
    assert set_equipment_status(conn, ACTOR, 1, "available")["status"] == "available"
    with pytest.raises(ValidationError):
        set_equipment_status(conn, ACTOR, 1, "broken")
    with pytest.raises(NotFoundError):
        set_equipment_status(conn, ACTOR, 99, "retired")


def test_booking_snapshots_and_overlap(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    rental = _rental(conn)
    assert rental["status"] == "booked"
    assert rental["daily_cents"] == 2500
    assert rental["deposit_cents"] == 10000
    assert rental["days"] == 10
    assert rental["amount_cents"] == 25000
    assert rental["deposit_outstanding_cents"] == 10000
    assert rental["deposit_forfeited_cents"] is None
    assert rental["equipment_code"] == "PW1"
    assert rental["customer_name"] == "Ada Lovelace"
    with pytest.raises(ConflictError) as exc:
        _rental(conn, customer_id=2, starts_on="2027-01-10", ends_on="2027-01-20")
    assert exc.value.code == "equipment_occupied"
    # Adjacency is allowed: starting the day the first rental ends.
    adjacent = _rental(conn, customer_id=2, starts_on="2027-01-11", ends_on="2027-01-13")
    assert adjacent["days"] == 2
    # Cancelling frees the window.
    cancel_rental(conn, ACTOR, 2)
    assert get_rental(conn, 2)["deposit_outstanding_cents"] == 0
    rebooked = _rental(conn, customer_id=2, starts_on="2027-01-11", ends_on="2027-01-13")
    assert rebooked["id"] == 3
    # A returned rental frees its window too.
    checkout_rental(conn, ACTOR, 1)
    with pytest.raises(ConflictError):
        _rental(conn, customer_id=2, starts_on="2027-01-05", ends_on="2027-01-06")
    return_rental(conn, ACTOR, 1)
    early = _rental(conn, customer_id=2, starts_on="2027-01-05", ends_on="2027-01-06")
    assert early["status"] == "booked"
    assert [r["id"] for r in list_rentals(conn, customer_id=2)] == [4, 2, 3]
    assert [r["id"] for r in list_rentals(conn, status="returned")] == [1]
    assert [r["id"] for r in list_rentals(conn, equipment_id=1)] == [1, 4, 2, 3]


def test_booking_gates(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    set_equipment_status(conn, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        _rental(conn)
    assert exc.value.code == "equipment_not_available"
    set_equipment_status(conn, ACTOR, 1, "available")
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _rental(conn, customer_id=2)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(ValidationError) as exc:
        _rental(conn, starts_on="2027-01-11", ends_on="2027-01-11")
    assert exc.value.code == "invalid_interval"
    with pytest.raises(NotFoundError):
        _rental(conn, equipment_id=99)
    with pytest.raises(NotFoundError):
        _rental(conn, customer_id=99)
    with pytest.raises(NotFoundError) as exc:
        get_rental(conn, 99)
    assert exc.value.code == "rental_not_found"


def test_lifecycle_transitions(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    with pytest.raises(StateError) as exc:
        return_rental(conn, ACTOR, 1)
    assert exc.value.code == "invalid_rental_transition"
    assert checkout_rental(conn, ACTOR, 1)["status"] == "out"
    with pytest.raises(StateError):
        checkout_rental(conn, ACTOR, 1)
    with pytest.raises(StateError):
        cancel_rental(conn, ACTOR, 1)
    assert return_rental(conn, ACTOR, 1)["status"] == "returned"
    with pytest.raises(StateError):
        return_rental(conn, ACTOR, 1)
    with pytest.raises(StateError):
        cancel_rental(conn, ACTOR, 1)
    _rental(conn, starts_on="2027-02-01", ends_on="2027-02-03")
    assert cancel_rental(conn, ACTOR, 2)["status"] == "cancelled"
    with pytest.raises(StateError):
        checkout_rental(conn, ACTOR, 2)


def test_invoice_returned_once_exact(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    with pytest.raises(StateError) as exc:
        invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-20")
    assert exc.value.code == "rental_not_returned"
    checkout_rental(conn, ACTOR, 1)
    with pytest.raises(StateError):
        invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-20")
    return_rental(conn, ACTOR, 1)
    invoice = invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-20")
    assert invoice["total_cents"] == 25000  # 10 days x 2500
    assert invoice["status"] == "draft"
    assert get_rental(conn, 1)["invoiced_invoice_id"] == invoice["id"]
    with pytest.raises(StateError) as exc:
        invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-21")
    assert exc.value.code == "rental_already_invoiced"


def test_invoice_free_rental_refused(conn: sqlite3.Connection) -> None:
    _equipment(conn, daily_cents=0, deposit_cents=0)
    _rental(conn)
    checkout_rental(conn, ACTOR, 1)
    return_rental(conn, ACTOR, 1, deposit_returned_cents=0)
    with pytest.raises(StateError) as exc:
        invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-20")
    assert exc.value.code == "no_rental_charge"


def test_deposit_settled_at_return(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    checkout_rental(conn, ACTOR, 1)
    with pytest.raises(ConflictError) as exc:
        return_rental(conn, ACTOR, 1, deposit_returned_cents=10001)
    assert exc.value.code == "deposit_return_exceeds_deposit"
    # The refused return leaves the rental untouched.
    assert get_rental(conn, 1)["status"] == "out"
    assert get_rental(conn, 1)["deposit_returned_cents"] is None
    returned = return_rental(conn, ACTOR, 1, deposit_returned_cents=8000)
    assert returned["deposit_returned_cents"] == 8000
    assert returned["deposit_outstanding_cents"] == 0
    assert returned["deposit_forfeited_cents"] == 2000
    with pytest.raises(StateError) as exc:
        return_deposit(conn, ACTOR, 1, 2000)
    assert exc.value.code == "deposit_already_returned"


def test_deposit_settled_after_return(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    with pytest.raises(StateError) as exc:
        return_deposit(conn, ACTOR, 1, 10000)
    assert exc.value.code == "rental_not_returned"
    checkout_rental(conn, ACTOR, 1)
    return_rental(conn, ACTOR, 1)
    assert get_rental(conn, 1)["deposit_outstanding_cents"] == 10000
    with pytest.raises(ValidationError):
        return_deposit(conn, ACTOR, 1, -1)
    with pytest.raises(ConflictError) as exc:
        return_deposit(conn, ACTOR, 1, 10001)
    assert exc.value.code == "deposit_return_exceeds_deposit"
    settled = return_deposit(conn, ACTOR, 1, 10000)
    assert settled["deposit_forfeited_cents"] == 0
    assert settled["deposit_outstanding_cents"] == 0


def test_overdue_rentals_boundary(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    checkout_rental(conn, ACTOR, 1)
    # Due back on the end date itself; overdue only after it.
    assert overdue_rentals(conn, date(2027, 1, 11)) == []
    overdue = overdue_rentals(conn, date(2027, 1, 16))
    assert [r["id"] for r in overdue] == [1]
    assert overdue[0]["days_overdue"] == 5
    assert overdue[0]["equipment_code"] == "PW1"
    return_rental(conn, ACTOR, 1)
    assert overdue_rentals(conn, date(2027, 1, 16)) == []


def test_report_exact(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _equipment(conn, "SC1", kind="scaffold", daily_cents=4000, deposit_cents=20000)
    _equipment(conn, "OLD1", kind="trailer", daily_cents=1000, deposit_cents=5000)
    set_equipment_status(conn, ACTOR, 3, "retired")
    _rental(conn)
    checkout_rental(conn, ACTOR, 1)
    return_rental(conn, ACTOR, 1, deposit_returned_cents=8000)
    invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-20")
    _rental(
        conn,
        equipment_id=2,
        customer_id=2,
        starts_on="2027-01-05",
        ends_on="2027-01-15",
    )
    checkout_rental(conn, ACTOR, 2)
    _rental(conn, customer_id=2, starts_on="2027-01-11", ends_on="2027-01-13")
    cancel_rental(conn, ACTOR, 3)
    report = rentals_report(conn, date(2027, 1, 12))
    assert report == {
        "as_of": "2027-01-12",
        "equipment_by_status": {"available": 2, "maintenance": 0, "retired": 1},
        "rentals_by_status": {
            "booked": 0,
            "out": 1,
            "returned": 1,
            "cancelled": 1,
        },
        "rentable_equipment": 2,
        "equipment_in_use_today": 1,
        "utilisation_basis_points": 5000,
        "overdue_rentals": 0,
        "deposits_held_cents": 20000,
        "deposits_forfeited_cents": 2000,
        "deposits_returned_cents": 8000,
        "invoiced_rentals": 1,
        "invoiced_revenue_cents": 25000,
    }
    assert rentals_report(conn, date(2027, 1, 16))["overdue_rentals"] == 1


def test_report_empty(conn: sqlite3.Connection) -> None:
    report = rentals_report(conn, date(2027, 1, 12))
    assert report["utilisation_basis_points"] is None
    assert report["rentable_equipment"] == 0
    assert report["equipment_in_use_today"] == 0
    assert report["deposits_held_cents"] == 0
    assert report["invoiced_revenue_cents"] == 0
    assert report["rentals_by_status"] == {
        "booked": 0,
        "out": 0,
        "returned": 0,
        "cancelled": 0,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _equipment(conn)
    _rental(conn)
    checkout_rental(conn, ACTOR, 1)
    return_rental(conn, ACTOR, 1)
    return_deposit(conn, ACTOR, 1, 9000)
    invoice_rental(conn, ACTOR, rental_id=1, due_date="2027-01-20")
    rows = conn.execute(
        "SELECT action, entity, entity_id, actor FROM audit_log "
        "WHERE entity LIKE 'equipment%' ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("create", "equipment", 1),
        ("book", "equipment_rental", 1),
        ("checkout", "equipment_rental", 1),
        ("return", "equipment_rental", 1),
        ("deposit_return", "equipment_rental", 1),
        ("invoice", "equipment_rental", 1),
    ]
    assert {row[3] for row in rows} == {ACTOR}
