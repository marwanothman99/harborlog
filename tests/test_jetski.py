import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.jetski import (
    SCHEMA_SQL,
    billed_hours,
    create_jetski,
    fuel_charge_cents,
    get_hire,
    get_jetski,
    hire_jetski,
    jetski_report,
    list_hires,
    list_jetskis,
    mark_lost,
    overdue_hires,
    quote_charge,
    refuel_jetski,
    return_jetski,
    set_jetski_status,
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


def _jetski(
    conn: sqlite3.Connection,
    code: str = "JS-1",
    hourly_cents: int = 6000,
    fuel_percent: int = 80,
) -> dict[str, object]:
    return create_jetski(
        conn, ACTOR, code=code, hourly_cents=hourly_cents, fuel_percent=fuel_percent
    )


def _hire(
    conn: sqlite3.Connection,
    *,
    jetski_id: int = 1,
    customer_id: int = 1,
    hired_at: str = "2027-03-01T09:00",
) -> dict[str, object]:
    return hire_jetski(conn, ACTOR, jetski_id=jetski_id, customer_id=customer_id, hired_at=hired_at)


def test_billed_hours_and_fuel_charge_exact() -> None:
    assert billed_hours(0) == 1
    assert billed_hours(60) == 1
    assert billed_hours(61) == 2
    assert billed_hours(150) == 3
    # 25 percent points burned at 40 cents each.
    assert fuel_charge_cents(80, 55) == 1000
    assert fuel_charge_cents(80, 80) == 0
    # Returning fuller earns no credit.
    assert fuel_charge_cents(80, 95) == 0
    assert quote_charge(6000, 150, 80, 55) == 19000
    assert quote_charge(6000, 0, 80, 80) == 6000
    with pytest.raises(ValidationError) as exc:
        billed_hours(-1)
    assert exc.value.code == "invalid_minutes"
    with pytest.raises(ValidationError) as exc:
        fuel_charge_cents(101, 50)
    assert exc.value.code == "invalid_fuel_percent"
    with pytest.raises(ValidationError) as exc:
        fuel_charge_cents(80, -1)
    assert exc.value.code == "invalid_fuel_percent"
    with pytest.raises(ValidationError) as exc:
        quote_charge(-100, 60, 80, 55)
    assert exc.value.code == "negative_value"


def test_jetski_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    jetski = _jetski(conn)
    assert jetski["status"] == "available"
    assert jetski["code"] == "JS-1"
    assert jetski["hourly_cents"] == 6000
    assert jetski["fuel_percent"] == 80
    assert get_jetski(conn, 1)["code"] == "JS-1"
    full = create_jetski(conn, ACTOR, code="JS-2", hourly_cents=0)
    assert full["fuel_percent"] == 100
    assert [j["code"] for j in list_jetskis(conn)] == ["JS-1", "JS-2"]
    assert list_jetskis(conn, status="hired") == []
    with pytest.raises(ConflictError) as exc:
        _jetski(conn)
    assert exc.value.code == "duplicate_jetski_code"
    with pytest.raises(ValidationError) as exc:
        create_jetski(conn, ACTOR, code="JS-3", hourly_cents=-1)
    assert exc.value.code == "negative_value"
    for bad_fuel in (-1, 101, True):
        with pytest.raises(ValidationError) as exc:
            create_jetski(conn, ACTOR, code="JS-3", hourly_cents=6000, fuel_percent=bad_fuel)
        assert exc.value.code == "invalid_fuel_percent"
    with pytest.raises(NotFoundError):
        get_jetski(conn, 99)


def test_hire_requires_half_a_tank(conn: sqlite3.Connection) -> None:
    _jetski(conn, fuel_percent=49)
    with pytest.raises(StateError) as exc:
        _hire(conn)
    assert exc.value.code == "jetski_fuel_too_low"
    # The refused hire wrote nothing and the ski never left.
    assert list_hires(conn) == []
    assert get_jetski(conn, 1)["status"] == "available"
    refuel_jetski(conn, ACTOR, 1, 50)
    hire = _hire(conn)
    assert hire["status"] == "out"
    assert hire["fuel_out_percent"] == 50
    assert hire["fuel_in_percent"] is None
    assert hire["charge_cents"] is None
    assert hire["duration_minutes"] is None
    assert hire["fuel_used_percent"] is None
    assert get_jetski(conn, 1)["status"] == "hired"


def test_hire_availability_and_customer_state(conn: sqlite3.Connection) -> None:
    _jetski(conn)
    _jetski(conn, "JS-2")
    set_jetski_status(conn, ACTOR, 2, "maintenance")
    with pytest.raises(StateError) as exc:
        _hire(conn, jetski_id=2)
    assert exc.value.code == "jetski_not_available"
    _hire(conn)
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=2)
    assert exc.value.code == "jetski_not_available"
    set_customer_status(conn, ACTOR, 2, "suspended")
    _jetski(conn, "JS-3")
    with pytest.raises(StateError) as exc:
        _hire(conn, jetski_id=3, customer_id=2)
    assert exc.value.code == "customer_not_active"
    assert len(list_hires(conn)) == 1


def test_return_charge_hours_plus_fuel_exact(conn: sqlite3.Connection) -> None:
    _jetski(conn)
    _hire(conn)
    returned = return_jetski(conn, ACTOR, 1, fuel_in_percent=55, returned_at="2027-03-01T11:30")
    # 150 minutes is 3 started hours at 6000, plus 25 points at 40.
    assert returned["duration_minutes"] == 150
    assert returned["billed_hours"] == 3
    assert returned["fuel_used_percent"] == 25
    assert returned["fuel_charge_cents"] == 1000
    assert returned["charge_cents"] == 19000
    jetski = get_jetski(conn, 1)
    assert jetski["status"] == "available"
    assert jetski["fuel_percent"] == 55
    # Immediately re-hireable at the returned level.
    again = _hire(conn, customer_id=2, hired_at="2027-03-01T12:00")
    assert again["fuel_out_percent"] == 55


def test_return_boundaries_and_fuller_tank(conn: sqlite3.Connection) -> None:
    _jetski(conn)
    _hire(conn)
    same_minute = return_jetski(conn, ACTOR, 1, fuel_in_percent=95, returned_at="2027-03-01T09:00")
    # One-hour minimum, and no credit for the fuller tank.
    assert same_minute["billed_hours"] == 1
    assert same_minute["fuel_used_percent"] == 0
    assert same_minute["fuel_charge_cents"] == 0
    assert same_minute["charge_cents"] == 6000
    assert get_jetski(conn, 1)["fuel_percent"] == 95
    _hire(conn, hired_at="2027-03-01T10:00")
    exact_hour = return_jetski(conn, ACTOR, 2, fuel_in_percent=95, returned_at="2027-03-01T11:00")
    assert exact_hour["charge_cents"] == 6000
    _hire(conn, hired_at="2027-03-01T12:00")
    with pytest.raises(ValidationError) as exc:
        return_jetski(conn, ACTOR, 3, fuel_in_percent=90, returned_at="2027-03-01T11:59")
    assert exc.value.code == "returned_before_hired"
    with pytest.raises(ValidationError) as exc:
        return_jetski(conn, ACTOR, 3, fuel_in_percent=101, returned_at="2027-03-01T13:00")
    assert exc.value.code == "invalid_fuel_percent"
    assert get_hire(conn, 3)["status"] == "out"


def test_hire_transitions_and_lost_retires(conn: sqlite3.Connection) -> None:
    _jetski(conn)
    _hire(conn)
    with pytest.raises(ValidationError) as exc:
        set_jetski_status(conn, ACTOR, 1, "hired")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(StateError) as exc:
        set_jetski_status(conn, ACTOR, 1, "maintenance")
    assert exc.value.code == "jetski_hired"
    with pytest.raises(StateError) as exc:
        refuel_jetski(conn, ACTOR, 1, 100)
    assert exc.value.code == "jetski_hired"
    lost = mark_lost(conn, ACTOR, 1)
    assert lost["status"] == "lost"
    assert lost["charge_cents"] is None
    assert get_jetski(conn, 1)["status"] == "retired"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 1)
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as exc:
        return_jetski(conn, ACTOR, 1, fuel_in_percent=10, returned_at="2027-03-01T10:00")
    assert exc.value.code == "invalid_hire_transition"


def test_refuel_only_raises_level(conn: sqlite3.Connection) -> None:
    _jetski(conn, fuel_percent=40)
    assert refuel_jetski(conn, ACTOR, 1, 40)["fuel_percent"] == 40
    assert refuel_jetski(conn, ACTOR, 1, 100)["fuel_percent"] == 100
    with pytest.raises(ValidationError) as exc:
        refuel_jetski(conn, ACTOR, 1, 99)
    assert exc.value.code == "fuel_level_decrease"
    with pytest.raises(ValidationError) as exc:
        refuel_jetski(conn, ACTOR, 1, 101)
    assert exc.value.code == "invalid_fuel_percent"
    assert get_jetski(conn, 1)["fuel_percent"] == 100


def test_overdue_strictly_after_four_hours(conn: sqlite3.Connection) -> None:
    _jetski(conn)
    _jetski(conn, "JS-2")
    _hire(conn)
    _hire(conn, jetski_id=2, customer_id=2, hired_at="2027-03-01T08:59")
    at_boundary = overdue_hires(conn, datetime(2027, 3, 1, 13, 0))
    assert [h["id"] for h in at_boundary] == [2]
    assert at_boundary[0]["minutes_out"] == 241
    assert at_boundary[0]["overdue_by_minutes"] == 1
    later = overdue_hires(conn, datetime(2027, 3, 1, 13, 1))
    assert [h["id"] for h in later] == [2, 1]
    return_jetski(conn, ACTOR, 2, fuel_in_percent=70, returned_at="2027-03-01T13:01")
    assert [h["id"] for h in overdue_hires(conn, datetime(2027, 3, 1, 13, 1))] == [1]


def test_report_exact_and_empty(conn: sqlite3.Connection) -> None:
    assert jetski_report(conn, datetime(2027, 3, 1, 13, 0)) == {
        "jetskis_by_status": {"available": 0, "hired": 0, "maintenance": 0, "retired": 0},
        "hires_by_status": {"out": 0, "returned": 0, "lost": 0},
        "total_jetskis": 0,
        "working_fleet": 0,
        "jetskis_hired": 0,
        "utilisation_basis_points": None,
        "low_fuel_available": 0,
        "overdue_hires": 0,
        "fuel_used_percent": 0,
        "fuel_revenue_cents": 0,
        "revenue_cents": 0,
    }
    _jetski(conn)
    _jetski(conn, "JS-2", fuel_percent=30)
    _jetski(conn, "JS-3", fuel_percent=90)
    _hire(conn)
    return_jetski(conn, ACTOR, 1, fuel_in_percent=55, returned_at="2027-03-01T11:30")
    _hire(conn, jetski_id=3, customer_id=2)
    report = jetski_report(conn, datetime(2027, 3, 1, 13, 1))
    assert report == {
        "jetskis_by_status": {"available": 2, "hired": 1, "maintenance": 0, "retired": 0},
        "hires_by_status": {"out": 1, "returned": 1, "lost": 0},
        "total_jetskis": 3,
        "working_fleet": 3,
        "jetskis_hired": 1,
        "utilisation_basis_points": 3333,
        "low_fuel_available": 1,
        "overdue_hires": 1,
        "fuel_used_percent": 25,
        "fuel_revenue_cents": 1000,
        "revenue_cents": 19000,
    }


def test_audit_trail_exact(conn: sqlite3.Connection) -> None:
    _jetski(conn, fuel_percent=40)
    refuel_jetski(conn, ACTOR, 1, 80)
    _hire(conn)
    return_jetski(conn, ACTOR, 1, fuel_in_percent=55, returned_at="2027-03-01T11:30")
    set_jetski_status(conn, ACTOR, 1, "maintenance")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'jetski%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "jetski", 1, "JS-1 6000 cents/hour, fuel 40%"),
        ("refuel", "jetski", 1, "fuel 40% -> 80%"),
        (
            "hire",
            "jetski_hire",
            1,
            "jetski JS-1 to customer 1 at 2027-03-01T09:00, fuel 80%",
        ),
        (
            "return",
            "jetski_hire",
            1,
            "jetski JS-1 back at 2027-03-01T11:30; 3 billed hours, "
            "fuel 80% -> 55%, charge 19000 cents",
        ),
        ("status", "jetski", 1, "maintenance"),
    ]
