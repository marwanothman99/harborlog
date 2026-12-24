import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from harborlog.errors import ConflictError, StateError, ValidationError
from harborlog.registry import create_customer, set_customer_status
from harborlog.store import connect
from harborlog.watertaxi import (
    add_boat,
    board_booking,
    book_seats,
    cancel_booking,
    cancel_trip,
    complete_trip,
    depart_trip,
    get_booking,
    get_trip,
    invoice_booking,
    list_boats,
    list_bookings,
    list_trips,
    reprice_boat,
    schedule_trip,
    set_boat_status,
    taxi_report,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    yield connection
    connection.close()


def _boat(conn: sqlite3.Connection, capacity: int = 6, fare: int = 1200) -> int:
    boat = add_boat(conn, ACTOR, code="wt1", name="Taxi One", capacity=capacity, fare_cents=fare)
    return int(boat["id"])  # type: ignore[arg-type]


def _trip(conn: sqlite3.Connection, boat_id: int, departs: str = "2027-03-01T09:00") -> int:
    trip = schedule_trip(
        conn,
        ACTOR,
        boat_id=boat_id,
        from_pier="Marina",
        to_pier="Old Town",
        departs_at=departs,
        duration_minutes=25,
    )
    return int(trip["id"])  # type: ignore[arg-type]


def test_boat_crud_and_duplicate_code(conn: sqlite3.Connection) -> None:
    _boat(conn)
    assert list_boats(conn)[0]["code"] == "WT1"
    with pytest.raises(ConflictError) as exc:
        add_boat(conn, ACTOR, code="WT1", name="Copy", capacity=4, fare_cents=900)
    assert exc.value.code == "duplicate_taxi_boat_code"
    with pytest.raises(ValidationError):
        add_boat(conn, ACTOR, code="WT2", name="Bad", capacity=0, fare_cents=900)


def test_trip_snapshots_and_boat_window(conn: sqlite3.Connection) -> None:
    boat_id = _boat(conn)
    trip_id = _trip(conn, boat_id)
    trip = get_trip(conn, trip_id)
    assert trip["capacity"] == 6 and trip["fare_cents"] == 1200
    assert trip["arrives_at"] == "2027-03-01T09:25"
    reprice_boat(conn, ACTOR, boat_id, 1500)
    assert get_trip(conn, trip_id)["fare_cents"] == 1200
    with pytest.raises(ConflictError) as exc:
        _trip(conn, boat_id, "2027-03-01T09:10")
    assert exc.value.code == "taxi_boat_busy"
    # Touching the arrival minute is allowed.
    _trip(conn, boat_id, "2027-03-01T09:25")
    assert len(list_trips(conn, boat_id=boat_id)) == 2


def test_trip_validation(conn: sqlite3.Connection) -> None:
    boat_id = _boat(conn)
    with pytest.raises(ValidationError) as exc:
        schedule_trip(
            conn,
            ACTOR,
            boat_id=boat_id,
            from_pier="Marina",
            to_pier="marina",
            departs_at="2027-03-01T09:00",
            duration_minutes=25,
        )
    assert exc.value.code == "taxi_same_pier"
    with pytest.raises(ValidationError) as exc:
        schedule_trip(
            conn,
            ACTOR,
            boat_id=boat_id,
            from_pier="Marina",
            to_pier="Old Town",
            departs_at="2027-03-01T09:00",
            duration_minutes=241,
        )
    assert exc.value.code == "taxi_trip_too_long"
    set_boat_status(conn, ACTOR, boat_id, "maintenance")
    with pytest.raises(StateError) as exc:
        _trip(conn, boat_id)
    assert exc.value.code == "taxi_boat_not_available"


def test_seat_capacity_exact_fill_and_cancel_frees(conn: sqlite3.Connection) -> None:
    trip_id = _trip(conn, _boat(conn, capacity=4))
    first = book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ana", seats=3)
    assert first["fare_cents"] == 3600
    with pytest.raises(ConflictError) as exc:
        book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ben", seats=2)
    assert exc.value.code == "taxi_trip_full"
    book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ben", seats=1)
    assert get_trip(conn, trip_id)["seats_available"] == 0
    cancel_booking(conn, ACTOR, int(first["id"]))  # type: ignore[arg-type]
    assert get_trip(conn, trip_id)["seats_available"] == 3
    assert len(list_bookings(conn, trip_id=trip_id, status="booked")) == 1


def test_board_depart_complete_and_cancel_cascade(conn: sqlite3.Connection) -> None:
    boat_id = _boat(conn)
    trip_id = _trip(conn, boat_id)
    booking = book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ana", seats=2)
    board_booking(conn, ACTOR, int(booking["id"]))  # type: ignore[arg-type]
    depart_trip(conn, ACTOR, trip_id)
    with pytest.raises(StateError):
        cancel_booking(conn, ACTOR, int(booking["id"]))  # type: ignore[arg-type]
    complete_trip(conn, ACTOR, trip_id)
    assert get_trip(conn, trip_id)["status"] == "completed"

    other = _trip(conn, boat_id, "2027-03-01T11:00")
    held = book_seats(conn, ACTOR, trip_id=other, passenger_name="Ben")
    cancel_trip(conn, ACTOR, other)
    assert get_booking(conn, int(held["id"]))["status"] == "cancelled"  # type: ignore[arg-type]
    # The cancelled window is free again.
    _trip(conn, boat_id, "2027-03-01T11:00")


def test_invoice_once_named_only(conn: sqlite3.Connection) -> None:
    trip_id = _trip(conn, _boat(conn))
    named = book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ana", seats=2, customer_id=1)
    invoiced = invoice_booking(conn, ACTOR, int(named["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert invoiced["invoice_id"] is not None
    with pytest.raises(StateError) as exc:
        invoice_booking(conn, ACTOR, int(named["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert exc.value.code == "taxi_booking_already_invoiced"
    walkup = book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ben")
    with pytest.raises(StateError) as exc:
        invoice_booking(conn, ACTOR, int(walkup["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert exc.value.code == "taxi_booking_has_no_customer"


def test_inactive_customer_and_zero_fare(conn: sqlite3.Connection) -> None:
    trip_id = _trip(conn, _boat(conn, fare=0))
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError):
        book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ana", customer_id=1)
    set_customer_status(conn, ACTOR, 1, "active")
    free = book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ana", customer_id=1)
    with pytest.raises(StateError) as exc:
        invoice_booking(conn, ACTOR, int(free["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert exc.value.code == "no_taxi_fare"


def test_boat_status_guard_and_report(conn: sqlite3.Connection) -> None:
    boat_id = _boat(conn)
    trip_id = _trip(conn, boat_id)
    with pytest.raises(StateError) as exc:
        set_boat_status(conn, ACTOR, boat_id, "retired", now=datetime(2027, 3, 1, 8, 0))
    assert exc.value.code == "taxi_boat_has_trips"
    book_seats(conn, ACTOR, trip_id=trip_id, passenger_name="Ana", seats=3, customer_id=1)
    report = taxi_report(conn)
    assert report["seats_booked"] == 3
    assert report["capacity_offered"] == 6
    assert report["occupancy_basis_points"] == 5000
    assert report["revenue_cents"] == 3600
    assert report["invoiced_cents"] == 0
