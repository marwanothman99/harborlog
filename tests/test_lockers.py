import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError
from moorwise.lockers import (
    SCHEMA_SQL,
    add_months,
    cancel_rental,
    create_locker,
    end_rental,
    get_rental,
    invoice_rental_months,
    list_lockers,
    list_rentals,
    lockers_report,
    rent_locker,
    set_locker_status,
    whole_months,
)
from moorwise.registry import create_customer, set_customer_status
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


def _locker(conn: sqlite3.Connection, code: str = "L1") -> dict[str, object]:
    return create_locker(
        conn,
        ACTOR,
        code=code,
        kind="locker",
        size_label="1m x 1m",
        monthly_cents=4000,
    )


def test_add_months_and_whole_months() -> None:
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2027, 12, 15), 2) == date(2028, 2, 15)
    assert whole_months(date(2027, 1, 15), date(2027, 4, 15)) == 3
    assert whole_months(date(2027, 1, 15), date(2027, 4, 14)) == 2
    assert whole_months(date(2027, 1, 31), date(2027, 2, 28)) == 1
    assert whole_months(date(2027, 1, 15), date(2027, 2, 1)) == 0


def test_create_and_duplicate_code(conn: sqlite3.Connection) -> None:
    locker = _locker(conn)
    assert locker["status"] == "available"
    create_locker(
        conn,
        ACTOR,
        code="D1",
        kind="dinghy_rack",
        size_label="3m",
        monthly_cents=2500,
    )
    assert [row["code"] for row in list_lockers(conn, kind="dinghy_rack")] == ["D1"]
    with pytest.raises(ConflictError) as exc:
        _locker(conn)
    assert exc.value.code == "duplicate_locker_code"


def test_rent_overlap_adjacency_and_snapshot(conn: sqlite3.Connection) -> None:
    _locker(conn)
    rental = rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=1,
        starts_on="2027-01-15",
        ends_on="2027-04-15",
    )
    assert rental["monthly_cents"] == 4000
    assert rental["locker_code"] == "L1"
    assert rental["customer_name"] == "Ada Lovelace"
    with pytest.raises(ConflictError) as exc:
        rent_locker(
            conn,
            ACTOR,
            locker_id=1,
            customer_id=2,
            starts_on="2027-04-14",
            ends_on="2027-06-01",
        )
    assert exc.value.code == "locker_occupied"
    # Half-open: starting on the previous rental's end date is free.
    follow = rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=2,
        starts_on="2027-04-15",
        ends_on="2027-05-15",
    )
    assert follow["status"] == "active"
    assert [row["id"] for row in list_rentals(conn, locker_id=1)] == [1, 2]


def test_rent_gates(conn: sqlite3.Connection) -> None:
    _locker(conn)
    set_locker_status(conn, ACTOR, 1, "maintenance", today=date(2027, 1, 1))
    with pytest.raises(StateError) as exc:
        rent_locker(
            conn,
            ACTOR,
            locker_id=1,
            customer_id=1,
            starts_on="2027-02-01",
            ends_on="2027-03-01",
        )
    assert exc.value.code == "locker_not_available"
    set_locker_status(conn, ACTOR, 1, "available", today=date(2027, 1, 1))
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        rent_locker(
            conn,
            ACTOR,
            locker_id=1,
            customer_id=1,
            starts_on="2027-02-01",
            ends_on="2027-03-01",
        )
    assert exc.value.code == "customer_not_active"


def test_status_guard_and_transitions(conn: sqlite3.Connection) -> None:
    _locker(conn)
    rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=1,
        starts_on="2027-01-15",
        ends_on="2027-04-15",
    )
    with pytest.raises(StateError) as exc:
        set_locker_status(conn, ACTOR, 1, "closed", today=date(2027, 2, 1))
    assert exc.value.code == "locker_has_active_rentals"
    # A rental that has already ended by "today" does not block closing.
    closed = set_locker_status(conn, ACTOR, 1, "closed", today=date(2027, 4, 15))
    assert closed["status"] == "closed"
    ended = end_rental(conn, ACTOR, 1)
    assert ended["status"] == "ended"
    with pytest.raises(StateError) as exc:
        cancel_rental(conn, ACTOR, 1)
    assert exc.value.code == "invalid_rental_transition"


def test_invoice_rental_months_exact(conn: sqlite3.Connection) -> None:
    _locker(conn)
    rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=1,
        starts_on="2027-01-15",
        ends_on="2027-04-20",
    )
    # 3 whole months (to 2027-04-15); the trailing 5 days are not billable.
    first = invoice_rental_months(conn, ACTOR, rental_id=1, months=2, due_date="2027-02-01")
    assert first["total_cents"] == 8000
    assert get_rental(conn, 1)["invoiced_months"] == 2
    second = invoice_rental_months(conn, ACTOR, rental_id=1, months=1, due_date="2027-03-01")
    assert second["total_cents"] == 4000
    with pytest.raises(StateError) as exc:
        invoice_rental_months(conn, ACTOR, rental_id=1, months=1, due_date="2027-04-01")
    assert exc.value.code == "rental_months_exceeded"
    assert get_rental(conn, 1)["invoiced_months"] == 3


def test_invoice_cancelled_rental_refused(conn: sqlite3.Connection) -> None:
    _locker(conn)
    rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=1,
        starts_on="2027-01-01",
        ends_on="2027-03-01",
    )
    cancel_rental(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_rental_months(conn, ACTOR, rental_id=1, months=1, due_date="2027-02-01")
    assert exc.value.code == "rental_cancelled"
    # Cancelled rental frees the locker for the same window.
    again = rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=2,
        starts_on="2027-01-01",
        ends_on="2027-03-01",
    )
    assert again["status"] == "active"


def test_lockers_report(conn: sqlite3.Connection) -> None:
    _locker(conn)
    create_locker(
        conn,
        ACTOR,
        code="D1",
        kind="dinghy_rack",
        size_label="3m",
        monthly_cents=2500,
    )
    create_locker(
        conn,
        ACTOR,
        code="T1",
        kind="trailer_bay",
        size_label="6m",
        monthly_cents=9000,
    )
    rent_locker(
        conn,
        ACTOR,
        locker_id=1,
        customer_id=1,
        starts_on="2027-01-01",
        ends_on="2027-07-01",
    )
    rent_locker(
        conn,
        ACTOR,
        locker_id=3,
        customer_id=2,
        starts_on="2027-01-01",
        ends_on="2027-07-01",
    )
    report = lockers_report(conn, date(2027, 2, 1))
    assert report["active_rentals"] == 2
    assert report["monthly_recurring_cents"] == 13000
    by_kind = report["by_kind"]
    assert isinstance(by_kind, list)
    kinds = {str(row["kind"]): row for row in by_kind}
    assert kinds["locker"] == {
        "kind": "locker",
        "total": 1,
        "free": 0,
        "occupied": 1,
        "out_of_service": 0,
    }
    assert kinds["dinghy_rack"]["free"] == 1
    assert kinds["trailer_bay"]["occupied"] == 1
    # After both rentals end, nothing is occupied or recurring.
    later = lockers_report(conn, date(2027, 7, 1))
    assert later["active_rentals"] == 0
    assert later["monthly_recurring_cents"] == 0
