import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.bikehire import (
    SCHEMA_SQL,
    bikehire_report,
    create_bike,
    get_bike,
    get_hire,
    hire_bike,
    list_bikes,
    list_hires,
    mark_lost,
    overdue_hires,
    return_bike,
    set_bike_status,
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


def _bike(
    conn: sqlite3.Connection,
    code: str = "BIKE-1",
    kind: str = "city",
    hourly_cents: int = 500,
) -> dict[str, object]:
    return create_bike(conn, ACTOR, code=code, kind=kind, hourly_cents=hourly_cents)


def _hire(
    conn: sqlite3.Connection,
    *,
    bike_id: int = 1,
    customer_id: int = 1,
    hired_at: str = "2027-03-01T09:00",
) -> dict[str, object]:
    return hire_bike(
        conn,
        ACTOR,
        bike_id=bike_id,
        customer_id=customer_id,
        hired_at=hired_at,
    )


def test_bike_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    bike = _bike(conn)
    assert bike["status"] == "available"
    assert bike["code"] == "BIKE-1"
    assert bike["kind"] == "city"
    assert bike["hourly_cents"] == 500
    assert get_bike(conn, 1)["code"] == "BIKE-1"
    _bike(conn, "BIKE-2", kind="electric", hourly_cents=900)
    assert [b["code"] for b in list_bikes(conn)] == ["BIKE-1", "BIKE-2"]
    assert [b["code"] for b in list_bikes(conn, kind="electric")] == ["BIKE-2"]
    assert list_bikes(conn, status="hired") == []
    with pytest.raises(ConflictError) as exc:
        _bike(conn)
    assert exc.value.code == "duplicate_bike_code"
    with pytest.raises(ValidationError) as exc:
        create_bike(conn, ACTOR, code="BIKE-3", kind="tandem", hourly_cents=500)
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        create_bike(conn, ACTOR, code="BIKE-3", kind="city", hourly_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        create_bike(conn, ACTOR, code="BIKE-3", kind="city", hourly_cents=True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        create_bike(conn, ACTOR, code="  ", kind="city", hourly_cents=500)
    assert exc.value.code == "blank_field"
    with pytest.raises(NotFoundError) as exc:
        get_bike(conn, 99)
    assert exc.value.code == "bike_not_found"
    with pytest.raises(ValidationError) as exc:
        list_bikes(conn, kind="tandem")
    assert exc.value.code == "invalid_choice"
    # A free bike is allowed; the rate is recorded as given, never raised.
    assert _bike(conn, "BIKE-3", hourly_cents=0)["hourly_cents"] == 0


def test_hire_moves_bike_out_and_return_charges_ceiling_hours(
    conn: sqlite3.Connection,
) -> None:
    _bike(conn)
    hire = _hire(conn)
    assert hire["status"] == "out"
    assert hire["bike_code"] == "BIKE-1"
    assert hire["bike_kind"] == "city"
    assert hire["hourly_cents"] == 500
    assert hire["customer_name"] == "Ada Lovelace"
    assert hire["returned_at"] is None
    assert hire["charge_cents"] is None
    assert hire["duration_minutes"] is None
    assert hire["billed_hours"] is None
    assert get_bike(conn, 1)["status"] == "hired"
    assert [b["code"] for b in list_bikes(conn, status="hired")] == ["BIKE-1"]

    # 90 minutes bills two whole hours at 500 cents.
    returned = return_bike(conn, ACTOR, 1, returned_at="2027-03-01T10:30")
    assert returned["status"] == "returned"
    assert returned["returned_at"] == "2027-03-01T10:30"
    assert returned["duration_minutes"] == 90
    assert returned["billed_hours"] == 2
    assert returned["charge_cents"] == 1000
    assert get_bike(conn, 1)["status"] == "available"
    assert get_hire(conn, 1)["charge_cents"] == 1000

    # Exactly one hour bills one hour; 61 minutes bills two.
    _hire(conn, customer_id=2, hired_at="2027-03-01T11:00")
    exact = return_bike(conn, ACTOR, 2, returned_at="2027-03-01T12:00")
    assert exact["duration_minutes"] == 60
    assert exact["billed_hours"] == 1
    assert exact["charge_cents"] == 500
    _hire(conn, hired_at="2027-03-01T13:00")
    over = return_bike(conn, ACTOR, 3, returned_at="2027-03-01T14:01")
    assert over["duration_minutes"] == 61
    assert over["billed_hours"] == 2
    assert over["charge_cents"] == 1000

    assert [row["id"] for row in list_hires(conn, status="returned")] == [1, 2, 3]
    assert [row["id"] for row in list_hires(conn, customer_id=2)] == [2]
    assert [row["id"] for row in list_hires(conn, bike_id=1)] == [1, 2, 3]


def test_hire_requires_available_bike_and_active_customer(
    conn: sqlite3.Connection,
) -> None:
    _bike(conn)
    _bike(conn, "BIKE-2", kind="mountain", hourly_cents=700)
    set_bike_status(conn, ACTOR, 2, "maintenance")
    with pytest.raises(StateError) as exc:
        _hire(conn, bike_id=2)
    assert exc.value.code == "bike_not_available"

    _hire(conn)
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=2, hired_at="2027-03-01T09:30")
    assert exc.value.code == "bike_not_available"
    # The refused second hire wrote nothing.
    assert len(list_hires(conn)) == 1

    return_bike(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=2, hired_at="2027-03-01T11:00")
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        _hire(conn, bike_id=99)
    assert exc.value.code == "bike_not_found"
    with pytest.raises(ValidationError) as exc:
        _hire(conn, hired_at="2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"


def test_manual_status_changes_refused_while_hired(conn: sqlite3.Connection) -> None:
    _bike(conn)
    assert set_bike_status(conn, ACTOR, 1, "maintenance")["status"] == "maintenance"
    assert set_bike_status(conn, ACTOR, 1, "available")["status"] == "available"
    with pytest.raises(ValidationError) as exc:
        set_bike_status(conn, ACTOR, 1, "hired")
    assert exc.value.code == "invalid_choice"

    _hire(conn)
    for target in ("available", "maintenance", "retired"):
        with pytest.raises(StateError) as exc:
            set_bike_status(conn, ACTOR, 1, target)
        assert exc.value.code == "bike_hired"
    assert get_bike(conn, 1)["status"] == "hired"

    return_bike(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    assert set_bike_status(conn, ACTOR, 1, "retired")["status"] == "retired"
    with pytest.raises(StateError) as exc:
        _hire(conn, hired_at="2027-03-01T11:00")
    assert exc.value.code == "bike_not_available"


def test_return_and_lost_transitions(conn: sqlite3.Connection) -> None:
    _bike(conn)
    _bike(conn, "BIKE-2", kind="electric", hourly_cents=900)
    _hire(conn)
    with pytest.raises(ValidationError) as exc:
        return_bike(conn, ACTOR, 1, returned_at="2027-03-01T08:59")
    assert exc.value.code == "returned_before_hired"
    assert get_hire(conn, 1)["status"] == "out"

    # Returning at the hire minute is a zero-length hire, charged nothing.
    returned = return_bike(conn, ACTOR, 1, returned_at="2027-03-01T09:00")
    assert returned["duration_minutes"] == 0
    assert returned["billed_hours"] == 0
    assert returned["charge_cents"] == 0
    with pytest.raises(StateError) as exc:
        return_bike(conn, ACTOR, 1, returned_at="2027-03-01T12:00")
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 1)
    assert exc.value.code == "invalid_hire_transition"

    _hire(conn, bike_id=2, hired_at="2027-03-01T09:15")
    lost = mark_lost(conn, ACTOR, 2)
    assert lost["status"] == "lost"
    assert lost["returned_at"] is None
    assert lost["charge_cents"] is None
    assert lost["duration_minutes"] is None
    # A lost bike leaves the fleet.
    assert get_bike(conn, 2)["status"] == "retired"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 2)
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as exc:
        return_bike(conn, ACTOR, 2, returned_at="2027-03-02T09:00")
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(NotFoundError) as exc:
        get_hire(conn, 99)
    assert exc.value.code == "bike_hire_not_found"


def test_overdue_after_eight_hours_strictly(conn: sqlite3.Connection) -> None:
    _bike(conn)
    _bike(conn, "BIKE-2", kind="mountain", hourly_cents=700)
    _bike(conn, "BIKE-3", kind="electric", hourly_cents=900)
    _hire(conn, hired_at="2027-03-01T09:00")
    _hire(conn, bike_id=2, customer_id=2, hired_at="2027-03-01T08:00")
    _hire(conn, bike_id=3, hired_at="2027-03-01T16:00")

    # At 17:00 bike 1 is exactly eight hours out: not overdue yet.
    overdue = overdue_hires(conn, datetime(2027, 3, 1, 17, 0))
    assert [row["id"] for row in overdue] == [2]
    assert overdue[0]["minutes_out"] == 540
    assert overdue[0]["overdue_by_minutes"] == 60

    overdue = overdue_hires(conn, datetime(2027, 3, 1, 17, 1))
    assert [row["id"] for row in overdue] == [2, 1]
    assert overdue[1]["minutes_out"] == 481
    assert overdue[1]["overdue_by_minutes"] == 1

    # Returned and lost hires never count as overdue.
    return_bike(conn, ACTOR, 2, returned_at="2027-03-01T17:30")
    mark_lost(conn, ACTOR, 1)
    assert overdue_hires(conn, datetime(2027, 3, 2, 1, 0)) == [
        row for row in overdue_hires(conn, datetime(2027, 3, 2, 1, 0)) if row["id"] == 3
    ]


def test_bikehire_report(conn: sqlite3.Connection) -> None:
    assert bikehire_report(conn, datetime(2027, 3, 1, 17, 0)) == {
        "as_of": "2027-03-01T17:00",
        "bikes_by_status": {
            "available": 0,
            "hired": 0,
            "maintenance": 0,
            "retired": 0,
        },
        "bikes_by_kind": {"city": 0, "mountain": 0, "electric": 0},
        "hires_by_status": {"out": 0, "returned": 0, "lost": 0},
        "total_bikes": 0,
        "working_fleet": 0,
        "bikes_hired": 0,
        "utilisation_basis_points": None,
        "overdue_hires": 0,
        "revenue_cents": 0,
        "revenue_by_kind_cents": {"city": 0, "mountain": 0, "electric": 0},
    }

    _bike(conn)
    _bike(conn, "BIKE-2", kind="electric", hourly_cents=900)
    _bike(conn, "BIKE-3", kind="mountain", hourly_cents=700)
    _bike(conn, "BIKE-4", kind="city", hourly_cents=500)
    set_bike_status(conn, ACTOR, 3, "maintenance")
    set_bike_status(conn, ACTOR, 4, "retired")
    _hire(conn, hired_at="2027-03-01T08:00")
    _hire(conn, bike_id=2, customer_id=2, hired_at="2027-03-01T12:00")
    # 90 minutes on the electric bike: 2 hours at 900 cents.
    return_bike(conn, ACTOR, 2, returned_at="2027-03-01T13:30")

    report = bikehire_report(conn, datetime(2027, 3, 1, 17, 0))
    assert report == {
        "as_of": "2027-03-01T17:00",
        "bikes_by_status": {
            "available": 1,
            "hired": 1,
            "maintenance": 1,
            "retired": 1,
        },
        "bikes_by_kind": {"city": 2, "mountain": 1, "electric": 1},
        "hires_by_status": {"out": 1, "returned": 1, "lost": 0},
        "total_bikes": 4,
        "working_fleet": 3,
        "bikes_hired": 1,
        # 1 of 3 working bikes out, floored.
        "utilisation_basis_points": 3333,
        "overdue_hires": 1,
        "revenue_cents": 1800,
        "revenue_by_kind_cents": {"city": 0, "mountain": 0, "electric": 1800},
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _bike(conn)
    _hire(conn)
    return_bike(conn, ACTOR, 1, returned_at="2027-03-01T10:30")
    _hire(conn, hired_at="2027-03-01T11:00")
    mark_lost(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('bike', 'bike_hire') ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("create", "bike", 1),
        ("hire", "bike_hire", 1),
        ("return", "bike_hire", 1),
        ("hire", "bike_hire", 2),
        ("lost", "bike_hire", 2),
    ]
    assert rows[0][3] == "BIKE-1 city 500 cents/hour"
    assert rows[2][3] == "bike BIKE-1 back at 2027-03-01T10:30; 2h charge 1000 cents"
