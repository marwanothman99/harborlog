import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.paddleboards import (
    SCHEMA_SQL,
    billed_hours,
    create_board,
    get_board,
    get_hire,
    hire_board,
    list_boards,
    list_hires,
    mark_lost,
    overdue_hires,
    paddleboards_report,
    quote_charge,
    return_board,
    set_board_rate,
    set_board_status,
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


def _board(
    conn: sqlite3.Connection, code: str = "PB-1", hourly_cents: int = 1500
) -> dict[str, object]:
    return create_board(conn, ACTOR, code=code, hourly_cents=hourly_cents)


def _hire(
    conn: sqlite3.Connection,
    *,
    board_id: int = 1,
    customer_id: int = 1,
    hired_at: str = "2027-03-01T09:00",
) -> dict[str, object]:
    return hire_board(conn, ACTOR, board_id=board_id, customer_id=customer_id, hired_at=hired_at)


def test_billed_hours_ceiling_with_minimum() -> None:
    assert billed_hours(0) == 1
    assert billed_hours(1) == 1
    assert billed_hours(60) == 1
    assert billed_hours(61) == 2
    assert billed_hours(150) == 3
    assert quote_charge(1500, 0) == 1500
    assert quote_charge(1500, 150) == 4500
    assert quote_charge(0, 150) == 0
    with pytest.raises(ValidationError) as exc:
        billed_hours(-1)
    assert exc.value.code == "invalid_minutes"
    with pytest.raises(ValidationError) as exc:
        quote_charge(-100, 60)
    assert exc.value.code == "negative_value"


def test_board_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    board = _board(conn)
    assert board["status"] == "available"
    assert board["code"] == "PB-1"
    assert board["hourly_cents"] == 1500
    assert get_board(conn, 1)["code"] == "PB-1"
    _board(conn, "PB-2", 2000)
    assert [b["code"] for b in list_boards(conn)] == ["PB-1", "PB-2"]
    assert list_boards(conn, status="hired") == []
    with pytest.raises(ConflictError) as exc:
        _board(conn)
    assert exc.value.code == "duplicate_paddleboard_code"
    with pytest.raises(ValidationError) as exc:
        create_board(conn, ACTOR, code="  ", hourly_cents=1500)
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        create_board(conn, ACTOR, code="PB-3", hourly_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        create_board(conn, ACTOR, code="PB-3", hourly_cents=True)
    assert exc.value.code == "negative_value"
    with pytest.raises(NotFoundError) as exc:
        get_board(conn, 99)
    assert exc.value.code == "paddleboard_not_found"
    with pytest.raises(ValidationError) as exc:
        list_boards(conn, status="missing")
    assert exc.value.code == "invalid_choice"


def test_hire_and_return_charge_started_hours(conn: sqlite3.Connection) -> None:
    _board(conn)
    hire = _hire(conn)
    assert hire["status"] == "out"
    assert hire["board_code"] == "PB-1"
    assert hire["customer_name"] == "Ada Lovelace"
    assert hire["charge_cents"] is None
    assert hire["duration_minutes"] is None
    assert hire["billed_hours"] is None
    assert get_board(conn, 1)["status"] == "hired"

    # 2h30m out bills 3 started hours at 1500 = 4500.
    returned = return_board(conn, ACTOR, 1, returned_at="2027-03-01T11:30")
    assert returned["status"] == "returned"
    assert returned["duration_minutes"] == 150
    assert returned["billed_hours"] == 3
    assert returned["charge_cents"] == 4500
    assert get_board(conn, 1)["status"] == "available"

    # Handing a board straight back still pays the one-hour minimum.
    _hire(conn, hired_at="2027-03-01T12:00")
    returned = return_board(conn, ACTOR, 2, returned_at="2027-03-01T12:00")
    assert returned["duration_minutes"] == 0
    assert returned["billed_hours"] == 1
    assert returned["charge_cents"] == 1500

    # Exactly on the hour bills that hour, not the next.
    _hire(conn, hired_at="2027-03-01T13:00")
    returned = return_board(conn, ACTOR, 3, returned_at="2027-03-01T15:00")
    assert returned["billed_hours"] == 2
    assert returned["charge_cents"] == 3000
    assert [h["id"] for h in list_hires(conn, status="returned")] == [1, 2, 3]
    assert list_hires(conn, customer_id=2) == []


def test_hire_refusals_write_nothing(conn: sqlite3.Connection) -> None:
    _board(conn)
    _board(conn, "PB-2")
    set_board_status(conn, ACTOR, 2, "maintenance")
    with pytest.raises(StateError) as exc:
        _hire(conn, board_id=2)
    assert exc.value.code == "paddleboard_not_available"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=2)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(ValidationError) as exc:
        _hire(conn, hired_at="2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"
    assert list_hires(conn) == []
    assert get_board(conn, 1)["status"] == "available"

    _hire(conn)
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=1, hired_at="2027-03-01T10:00")
    assert exc.value.code == "paddleboard_not_available"
    assert len(list_hires(conn)) == 1


def test_manual_status_and_rate_refused_while_hired(conn: sqlite3.Connection) -> None:
    _board(conn)
    with pytest.raises(ValidationError) as exc:
        set_board_status(conn, ACTOR, 1, "hired")
    assert exc.value.code == "invalid_choice"
    set_board_status(conn, ACTOR, 1, "maintenance")
    assert get_board(conn, 1)["status"] == "maintenance"
    set_board_status(conn, ACTOR, 1, "available")

    _hire(conn)
    with pytest.raises(StateError) as exc:
        set_board_status(conn, ACTOR, 1, "retired")
    assert exc.value.code == "paddleboard_hired"
    with pytest.raises(StateError) as exc:
        set_board_rate(conn, ACTOR, 1, 2000)
    assert exc.value.code == "paddleboard_hired"
    assert get_board(conn, 1)["hourly_cents"] == 1500

    # The rate agreed at hire is the rate billed: 1h at 1500.
    returned = return_board(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    assert returned["charge_cents"] == 1500
    set_board_rate(conn, ACTOR, 1, 2000)
    assert get_board(conn, 1)["hourly_cents"] == 2000
    # Repricing does not rewrite the stored charge.
    assert get_hire(conn, 1)["charge_cents"] == 1500


def test_return_and_lost_transitions(conn: sqlite3.Connection) -> None:
    _board(conn)
    _hire(conn)
    with pytest.raises(ValidationError) as exc:
        return_board(conn, ACTOR, 1, returned_at="2027-03-01T08:59")
    assert exc.value.code == "returned_before_hired"
    assert get_hire(conn, 1)["status"] == "out"

    lost = mark_lost(conn, ACTOR, 1)
    assert lost["status"] == "lost"
    assert lost["charge_cents"] is None
    assert lost["returned_at"] is None
    assert get_board(conn, 1)["status"] == "retired"
    with pytest.raises(StateError) as exc:
        return_board(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 1)
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(NotFoundError) as exc:
        get_hire(conn, 99)
    assert exc.value.code == "paddleboard_hire_not_found"


def test_overdue_hires_strict_eight_hours(conn: sqlite3.Connection) -> None:
    _board(conn)
    _board(conn, "PB-2")
    _hire(conn, hired_at="2027-03-01T09:00")
    _hire(conn, board_id=2, customer_id=2, hired_at="2027-03-01T10:00")
    # Exactly eight hours out is not overdue.
    assert overdue_hires(conn, datetime(2027, 3, 1, 17, 0)) == []
    overdue = overdue_hires(conn, datetime(2027, 3, 1, 18, 1))
    assert [h["id"] for h in overdue] == [1, 2]
    assert overdue[0]["minutes_out"] == 541
    assert overdue[0]["overdue_by_minutes"] == 61
    assert overdue[1]["minutes_out"] == 481
    assert overdue[1]["overdue_by_minutes"] == 1
    return_board(conn, ACTOR, 1, returned_at="2027-03-01T18:05")
    assert [h["id"] for h in overdue_hires(conn, datetime(2027, 3, 1, 19, 0))] == [2]


def test_report_exact_and_empty(conn: sqlite3.Connection) -> None:
    now = datetime(2027, 3, 1, 18, 0)
    assert paddleboards_report(conn, now) == {
        "boards_by_status": {
            "available": 0,
            "hired": 0,
            "maintenance": 0,
            "retired": 0,
        },
        "hires_by_status": {"out": 0, "returned": 0, "lost": 0},
        "total_boards": 0,
        "working_fleet": 0,
        "boards_hired": 0,
        "utilisation_basis_points": None,
        "overdue_hires": 0,
        "revenue_cents": 0,
    }
    _board(conn)
    _board(conn, "PB-2", 2000)
    _board(conn, "PB-3", 1000)
    _hire(conn, hired_at="2027-03-01T09:00")
    return_board(conn, ACTOR, 1, returned_at="2027-03-01T11:30")  # 4500
    _hire(conn, board_id=2, customer_id=2, hired_at="2027-03-01T09:30")
    mark_lost(conn, ACTOR, 2)
    _hire(conn, hired_at="2027-03-01T09:45")  # still out, overdue by 18:00
    assert paddleboards_report(conn, now) == {
        "boards_by_status": {
            "available": 1,
            "hired": 1,
            "maintenance": 0,
            "retired": 1,
        },
        "hires_by_status": {"out": 1, "returned": 1, "lost": 1},
        "total_boards": 3,
        "working_fleet": 2,
        "boards_hired": 1,
        "utilisation_basis_points": 5000,
        "overdue_hires": 1,
        "revenue_cents": 4500,
    }


def test_audit_trail_exact(conn: sqlite3.Connection) -> None:
    _board(conn)
    _hire(conn)
    return_board(conn, ACTOR, 1, returned_at="2027-03-01T11:30")
    set_board_rate(conn, ACTOR, 1, 2000)
    set_board_status(conn, ACTOR, 1, "maintenance")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'paddleboard%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "paddleboard", 1, "PB-1 1500 cents/hour"),
        (
            "hire",
            "paddleboard_hire",
            1,
            "paddleboard PB-1 to customer 1 at 2027-03-01T09:00",
        ),
        (
            "return",
            "paddleboard_hire",
            1,
            "paddleboard PB-1 back at 2027-03-01T11:30; " "3 billed hours, charge 4500 cents",
        ),
        ("rate", "paddleboard", 1, "1500 -> 2000 cents/hour"),
        ("status", "paddleboard", 1, "maintenance"),
    ]
