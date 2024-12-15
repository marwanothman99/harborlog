import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.dinghies import (
    SCHEMA_SQL,
    book_hire,
    cancel_hire,
    create_dinghy,
    dinghies_report,
    get_dinghy,
    get_hire,
    list_dinghies,
    list_hires,
    overdue_hires,
    pickup_hire,
    return_hire,
    set_dinghy_status,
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


def _dinghy(
    conn: sqlite3.Connection, code: str = "DING-1", daily_cents: int = 2500
) -> dict[str, object]:
    return create_dinghy(conn, ACTOR, code=code, seats=4, daily_cents=daily_cents)


def _hire(
    conn: sqlite3.Connection,
    *,
    dinghy_id: int = 1,
    customer_id: int = 1,
    starts_on: str = "2027-03-01",
    ends_on: str = "2027-03-04",
) -> dict[str, object]:
    return book_hire(
        conn,
        ACTOR,
        dinghy_id=dinghy_id,
        customer_id=customer_id,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def test_dinghy_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    dinghy = _dinghy(conn)
    assert dinghy["status"] == "available"
    assert dinghy["seats"] == 4
    assert get_dinghy(conn, 1)["code"] == "DING-1"
    _dinghy(conn, "DING-2")
    assert [row["code"] for row in list_dinghies(conn)] == ["DING-1", "DING-2"]
    assert [row["code"] for row in list_dinghies(conn, status="available")] == [
        "DING-1",
        "DING-2",
    ]
    with pytest.raises(ConflictError) as exc:
        _dinghy(conn)
    assert exc.value.code == "duplicate_dinghy_code"
    with pytest.raises(ValidationError) as exc:
        create_dinghy(conn, ACTOR, code="DING-3", seats=0, daily_cents=2500)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        create_dinghy(conn, ACTOR, code="DING-3", seats=True, daily_cents=2500)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        create_dinghy(conn, ACTOR, code="DING-3", seats=4, daily_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(NotFoundError) as exc:
        get_dinghy(conn, 99)
    assert exc.value.code == "dinghy_not_found"


def test_booking_snapshots_charge_and_refuses_overlap(conn: sqlite3.Connection) -> None:
    _dinghy(conn)
    hire = _hire(conn)
    # 3 days at 2500/day, snapshotted at booking.
    assert hire["days"] == 3
    assert hire["charge_cents"] == 7500
    assert hire["status"] == "booked"
    assert hire["dinghy_code"] == "DING-1"
    assert hire["customer_name"] == "Ada Lovelace"
    # Adjacent window starting the day the first ends never clashes.
    adjacent = _hire(conn, customer_id=2, starts_on="2027-03-04", ends_on="2027-03-05")
    assert adjacent["charge_cents"] == 2500
    with pytest.raises(ConflictError) as exc:
        _hire(conn, starts_on="2027-03-03", ends_on="2027-03-06")
    assert exc.value.code == "dinghy_occupied"
    # A cancelled hire frees its window for rebooking.
    cancel_hire(conn, ACTOR, 2)
    rebooked = _hire(conn, customer_id=2, starts_on="2027-03-04", ends_on="2027-03-06")
    assert rebooked["charge_cents"] == 5000
    assert [row["id"] for row in list_hires(conn, status="booked")] == [1, 3]
    assert [row["id"] for row in list_hires(conn, customer_id=2)] == [2, 3]
    with pytest.raises(ValidationError) as exc:
        _hire(conn, starts_on="2027-04-01", ends_on="2027-04-01")
    assert exc.value.code == "invalid_interval"


def test_booking_refuses_unavailable_dinghy_and_inactive_customer(
    conn: sqlite3.Connection,
) -> None:
    _dinghy(conn)
    set_dinghy_status(conn, ACTOR, 1, "maintenance", today=date(2027, 2, 1))
    with pytest.raises(StateError) as exc:
        _hire(conn)
    assert exc.value.code == "dinghy_not_available"
    set_dinghy_status(conn, ACTOR, 1, "available", today=date(2027, 2, 1))
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        _hire(conn)
    assert exc.value.code == "customer_not_active"
    assert list_hires(conn) == []


def test_pickup_return_cancel_lifecycle(conn: sqlite3.Connection) -> None:
    _dinghy(conn)
    _hire(conn)
    with pytest.raises(StateError) as exc:
        return_hire(conn, ACTOR, 1)
    assert exc.value.code == "invalid_dinghy_hire_transition"
    picked = pickup_hire(conn, ACTOR, 1)
    assert picked["status"] == "out"
    assert get_dinghy(conn, 1)["status"] == "hired"
    with pytest.raises(StateError) as exc:
        pickup_hire(conn, ACTOR, 1)
    assert exc.value.code == "invalid_dinghy_hire_transition"
    with pytest.raises(StateError) as exc:
        cancel_hire(conn, ACTOR, 1)
    assert exc.value.code == "invalid_dinghy_hire_transition"
    # A future booking is fine while out, but picking it up early is not.
    _hire(conn, customer_id=2, starts_on="2027-03-04", ends_on="2027-03-05")
    with pytest.raises(ConflictError) as exc:
        pickup_hire(conn, ACTOR, 2)
    assert exc.value.code == "dinghy_already_out"
    returned = return_hire(conn, ACTOR, 1)
    assert returned["status"] == "returned"
    assert get_dinghy(conn, 1)["status"] == "available"
    assert pickup_hire(conn, ACTOR, 2)["status"] == "out"
    assert get_hire(conn, 2)["charge_cents"] == 2500
    with pytest.raises(NotFoundError) as exc:
        get_hire(conn, 99)
    assert exc.value.code == "dinghy_hire_not_found"


def test_status_guard_protects_live_hires(conn: sqlite3.Connection) -> None:
    _dinghy(conn)
    _hire(conn)
    with pytest.raises(StateError) as exc:
        set_dinghy_status(conn, ACTOR, 1, "maintenance", today=date(2027, 3, 2))
    assert exc.value.code == "dinghy_has_active_hires"
    # A hire ending today does not block: the window is half-open.
    moved = set_dinghy_status(conn, ACTOR, 1, "maintenance", today=date(2027, 3, 4))
    assert moved["status"] == "maintenance"
    set_dinghy_status(conn, ACTOR, 1, "available", today=date(2027, 3, 4))
    pickup_hire(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        set_dinghy_status(conn, ACTOR, 1, "available", today=date(2027, 3, 5))
    assert exc.value.code == "dinghy_hired"
    with pytest.raises(ValidationError) as exc:
        set_dinghy_status(conn, ACTOR, 1, "hired", today=date(2027, 3, 5))
    assert exc.value.code == "invalid_choice"


def test_overdue_hires(conn: sqlite3.Connection) -> None:
    _dinghy(conn)
    _dinghy(conn, "DING-2")
    _hire(conn)
    _hire(conn, dinghy_id=2, starts_on="2027-03-01", ends_on="2027-03-06")
    pickup_hire(conn, ACTOR, 1)
    pickup_hire(conn, ACTOR, 2)
    # Due back on the end date itself: not yet overdue.
    assert overdue_hires(conn, date(2027, 3, 4)) == []
    overdue = overdue_hires(conn, date(2027, 3, 7))
    assert [(row["id"], row["days_overdue"]) for row in overdue] == [(1, 3), (2, 1)]
    return_hire(conn, ACTOR, 1)
    assert [row["id"] for row in overdue_hires(conn, date(2027, 3, 7))] == [2]


def test_report_exact(conn: sqlite3.Connection) -> None:
    assert dinghies_report(conn, date(2027, 3, 2)) == {
        "as_of": "2027-03-02",
        "dinghies_by_status": {
            "available": 0,
            "hired": 0,
            "maintenance": 0,
            "retired": 0,
        },
        "hires_by_status": {
            "booked": 0,
            "out": 0,
            "returned": 0,
            "cancelled": 0,
        },
        "rentable_dinghies": 0,
        "dinghies_in_use_today": 0,
        "utilisation_basis_points": None,
        "overdue_hires": 0,
        "booked_charge_cents": 0,
        "earned_charge_cents": 0,
    }
    _dinghy(conn)
    _dinghy(conn, "DING-2", daily_cents=1000)
    _dinghy(conn, "DING-3", daily_cents=1000)
    set_dinghy_status(conn, ACTOR, 3, "retired", today=date(2027, 2, 1))
    _hire(conn)  # booked, 7500, covers 2027-03-02
    _hire(conn, dinghy_id=2, starts_on="2027-02-25", ends_on="2027-02-27")
    pickup_hire(conn, ACTOR, 2)
    return_hire(conn, ACTOR, 2)  # earned 2 * 1000 = 2000
    cancelled = _hire(conn, dinghy_id=2, starts_on="2027-03-10", ends_on="2027-03-11")
    cancel_hire(conn, ACTOR, int(cancelled["id"]))  # counts for neither total
    assert dinghies_report(conn, date(2027, 3, 2)) == {
        "as_of": "2027-03-02",
        "dinghies_by_status": {
            "available": 2,
            "hired": 0,
            "maintenance": 0,
            "retired": 1,
        },
        "hires_by_status": {
            "booked": 1,
            "out": 0,
            "returned": 1,
            "cancelled": 1,
        },
        "rentable_dinghies": 2,
        "dinghies_in_use_today": 1,
        "utilisation_basis_points": 5000,
        "overdue_hires": 0,
        "booked_charge_cents": 7500,
        "earned_charge_cents": 2000,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _dinghy(conn)
    _hire(conn)
    pickup_hire(conn, ACTOR, 1)
    return_hire(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('dinghy', 'dinghy_hire') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "create", "dinghy", 1, "DING-1"),
        (ACTOR, "book", "dinghy_hire", 1, "dinghy DING-1 2027-03-01..2027-03-04"),
        (ACTOR, "pickup", "dinghy_hire", 1, ""),
        (ACTOR, "return", "dinghy_hire", 1, ""),
    ]
