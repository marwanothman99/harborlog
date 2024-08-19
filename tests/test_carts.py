import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.carts import (
    SCHEMA_SQL,
    carts_report,
    checkout_cart,
    create_cart,
    get_cart,
    get_checkout,
    list_carts,
    list_checkouts,
    mark_lost,
    overdue_checkouts,
    return_cart,
    set_cart_status,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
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


def _cart(conn: sqlite3.Connection, code: str = "CART-1") -> dict[str, object]:
    return create_cart(conn, ACTOR, code=code)


def _checkout(
    conn: sqlite3.Connection,
    *,
    cart_id: int = 1,
    customer_id: int = 1,
    checked_out_at: str = "2027-03-01T09:00",
) -> dict[str, object]:
    return checkout_cart(
        conn,
        ACTOR,
        cart_id=cart_id,
        customer_id=customer_id,
        checked_out_at=checked_out_at,
    )


def test_cart_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    cart = _cart(conn)
    assert cart["status"] == "available"
    assert cart["code"] == "CART-1"
    assert get_cart(conn, 1)["code"] == "CART-1"
    _cart(conn, "CART-2")
    assert [c["code"] for c in list_carts(conn)] == ["CART-1", "CART-2"]
    assert list_carts(conn, status="in_use") == []
    with pytest.raises(ConflictError) as exc:
        _cart(conn)
    assert exc.value.code == "duplicate_cart_code"
    with pytest.raises(ValidationError) as exc:
        create_cart(conn, ACTOR, code="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(NotFoundError) as exc:
        get_cart(conn, 99)
    assert exc.value.code == "cart_not_found"
    with pytest.raises(ValidationError) as exc:
        list_carts(conn, status="missing")
    assert exc.value.code == "invalid_choice"


def test_checkout_moves_cart_in_use_and_back(conn: sqlite3.Connection) -> None:
    _cart(conn)
    checkout = _checkout(conn)
    assert checkout["status"] == "out"
    assert checkout["cart_code"] == "CART-1"
    assert checkout["customer_name"] == "Ada Lovelace"
    assert checkout["returned_at"] is None
    assert checkout["duration_minutes"] is None
    assert get_cart(conn, 1)["status"] == "in_use"
    assert [c["code"] for c in list_carts(conn, status="in_use")] == ["CART-1"]

    returned = return_cart(conn, ACTOR, 1, returned_at="2027-03-01T10:30")
    assert returned["status"] == "returned"
    assert returned["returned_at"] == "2027-03-01T10:30"
    assert returned["duration_minutes"] == 90
    assert get_cart(conn, 1)["status"] == "available"
    assert get_checkout(conn, 1)["duration_minutes"] == 90

    # The cart can go straight back out to someone else.
    again = _checkout(conn, customer_id=2, checked_out_at="2027-03-01T11:00")
    assert again["id"] == 2
    assert [row["id"] for row in list_checkouts(conn, status="out")] == [2]
    assert [row["id"] for row in list_checkouts(conn, customer_id=1)] == [1]
    assert [row["id"] for row in list_checkouts(conn, cart_id=1)] == [1, 2]


def test_checkout_requires_available_cart_and_active_customer(
    conn: sqlite3.Connection,
) -> None:
    _cart(conn)
    _cart(conn, "CART-2")
    set_cart_status(conn, ACTOR, 2, "maintenance")
    with pytest.raises(StateError) as exc:
        _checkout(conn, cart_id=2)
    assert exc.value.code == "cart_not_available"

    _checkout(conn)
    with pytest.raises(StateError) as exc:
        _checkout(conn, customer_id=2, checked_out_at="2027-03-01T09:30")
    assert exc.value.code == "cart_not_available"
    # The refused second checkout wrote nothing.
    assert len(list_checkouts(conn)) == 1

    return_cart(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _checkout(conn, customer_id=2, checked_out_at="2027-03-01T11:00")
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        _checkout(conn, cart_id=99)
    assert exc.value.code == "cart_not_found"
    with pytest.raises(ValidationError) as exc:
        _checkout(conn, checked_out_at="2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"


def test_manual_status_changes_refused_while_out(conn: sqlite3.Connection) -> None:
    _cart(conn)
    assert set_cart_status(conn, ACTOR, 1, "maintenance")["status"] == "maintenance"
    assert set_cart_status(conn, ACTOR, 1, "available")["status"] == "available"
    with pytest.raises(ValidationError) as exc:
        set_cart_status(conn, ACTOR, 1, "in_use")
    assert exc.value.code == "invalid_choice"

    _checkout(conn)
    for target in ("available", "maintenance", "retired"):
        with pytest.raises(StateError) as exc:
            set_cart_status(conn, ACTOR, 1, target)
        assert exc.value.code == "cart_in_use"
    assert get_cart(conn, 1)["status"] == "in_use"

    return_cart(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    assert set_cart_status(conn, ACTOR, 1, "retired")["status"] == "retired"
    with pytest.raises(StateError) as exc:
        _checkout(conn, checked_out_at="2027-03-01T11:00")
    assert exc.value.code == "cart_not_available"


def test_return_and_lost_transitions(conn: sqlite3.Connection) -> None:
    _cart(conn)
    _cart(conn, "CART-2")
    _checkout(conn)
    with pytest.raises(ValidationError) as exc:
        return_cart(conn, ACTOR, 1, returned_at="2027-03-01T08:59")
    assert exc.value.code == "returned_before_checkout"
    assert get_checkout(conn, 1)["status"] == "out"

    # Returning at the checkout minute is a zero-length loan, allowed.
    returned = return_cart(conn, ACTOR, 1, returned_at="2027-03-01T09:00")
    assert returned["duration_minutes"] == 0
    with pytest.raises(StateError) as exc:
        return_cart(conn, ACTOR, 1, returned_at="2027-03-01T12:00")
    assert exc.value.code == "invalid_checkout_transition"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 1)
    assert exc.value.code == "invalid_checkout_transition"

    _checkout(conn, cart_id=2, checked_out_at="2027-03-01T09:15")
    lost = mark_lost(conn, ACTOR, 2)
    assert lost["status"] == "lost"
    assert lost["returned_at"] is None
    assert lost["duration_minutes"] is None
    # A lost cart leaves the fleet.
    assert get_cart(conn, 2)["status"] == "retired"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 2)
    assert exc.value.code == "invalid_checkout_transition"
    with pytest.raises(StateError) as exc:
        return_cart(conn, ACTOR, 2, returned_at="2027-03-02T09:00")
    assert exc.value.code == "invalid_checkout_transition"
    with pytest.raises(NotFoundError) as exc:
        get_checkout(conn, 99)
    assert exc.value.code == "cart_checkout_not_found"


def test_overdue_after_four_hours_strictly(conn: sqlite3.Connection) -> None:
    _cart(conn)
    _cart(conn, "CART-2")
    _cart(conn, "CART-3")
    _checkout(conn, checked_out_at="2027-03-01T09:00")
    _checkout(conn, cart_id=2, customer_id=2, checked_out_at="2027-03-01T08:00")
    _checkout(conn, cart_id=3, checked_out_at="2027-03-01T12:00")

    # At 13:00 cart 1 is exactly four hours out: not overdue yet.
    overdue = overdue_checkouts(conn, datetime(2027, 3, 1, 13, 0))
    assert [row["id"] for row in overdue] == [2]
    assert overdue[0]["minutes_out"] == 300
    assert overdue[0]["overdue_by_minutes"] == 60

    overdue = overdue_checkouts(conn, datetime(2027, 3, 1, 13, 1))
    assert [row["id"] for row in overdue] == [2, 1]
    assert overdue[1]["minutes_out"] == 241
    assert overdue[1]["overdue_by_minutes"] == 1

    # Returned and lost checkouts never count as overdue.
    return_cart(conn, ACTOR, 2, returned_at="2027-03-01T13:30")
    mark_lost(conn, ACTOR, 1)
    assert overdue_checkouts(conn, datetime(2027, 3, 1, 20, 0)) == [
        row for row in overdue_checkouts(conn, datetime(2027, 3, 1, 20, 0)) if row["id"] == 3
    ]


def test_carts_report(conn: sqlite3.Connection) -> None:
    assert carts_report(conn, datetime(2027, 3, 1, 13, 0)) == {
        "as_of": "2027-03-01T13:00",
        "carts_by_status": {
            "available": 0,
            "in_use": 0,
            "maintenance": 0,
            "retired": 0,
        },
        "checkouts_by_status": {"out": 0, "returned": 0, "lost": 0},
        "total_carts": 0,
        "working_fleet": 0,
        "carts_in_use": 0,
        "utilisation_basis_points": None,
        "overdue_checkouts": 0,
    }

    for code in ("CART-1", "CART-2", "CART-3", "CART-4"):
        _cart(conn, code)
    set_cart_status(conn, ACTOR, 3, "maintenance")
    set_cart_status(conn, ACTOR, 4, "retired")
    _checkout(conn, checked_out_at="2027-03-01T08:00")
    _checkout(conn, cart_id=2, customer_id=2, checked_out_at="2027-03-01T12:00")
    return_cart(conn, ACTOR, 2, returned_at="2027-03-01T12:45")

    report = carts_report(conn, datetime(2027, 3, 1, 13, 0))
    assert report == {
        "as_of": "2027-03-01T13:00",
        "carts_by_status": {
            "available": 1,
            "in_use": 1,
            "maintenance": 1,
            "retired": 1,
        },
        "checkouts_by_status": {"out": 1, "returned": 1, "lost": 0},
        "total_carts": 4,
        "working_fleet": 3,
        "carts_in_use": 1,
        # 1 of 3 working carts out, floored.
        "utilisation_basis_points": 3333,
        "overdue_checkouts": 1,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _cart(conn)
    _checkout(conn)
    return_cart(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    _checkout(conn, checked_out_at="2027-03-01T11:00")
    mark_lost(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity IN ('cart', 'cart_checkout') ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("create", "cart", 1),
        ("checkout", "cart_checkout", 1),
        ("return", "cart_checkout", 1),
        ("checkout", "cart_checkout", 2),
        ("lost", "cart_checkout", 2),
    ]
