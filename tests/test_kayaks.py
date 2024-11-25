import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.kayaks import (
    SCHEMA_SQL,
    billed_hours,
    create_kayak,
    get_hire,
    get_kayak,
    hire_kayak,
    kayaks_report,
    list_hires,
    list_kayaks,
    mark_lost,
    return_kayak,
    set_kayak_status,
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


def _kayak(
    conn: sqlite3.Connection,
    code: str = "KAYAK-1",
    *,
    seats: int = 2,
    hourly_cents: int = 1500,
) -> dict[str, object]:
    return create_kayak(conn, ACTOR, code=code, seats=seats, hourly_cents=hourly_cents)


def _hire(
    conn: sqlite3.Connection,
    *,
    kayak_id: int = 1,
    customer_id: int = 1,
    lifejackets: int = 2,
    hired_at: str = "2027-03-01T09:00",
) -> dict[str, object]:
    return hire_kayak(
        conn,
        ACTOR,
        kayak_id=kayak_id,
        customer_id=customer_id,
        lifejackets=lifejackets,
        hired_at=hired_at,
    )


def test_kayak_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    kayak = _kayak(conn)
    assert kayak["status"] == "available"
    assert kayak["code"] == "KAYAK-1"
    assert kayak["seats"] == 2
    assert kayak["hourly_cents"] == 1500
    assert get_kayak(conn, 1)["code"] == "KAYAK-1"
    _kayak(conn, "KAYAK-2", seats=1, hourly_cents=1000)
    _kayak(conn, "KAYAK-3", seats=3, hourly_cents=2000)
    assert [k["code"] for k in list_kayaks(conn)] == ["KAYAK-1", "KAYAK-2", "KAYAK-3"]
    assert [k["code"] for k in list_kayaks(conn, seats=3)] == ["KAYAK-3"]
    assert list_kayaks(conn, status="hired") == []

    with pytest.raises(ConflictError) as exc:
        _kayak(conn)
    assert exc.value.code == "duplicate_kayak_code"
    with pytest.raises(ValidationError) as exc:
        create_kayak(conn, ACTOR, code="  ", seats=2, hourly_cents=1500)
    assert exc.value.code == "blank_field"
    for seats in (0, 4, True):
        with pytest.raises(ValidationError) as exc:
            create_kayak(conn, ACTOR, code="KAYAK-9", seats=seats, hourly_cents=1500)
        assert exc.value.code == "invalid_seats"
    for hourly in (-1, True):
        with pytest.raises(ValidationError) as exc:
            create_kayak(conn, ACTOR, code="KAYAK-9", seats=2, hourly_cents=hourly)
        assert exc.value.code == "negative_value"
    # A free kayak is a legitimate rate, not an error.
    assert _kayak(conn, "KAYAK-FREE", hourly_cents=0)["hourly_cents"] == 0
    with pytest.raises(NotFoundError) as exc:
        get_kayak(conn, 99)
    assert exc.value.code == "kayak_not_found"
    with pytest.raises(ValidationError) as exc:
        list_kayaks(conn, status="missing")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        list_kayaks(conn, seats=4)
    assert exc.value.code == "invalid_seats"


def test_hire_and_return_charge_ceiling_hours(conn: sqlite3.Connection) -> None:
    _kayak(conn)
    hire = _hire(conn)
    assert hire["status"] == "out"
    assert hire["kayak_code"] == "KAYAK-1"
    assert hire["kayak_seats"] == 2
    assert hire["customer_name"] == "Ada Lovelace"
    assert hire["returned_at"] is None
    assert hire["charge_cents"] is None
    assert hire["duration_minutes"] is None
    assert hire["billed_hours"] is None
    assert get_kayak(conn, 1)["status"] == "hired"

    # 09:00 to 11:30 is 150 minutes: 3 started hours at 1500 = 4500.
    returned = return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T11:30")
    assert returned["status"] == "returned"
    assert returned["returned_at"] == "2027-03-01T11:30"
    assert returned["duration_minutes"] == 150
    assert returned["billed_hours"] == 3
    assert returned["charge_cents"] == 4500
    assert get_kayak(conn, 1)["status"] == "available"
    assert get_hire(conn, 1)["charge_cents"] == 4500

    # The kayak can go straight back out to someone else.
    again = _hire(conn, customer_id=2, hired_at="2027-03-01T12:00")
    assert again["id"] == 2
    assert [row["id"] for row in list_hires(conn, status="out")] == [2]
    assert [row["id"] for row in list_hires(conn, customer_id=1)] == [1]
    assert [row["id"] for row in list_hires(conn, kayak_id=1)] == [1, 2]


def test_billed_hours_boundaries(conn: sqlite3.Connection) -> None:
    assert billed_hours(0) == 1
    assert billed_hours(1) == 1
    assert billed_hours(60) == 1
    assert billed_hours(61) == 2
    assert billed_hours(120) == 2
    assert billed_hours(121) == 3

    _kayak(conn, hourly_cents=1000)
    # Exactly one hour bills one hour.
    _hire(conn)
    assert return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T10:00")["charge_cents"] == 1000
    # One minute into the second hour bills the whole second hour.
    _hire(conn, hired_at="2027-03-01T11:00")
    returned = return_kayak(conn, ACTOR, 2, returned_at="2027-03-01T12:01")
    assert returned["duration_minutes"] == 61
    assert returned["billed_hours"] == 2
    assert returned["charge_cents"] == 2000
    # Handing it straight back still pays the one-hour minimum.
    _hire(conn, hired_at="2027-03-01T13:00")
    returned = return_kayak(conn, ACTOR, 3, returned_at="2027-03-01T13:00")
    assert returned["duration_minutes"] == 0
    assert returned["billed_hours"] == 1
    assert returned["charge_cents"] == 1000


def test_lifejacket_count_must_equal_seats(conn: sqlite3.Connection) -> None:
    _kayak(conn, seats=2)
    _kayak(conn, "KAYAK-2", seats=1, hourly_cents=1000)
    for lifejackets in (0, 1, 3):
        with pytest.raises(ValidationError) as exc:
            _hire(conn, lifejackets=lifejackets)
        assert exc.value.code == "lifejacket_count_mismatch"
    # The refused hires wrote nothing and the kayak never left the rack.
    assert list_hires(conn) == []
    assert get_kayak(conn, 1)["status"] == "available"

    with pytest.raises(ValidationError) as exc:
        _hire(conn, lifejackets=-1)
    assert exc.value.code == "invalid_lifejackets"
    with pytest.raises(ValidationError) as exc:
        _hire(conn, lifejackets=True)
    assert exc.value.code == "invalid_lifejackets"

    # One jacket for the single-seater is exactly right.
    hire = _hire(conn, kayak_id=2, lifejackets=1)
    assert hire["status"] == "out"


def test_hire_requires_available_kayak_and_active_customer(
    conn: sqlite3.Connection,
) -> None:
    _kayak(conn)
    _kayak(conn, "KAYAK-2")
    set_kayak_status(conn, ACTOR, 2, "maintenance")
    with pytest.raises(StateError) as exc:
        _hire(conn, kayak_id=2)
    assert exc.value.code == "kayak_not_available"

    _hire(conn)
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=2, hired_at="2027-03-01T09:30")
    assert exc.value.code == "kayak_not_available"
    assert len(list_hires(conn)) == 1

    return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _hire(conn, customer_id=2, hired_at="2027-03-01T11:00")
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        _hire(conn, kayak_id=99)
    assert exc.value.code == "kayak_not_found"
    with pytest.raises(ValidationError) as exc:
        _hire(conn, hired_at="2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"


def test_manual_status_changes_refused_while_hired(conn: sqlite3.Connection) -> None:
    _kayak(conn)
    assert set_kayak_status(conn, ACTOR, 1, "maintenance")["status"] == "maintenance"
    assert set_kayak_status(conn, ACTOR, 1, "available")["status"] == "available"
    with pytest.raises(ValidationError) as exc:
        set_kayak_status(conn, ACTOR, 1, "hired")
    assert exc.value.code == "invalid_choice"

    _hire(conn)
    for target in ("available", "maintenance", "retired"):
        with pytest.raises(StateError) as exc:
            set_kayak_status(conn, ACTOR, 1, target)
        assert exc.value.code == "kayak_hired"
    assert get_kayak(conn, 1)["status"] == "hired"

    return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    assert set_kayak_status(conn, ACTOR, 1, "retired")["status"] == "retired"
    with pytest.raises(StateError) as exc:
        _hire(conn, hired_at="2027-03-01T11:00")
    assert exc.value.code == "kayak_not_available"


def test_return_and_lost_transitions(conn: sqlite3.Connection) -> None:
    _kayak(conn)
    _kayak(conn, "KAYAK-2")
    _hire(conn)
    with pytest.raises(ValidationError) as exc:
        return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T08:59")
    assert exc.value.code == "returned_before_hired"
    assert get_hire(conn, 1)["status"] == "out"
    assert get_hire(conn, 1)["charge_cents"] is None

    returned = return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T10:00")
    assert returned["charge_cents"] == 1500
    with pytest.raises(StateError) as exc:
        return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T12:00")
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 1)
    assert exc.value.code == "invalid_hire_transition"

    _hire(conn, kayak_id=2, hired_at="2027-03-01T09:15")
    lost = mark_lost(conn, ACTOR, 2)
    assert lost["status"] == "lost"
    assert lost["returned_at"] is None
    assert lost["charge_cents"] is None
    assert lost["duration_minutes"] is None
    # A lost kayak leaves the fleet.
    assert get_kayak(conn, 2)["status"] == "retired"
    with pytest.raises(StateError) as exc:
        mark_lost(conn, ACTOR, 2)
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(StateError) as exc:
        return_kayak(conn, ACTOR, 2, returned_at="2027-03-02T09:00")
    assert exc.value.code == "invalid_hire_transition"
    with pytest.raises(NotFoundError) as exc:
        get_hire(conn, 99)
    assert exc.value.code == "kayak_hire_not_found"


def test_kayaks_report(conn: sqlite3.Connection) -> None:
    assert kayaks_report(conn) == {
        "kayaks_by_status": {
            "available": 0,
            "hired": 0,
            "maintenance": 0,
            "retired": 0,
        },
        "hires_by_status": {"out": 0, "returned": 0, "lost": 0},
        "total_kayaks": 0,
        "working_fleet": 0,
        "kayaks_hired": 0,
        "utilisation_basis_points": None,
        "revenue_cents": 0,
    }

    for code in ("KAYAK-1", "KAYAK-2", "KAYAK-3", "KAYAK-4"):
        _kayak(conn, code)
    set_kayak_status(conn, ACTOR, 3, "maintenance")
    set_kayak_status(conn, ACTOR, 4, "retired")
    _hire(conn, hired_at="2027-03-01T08:00")
    _hire(conn, kayak_id=2, customer_id=2, hired_at="2027-03-01T09:00")
    # 90 minutes bills 2 hours at 1500 = 3000 of revenue.
    return_kayak(conn, ACTOR, 2, returned_at="2027-03-01T10:30")

    assert kayaks_report(conn) == {
        "kayaks_by_status": {
            "available": 1,
            "hired": 1,
            "maintenance": 1,
            "retired": 1,
        },
        "hires_by_status": {"out": 1, "returned": 1, "lost": 0},
        "total_kayaks": 4,
        "working_fleet": 3,
        "kayaks_hired": 1,
        # 1 of 3 working kayaks out, floored.
        "utilisation_basis_points": 3333,
        "revenue_cents": 3000,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _kayak(conn)
    _hire(conn)
    return_kayak(conn, ACTOR, 1, returned_at="2027-03-01T11:30")
    _hire(conn, hired_at="2027-03-01T12:00")
    mark_lost(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('kayak', 'kayak_hire') ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("create", "kayak", 1),
        ("hire", "kayak_hire", 1),
        ("return", "kayak_hire", 1),
        ("hire", "kayak_hire", 2),
        ("lost", "kayak_hire", 2),
    ]
    assert rows[1][3] == ("kayak KAYAK-1 to customer 1 at 2027-03-01T09:00 with 2 lifejackets")
    assert rows[2][3] == (
        "kayak KAYAK-1 back at 2027-03-01T11:30; 3 billed hours, charge 4500 cents"
    )
