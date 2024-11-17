import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.shuttle import (
    SCHEMA_SQL,
    board_booking,
    book_seats,
    cancel_booking,
    cancel_run,
    complete_run,
    depart_run,
    get_booking,
    get_run,
    list_bookings,
    list_runs,
    schedule_run,
    shuttle_report,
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


def _run(
    conn: sqlite3.Connection,
    route: str = "Marina - Town",
    departs_at: str = "2027-03-01T09:00",
    *,
    capacity: int = 10,
) -> dict[str, object]:
    return schedule_run(conn, ACTOR, route=route, departs_at=departs_at, capacity=capacity)


def test_schedule_run_trims_route_and_starts_empty(conn: sqlite3.Connection) -> None:
    run = _run(conn, "  Marina - Town  ", capacity=12)
    assert run["id"] == 1
    assert run["route"] == "Marina - Town"
    assert run["departs_at"] == "2027-03-01T09:00"
    assert run["capacity"] == 12
    assert run["status"] == "scheduled"
    assert run["seats_booked"] == 0
    assert run["seats_boarded"] == 0
    assert run["seats_available"] == 12
    assert run["occupancy_basis_points"] == 0


def test_schedule_run_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _run(conn, "   ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        _run(conn, departs_at="2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        _run(conn, departs_at="2027-02-30T09:00")
    assert exc.value.code == "invalid_datetime"
    for capacity in (0, -3, True):
        with pytest.raises(ValidationError) as exc:
            _run(conn, capacity=capacity)
        assert exc.value.code == "not_positive"
    assert list_runs(conn) == []


def test_duplicate_run_refused_case_insensitively(conn: sqlite3.Connection) -> None:
    _run(conn)
    with pytest.raises(ConflictError) as exc:
        _run(conn, "marina - town")
    assert exc.value.code == "duplicate_shuttle_run"
    # Another time, or another route at the same time, is fine.
    assert _run(conn, departs_at="2027-03-01T10:00")["id"] == 2
    assert _run(conn, "Marina - Airport")["id"] == 3


def test_cancelled_run_frees_its_slot(conn: sqlite3.Connection) -> None:
    _run(conn)
    cancel_run(conn, ACTOR, 1)
    replacement = _run(conn, capacity=8)
    assert replacement["id"] == 2
    assert replacement["status"] == "scheduled"
    assert replacement["capacity"] == 8


def test_capacity_exact_fill_and_refusal_whole(conn: sqlite3.Connection) -> None:
    _run(conn, capacity=5)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=3, customer_id=1)
    run = get_run(conn, 1)
    assert run["seats_booked"] == 3
    assert run["seats_available"] == 2
    assert run["occupancy_basis_points"] == 6000
    with pytest.raises(ConflictError) as exc:
        book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", seats=3)
    assert exc.value.code == "shuttle_run_full"
    # The refused booking wrote nothing.
    assert [b["passenger_name"] for b in list_bookings(conn)] == ["Ada"]
    book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", seats=2)
    run = get_run(conn, 1)
    assert run["seats_available"] == 0
    assert run["occupancy_basis_points"] == 10000
    with pytest.raises(ConflictError) as exc:
        book_seats(conn, ACTOR, run_id=1, passenger_name="Late")
    assert exc.value.code == "shuttle_run_full"


def test_cancel_booking_frees_seats_for_resale(conn: sqlite3.Connection) -> None:
    _run(conn, capacity=4)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=4)
    cancelled = cancel_booking(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert get_run(conn, 1)["seats_available"] == 4
    book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", seats=4)
    assert get_run(conn, 1)["occupancy_basis_points"] == 10000
    with pytest.raises(StateError) as exc:
        cancel_booking(conn, ACTOR, 1)
    assert exc.value.code == "invalid_shuttle_booking_transition"


def test_book_seats_validation_and_customer_rules(conn: sqlite3.Connection) -> None:
    _run(conn)
    with pytest.raises(ValidationError) as exc:
        book_seats(conn, ACTOR, run_id=1, passenger_name="  ")
    assert exc.value.code == "blank_field"
    for seats in (0, -1, True):
        with pytest.raises(ValidationError) as exc:
            book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=seats)
        assert exc.value.code == "not_positive"
    with pytest.raises(NotFoundError) as exc:
        book_seats(conn, ACTOR, run_id=99, passenger_name="Ada")
    assert exc.value.code == "shuttle_run_not_found"
    with pytest.raises(NotFoundError) as exc:
        book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", customer_id=99)
    assert exc.value.code == "customer_not_found"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", customer_id=2)
    assert exc.value.code == "customer_not_active"
    # Walk-up booking needs no customer record.
    walk_up = book_seats(conn, ACTOR, run_id=1, passenger_name="Walk Up", seats=2)
    assert walk_up["customer_id"] is None
    assert walk_up["customer_name"] is None
    assert walk_up["route"] == "Marina - Town"
    assert walk_up["run_status"] == "scheduled"
    named = book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", customer_id=1)
    assert named["customer_name"] == "Ada Lovelace"


def test_booking_only_on_scheduled_runs(conn: sqlite3.Connection) -> None:
    _run(conn)
    _run(conn, departs_at="2027-03-01T10:00")
    depart_run(conn, ACTOR, 1)
    cancel_run(conn, ACTOR, 2)
    for run_id in (1, 2):
        with pytest.raises(StateError) as exc:
            book_seats(conn, ACTOR, run_id=run_id, passenger_name="Ada")
        assert exc.value.code == "shuttle_run_not_bookable"
    complete_run(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        book_seats(conn, ACTOR, run_id=1, passenger_name="Ada")
    assert exc.value.code == "shuttle_run_not_bookable"


def test_board_booking_and_boarding_closes_at_departure(
    conn: sqlite3.Connection,
) -> None:
    _run(conn)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=2)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", seats=1)
    boarded = board_booking(conn, ACTOR, 1)
    assert boarded["status"] == "boarded"
    run = get_run(conn, 1)
    assert run["seats_booked"] == 3
    assert run["seats_boarded"] == 2
    with pytest.raises(StateError) as exc:
        board_booking(conn, ACTOR, 1)
    assert exc.value.code == "invalid_shuttle_booking_transition"
    # A boarded passenger cannot cancel.
    with pytest.raises(StateError) as exc:
        cancel_booking(conn, ACTOR, 1)
    assert exc.value.code == "invalid_shuttle_booking_transition"
    depart_run(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        board_booking(conn, ACTOR, 2)
    assert exc.value.code == "shuttle_not_boarding"
    assert get_booking(conn, 2)["status"] == "booked"


def test_run_transitions(conn: sqlite3.Connection) -> None:
    _run(conn)
    with pytest.raises(StateError) as exc:
        complete_run(conn, ACTOR, 1)
    assert exc.value.code == "invalid_shuttle_run_transition"
    assert depart_run(conn, ACTOR, 1)["status"] == "departed"
    with pytest.raises(StateError) as exc:
        depart_run(conn, ACTOR, 1)
    assert exc.value.code == "invalid_shuttle_run_transition"
    with pytest.raises(StateError) as exc:
        cancel_run(conn, ACTOR, 1)
    assert exc.value.code == "invalid_shuttle_run_transition"
    assert complete_run(conn, ACTOR, 1)["status"] == "completed"
    with pytest.raises(NotFoundError) as exc:
        depart_run(conn, ACTOR, 99)
    assert exc.value.code == "shuttle_run_not_found"
    with pytest.raises(NotFoundError) as exc:
        get_booking(conn, 99)
    assert exc.value.code == "shuttle_booking_not_found"


def test_cancel_run_cancels_held_bookings(conn: sqlite3.Connection) -> None:
    _run(conn)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=2)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", seats=1)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Alan", seats=1)
    board_booking(conn, ACTOR, 2)
    cancel_booking(conn, ACTOR, 3)
    cancelled = cancel_run(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert cancelled["seats_booked"] == 0
    assert [b["status"] for b in list_bookings(conn)] == [
        "cancelled",
        "cancelled",
        "cancelled",
    ]


def test_list_filters(conn: sqlite3.Connection) -> None:
    _run(conn)
    _run(conn, "Marina - Airport", "2027-03-01T08:00")
    _run(conn, departs_at="2027-03-01T10:00")
    depart_run(conn, ACTOR, 3)
    assert [r["id"] for r in list_runs(conn)] == [2, 1, 3]
    assert [r["id"] for r in list_runs(conn, route="marina - town")] == [1, 3]
    assert [r["id"] for r in list_runs(conn, status="departed")] == [3]
    assert [r["id"] for r in list_runs(conn, limit=2)] == [2, 1]
    with pytest.raises(ValidationError) as exc:
        list_runs(conn, status="flying")
    assert exc.value.code == "invalid_choice"
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", customer_id=1)
    book_seats(conn, ACTOR, run_id=2, passenger_name="Grace", customer_id=2)
    board_booking(conn, ACTOR, 1)
    assert [b["id"] for b in list_bookings(conn)] == [2, 1]
    assert [b["id"] for b in list_bookings(conn, run_id=1)] == [1]
    assert [b["id"] for b in list_bookings(conn, customer_id=2)] == [2]
    assert [b["id"] for b in list_bookings(conn, status="boarded")] == [1]
    with pytest.raises(ValidationError) as exc:
        list_bookings(conn, status="lost")
    assert exc.value.code == "invalid_choice"


def test_shuttle_report_exact(conn: sqlite3.Connection) -> None:
    _run(conn, capacity=10)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=4, customer_id=1)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Grace", seats=2)
    board_booking(conn, ACTOR, 1)
    _run(conn, departs_at="2027-03-01T10:00", capacity=10)
    book_seats(conn, ACTOR, run_id=2, passenger_name="Alan", seats=3)
    depart_run(conn, ACTOR, 2)
    complete_run(conn, ACTOR, 2)
    _run(conn, "Marina - Airport", "2027-03-01T08:00", capacity=8)
    book_seats(conn, ACTOR, run_id=3, passenger_name="Edsger", seats=5)
    cancel_run(conn, ACTOR, 3)
    _run(conn, "Marina - Airport", "2027-03-01T08:00", capacity=8)
    book_seats(conn, ACTOR, run_id=4, passenger_name="Barbara", seats=2)
    assert shuttle_report(conn) == {
        "runs_by_status": {
            "scheduled": 2,
            "departed": 0,
            "cancelled": 1,
            "completed": 1,
        },
        "bookings_by_status": {"booked": 3, "boarded": 1, "cancelled": 1},
        "seats_booked": 11,
        "seats_boarded": 4,
        "capacity_offered": 28,
        "occupancy_basis_points": 3928,
        "by_route": [
            {
                "route": "Marina - Airport",
                "runs": 1,
                "capacity_offered": 8,
                "seats_booked": 2,
                "occupancy_basis_points": 2500,
            },
            {
                "route": "Marina - Town",
                "runs": 2,
                "capacity_offered": 20,
                "seats_booked": 9,
                "occupancy_basis_points": 4500,
            },
        ],
    }


def test_shuttle_report_empty(conn: sqlite3.Connection) -> None:
    assert shuttle_report(conn) == {
        "runs_by_status": {
            "scheduled": 0,
            "departed": 0,
            "cancelled": 0,
            "completed": 0,
        },
        "bookings_by_status": {"booked": 0, "boarded": 0, "cancelled": 0},
        "seats_booked": 0,
        "seats_boarded": 0,
        "capacity_offered": 0,
        "occupancy_basis_points": None,
        "by_route": [],
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _run(conn)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Ada", seats=2, customer_id=1)
    board_booking(conn, ACTOR, 1)
    book_seats(conn, ACTOR, run_id=1, passenger_name="Grace")
    cancel_booking(conn, ACTOR, 2)
    depart_run(conn, ACTOR, 1)
    complete_run(conn, ACTOR, 1)
    _run(conn, departs_at="2027-03-01T11:00")
    book_seats(conn, ACTOR, run_id=2, passenger_name="Alan")
    cancel_run(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'shuttle%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "schedule", "shuttle_run", 1, "Marina - Town 2027-03-01T09:00"),
        (ACTOR, "book", "shuttle_booking", 1, "run 1 seats 2"),
        (ACTOR, "board", "shuttle_booking", 1, "boarded"),
        (ACTOR, "book", "shuttle_booking", 2, "run 1 seats 1"),
        (ACTOR, "cancel", "shuttle_booking", 2, "cancelled"),
        (ACTOR, "depart", "shuttle_run", 1, "departed"),
        (ACTOR, "complete", "shuttle_run", 1, "completed"),
        (ACTOR, "schedule", "shuttle_run", 2, "Marina - Town 2027-03-01T11:00"),
        (ACTOR, "book", "shuttle_booking", 3, "run 2 seats 1"),
        (ACTOR, "cancel", "shuttle_booking", 3, "run cancelled"),
        (ACTOR, "cancel", "shuttle_run", 2, "cancelled"),
    ]
