import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.ferries import (
    SCHEMA_SQL,
    board_ticket,
    book_ticket,
    cancel_ticket,
    cancel_trip,
    complete_trip,
    create_route,
    depart_trip,
    ferry_report,
    get_route,
    get_ticket,
    get_trip,
    list_routes,
    list_tickets,
    list_trips,
    schedule_trip,
    set_route_fare,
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


def _route(
    conn: sqlite3.Connection,
    code: str = "HBR-ISL",
    *,
    capacity: int = 10,
    fare_cents: int = 1200,
) -> dict[str, object]:
    return create_route(
        conn,
        ACTOR,
        code=code,
        origin="Harbour",
        destination="Island",
        capacity=capacity,
        fare_cents=fare_cents,
    )


def _trip(
    conn: sqlite3.Connection,
    *,
    route_id: int = 1,
    departs_at: str = "2027-06-01T09:00",
) -> dict[str, object]:
    return schedule_trip(conn, ACTOR, route_id=route_id, departs_at=departs_at)


def test_route_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    route = _route(conn)
    assert route["code"] == "HBR-ISL"
    assert route["capacity"] == 10
    assert route["fare_cents"] == 1200
    assert get_route(conn, 1)["origin"] == "Harbour"
    _route(conn, "HBR-BAY", capacity=40, fare_cents=800)
    assert [r["code"] for r in list_routes(conn)] == ["HBR-BAY", "HBR-ISL"]
    with pytest.raises(ConflictError) as exc:
        _route(conn)
    assert exc.value.code == "duplicate_ferry_route_code"
    with pytest.raises(ValidationError) as exc:
        create_route(
            conn,
            ACTOR,
            code="LOOP",
            origin="Harbour",
            destination="harbour",
            capacity=5,
            fare_cents=100,
        )
    assert exc.value.code == "same_origin_destination"
    with pytest.raises(ValidationError) as exc:
        _route(conn, "ZERO", capacity=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        _route(conn, "BOOL", capacity=True)  # type: ignore[arg-type]
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        _route(conn, "NEG", fare_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(NotFoundError) as exc:
        get_route(conn, 99)
    assert exc.value.code == "ferry_route_not_found"


def test_schedule_trip_validation(conn: sqlite3.Connection) -> None:
    _route(conn)
    trip = _trip(conn)
    assert trip["status"] == "scheduled"
    assert trip["route_code"] == "HBR-ISL"
    assert trip["seats_sold"] == 0
    assert trip["seats_available"] == 10
    assert trip["revenue_cents"] == 0
    _trip(conn, departs_at="2027-06-01T11:00")
    assert [t["departs_at"] for t in list_trips(conn)] == [
        "2027-06-01T09:00",
        "2027-06-01T11:00",
    ]
    assert len(list_trips(conn, status="scheduled")) == 2
    assert list_trips(conn, status="departed") == []
    with pytest.raises(ConflictError) as exc:
        _trip(conn)
    assert exc.value.code == "duplicate_ferry_trip"
    with pytest.raises(ValidationError) as exc:
        _trip(conn, departs_at="2027-06-01 13:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(NotFoundError) as exc:
        _trip(conn, route_id=99, departs_at="2027-06-01T13:00")
    assert exc.value.code == "ferry_route_not_found"
    with pytest.raises(ValidationError) as exc:
        list_trips(conn, status="flying")
    assert exc.value.code == "invalid_choice"


def test_booking_capacity_boundary_and_cancel_frees_seats(
    conn: sqlite3.Connection,
) -> None:
    _route(conn, capacity=10, fare_cents=1200)
    _trip(conn)
    first = book_ticket(
        conn, ACTOR, trip_id=1, passenger_name="Ada Lovelace", seats=6, customer_id=1
    )
    assert first["fare_cents"] == 7200
    assert first["status"] == "booked"
    assert first["customer_name"] == "Ada Lovelace"
    assert first["route_code"] == "HBR-ISL"
    # Walk-up passenger fills the boat exactly: 6 + 4 = capacity 10.
    second = book_ticket(conn, ACTOR, trip_id=1, passenger_name="Walk Up", seats=4)
    assert second["fare_cents"] == 4800
    assert second["customer_id"] is None
    assert second["customer_name"] is None
    trip = get_trip(conn, 1)
    assert trip["seats_sold"] == 10
    assert trip["seats_available"] == 0
    assert trip["revenue_cents"] == 12000
    with pytest.raises(ConflictError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="One More", seats=1)
    assert exc.value.code == "ferry_trip_full"
    # The refused booking left nothing behind.
    assert len(list_tickets(conn, trip_id=1)) == 2
    cancel_ticket(conn, ACTOR, 2)
    assert get_ticket(conn, 2)["status"] == "cancelled"
    assert get_trip(conn, 1)["seats_available"] == 4
    assert get_trip(conn, 1)["revenue_cents"] == 7200
    # Freed seats can be resold, but never beyond the freed count.
    with pytest.raises(ConflictError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="Too Many", seats=5)
    assert exc.value.code == "ferry_trip_full"
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Grace Hopper", seats=4, customer_id=2)
    assert get_trip(conn, 1)["seats_available"] == 0
    assert [t["id"] for t in list_tickets(conn, customer_id=2)] == [3]
    assert [t["id"] for t in list_tickets(conn, status="cancelled")] == [2]


def test_booking_validation_and_customer_rules(conn: sqlite3.Connection) -> None:
    _route(conn)
    _trip(conn)
    with pytest.raises(ValidationError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="  ", seats=1)
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", seats=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(NotFoundError) as exc:
        book_ticket(conn, ACTOR, trip_id=99, passenger_name="Ada", seats=1)
    assert exc.value.code == "ferry_trip_not_found"
    with pytest.raises(NotFoundError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", customer_id=99)
    assert exc.value.code == "customer_not_found"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="Grace", customer_id=2)
    assert exc.value.code == "customer_not_active"
    assert list_tickets(conn) == []


def test_fare_snapshot_survives_repricing(conn: sqlite3.Connection) -> None:
    _route(conn, fare_cents=1200)
    _trip(conn)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", seats=2)
    set_route_fare(conn, ACTOR, 1, 1500)
    assert get_route(conn, 1)["fare_cents"] == 1500
    assert get_ticket(conn, 1)["fare_cents"] == 2400
    later = book_ticket(conn, ACTOR, trip_id=1, passenger_name="Grace", seats=2)
    assert later["fare_cents"] == 3000
    assert get_trip(conn, 1)["revenue_cents"] == 5400
    with pytest.raises(ValidationError) as exc:
        set_route_fare(conn, ACTOR, 1, -5)
    assert exc.value.code == "negative_value"


def test_board_depart_complete_flow(conn: sqlite3.Connection) -> None:
    _route(conn, capacity=10)
    _trip(conn)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", seats=3)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Grace", seats=2)
    boarded = board_ticket(conn, ACTOR, 1)
    assert boarded["status"] == "boarded"
    assert get_trip(conn, 1)["seats_boarded"] == 3
    assert get_trip(conn, 1)["seats_sold"] == 5
    with pytest.raises(StateError) as exc:
        board_ticket(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_ticket_transition"
    with pytest.raises(StateError) as exc:
        cancel_ticket(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_ticket_transition"
    with pytest.raises(StateError) as exc:
        complete_trip(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_trip_transition"
    assert depart_trip(conn, ACTOR, 1)["status"] == "departed"
    # Boarding and booking both close at departure.
    with pytest.raises(StateError) as exc:
        board_ticket(conn, ACTOR, 2)
    assert exc.value.code == "ferry_trip_not_boarding"
    with pytest.raises(StateError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="Late", seats=1)
    assert exc.value.code == "ferry_trip_not_bookable"
    with pytest.raises(StateError) as exc:
        depart_trip(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_trip_transition"
    with pytest.raises(StateError) as exc:
        cancel_trip(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_trip_transition"
    assert complete_trip(conn, ACTOR, 1)["status"] == "completed"
    with pytest.raises(StateError) as exc:
        complete_trip(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_trip_transition"


def test_cancel_trip_cancels_held_tickets(conn: sqlite3.Connection) -> None:
    _route(conn, capacity=10, fare_cents=1000)
    _trip(conn)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", seats=3)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Grace", seats=2)
    board_ticket(conn, ACTOR, 2)
    cancelled = cancel_trip(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert cancelled["seats_sold"] == 0
    assert cancelled["revenue_cents"] == 0
    assert [t["status"] for t in list_tickets(conn, trip_id=1)] == [
        "cancelled",
        "cancelled",
    ]
    with pytest.raises(StateError) as exc:
        book_ticket(conn, ACTOR, trip_id=1, passenger_name="Late", seats=1)
    assert exc.value.code == "ferry_trip_not_bookable"
    with pytest.raises(StateError) as exc:
        cancel_trip(conn, ACTOR, 1)
    assert exc.value.code == "invalid_ferry_trip_transition"


def test_ferry_report_exact(conn: sqlite3.Connection) -> None:
    assert ferry_report(conn) == {
        "routes": 0,
        "trips_by_status": {
            "scheduled": 0,
            "departed": 0,
            "cancelled": 0,
            "completed": 0,
        },
        "tickets_by_status": {"booked": 0, "boarded": 0, "cancelled": 0},
        "seats_sold": 0,
        "seats_boarded": 0,
        "revenue_cents": 0,
        "capacity_offered": 0,
        "occupancy_basis_points": None,
        "by_route": [],
    }
    _route(conn, capacity=10, fare_cents=1200)
    _route(conn, "HBR-BAY", capacity=40, fare_cents=800)
    _trip(conn)  # route 1, capacity 10
    _trip(conn, departs_at="2027-06-01T11:00")  # route 1 again
    _trip(conn, route_id=2, departs_at="2027-06-01T10:00")  # capacity 40
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", seats=6)
    board_ticket(conn, ACTOR, 1)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Grace", seats=2)
    book_ticket(conn, ACTOR, trip_id=2, passenger_name="Ada", seats=5)
    cancel_ticket(conn, ACTOR, 3)
    book_ticket(conn, ACTOR, trip_id=3, passenger_name="Grace", seats=10)
    depart_trip(conn, ACTOR, 1)
    complete_trip(conn, ACTOR, 1)
    cancel_trip(conn, ACTOR, 2)
    report = ferry_report(conn)
    assert report["routes"] == 2
    assert report["trips_by_status"] == {
        "scheduled": 1,
        "departed": 0,
        "cancelled": 1,
        "completed": 1,
    }
    assert report["tickets_by_status"] == {
        "booked": 2,
        "boarded": 1,
        "cancelled": 1,
    }
    # Held seats: 6 boarded + 2 booked on trip 1, 10 booked on trip 3.
    assert report["seats_sold"] == 18
    assert report["seats_boarded"] == 6
    # Revenue: 8 x 1200 + 10 x 800 = 9600 + 8000.
    assert report["revenue_cents"] == 17600
    # Cancelled trip 2 offers no capacity: 10 + 40.
    assert report["capacity_offered"] == 50
    assert report["occupancy_basis_points"] == 3600  # 18/50 floored
    assert report["by_route"] == [
        {
            "route_code": "HBR-BAY",
            "trips": 1,
            "seats_sold": 10,
            "revenue_cents": 8000,
        },
        {
            "route_code": "HBR-ISL",
            "trips": 1,
            "seats_sold": 8,
            "revenue_cents": 9600,
        },
    ]


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    _route(conn)
    _trip(conn)
    book_ticket(conn, ACTOR, trip_id=1, passenger_name="Ada", seats=2)
    board_ticket(conn, ACTOR, 1)
    depart_trip(conn, ACTOR, 1)
    complete_trip(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity IN ('ferry_route', 'ferry_trip', 'ferry_ticket') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "ferry_route", 1),
        ("schedule", "ferry_trip", 1),
        ("book", "ferry_ticket", 1),
        ("board", "ferry_ticket", 1),
        ("depart", "ferry_trip", 1),
        ("complete", "ferry_trip", 1),
    ]
