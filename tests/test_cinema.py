import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from harborlog.cinema import (
    add_room,
    admit_booking,
    book_seats,
    cancel_booking,
    cancel_screening,
    complete_screening,
    get_booking,
    get_screening,
    list_bookings,
    list_rooms,
    list_screenings,
    reprice_room,
    schedule_screening,
    set_room_status,
    start_screening,
)
from harborlog.cinema_reports import cinema_report, invoice_booking
from harborlog.errors import ConflictError, StateError, ValidationError
from harborlog.registry import create_customer, set_customer_status
from harborlog.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    yield connection
    connection.close()


def _room(conn: sqlite3.Connection, capacity: int = 10, ticket: int = 1500) -> int:
    room = add_room(
        conn,
        ACTOR,
        code="scr1",
        name="Screen One",
        capacity=capacity,
        ticket_cents=ticket,
        format="imax",
        accessible_seats=2,
    )
    return int(room["id"])  # type: ignore[arg-type]


def _screening(conn: sqlite3.Connection, room_id: int, starts: str = "2027-03-01T19:00") -> int:
    screening = schedule_screening(
        conn,
        ACTOR,
        room_id=room_id,
        film_title="Harbour Lights",
        starts_at=starts,
        runtime_minutes=120,
    )
    return int(screening["id"])  # type: ignore[arg-type]


def test_room_crud_and_duplicate_code(conn: sqlite3.Connection) -> None:
    _room(conn)
    assert list_rooms(conn)[0]["code"] == "SCR1"
    assert list_rooms(conn, format="imax")[0]["accessible_seats"] == 2
    assert list_rooms(conn, format="3d") == []
    with pytest.raises(ConflictError) as exc:
        add_room(conn, ACTOR, code="SCR1", name="Copy", capacity=4, ticket_cents=900)
    assert exc.value.code == "duplicate_cinema_room_code"
    with pytest.raises(ValidationError) as exc:
        add_room(
            conn, ACTOR, code="SCR2", name="Bad", capacity=4, ticket_cents=900, accessible_seats=5
        )
    assert exc.value.code == "accessible_seats_exceed_capacity"
    with pytest.raises(ValidationError):
        add_room(conn, ACTOR, code="SCR2", name="Bad", capacity=0, ticket_cents=900)


def test_screening_snapshots_and_room_window(conn: sqlite3.Connection) -> None:
    room_id = _room(conn)
    screening_id = _screening(conn, room_id)
    screening = get_screening(conn, screening_id)
    assert screening["capacity"] == 10 and screening["ticket_cents"] == 1500
    assert screening["format"] == "imax" and screening["accessible_seats"] == 2
    assert screening["ends_at"] == "2027-03-01T21:00"
    reprice_room(conn, ACTOR, room_id, 1800)
    assert get_screening(conn, screening_id)["ticket_cents"] == 1500
    with pytest.raises(ConflictError) as exc:
        _screening(conn, room_id, "2027-03-01T20:00")
    assert exc.value.code == "cinema_room_busy"
    # Starting exactly when the previous film ends is allowed.
    _screening(conn, room_id, "2027-03-01T21:00")
    assert len(list_screenings(conn, room_id=room_id)) == 2
    with pytest.raises(ValidationError) as exc:
        schedule_screening(
            conn,
            ACTOR,
            room_id=room_id,
            film_title="Marathon",
            starts_at="2027-03-02T19:00",
            runtime_minutes=361,
        )
    assert exc.value.code == "cinema_film_too_long"


def test_seat_capacity_and_accessible_subset(conn: sqlite3.Connection) -> None:
    screening_id = _screening(conn, _room(conn, capacity=4))
    booking = book_seats(
        conn,
        ACTOR,
        screening_id=screening_id,
        guest_name="Ana",
        seats=3,
        accessible_seats=2,
        customer_id=1,
    )
    assert booking["fare_cents"] == 4500
    screening = get_screening(conn, screening_id)
    assert screening["seats_available"] == 1 and screening["accessible_available"] == 0
    assert screening["occupancy_basis_points"] == 7500
    # One seat is left, but no accessible seat is.
    with pytest.raises(ConflictError) as exc:
        book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Ben", accessible_seats=1)
    assert exc.value.code == "cinema_accessible_seats_full"
    with pytest.raises(ConflictError) as exc:
        book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Ben", seats=2)
    assert exc.value.code == "cinema_screening_full"
    # Exact fill, then cancelling frees the seat again.
    walk_up = book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Ben")
    assert get_screening(conn, screening_id)["seats_available"] == 0
    cancel_booking(conn, ACTOR, int(walk_up["id"]))  # type: ignore[arg-type]
    assert get_screening(conn, screening_id)["seats_available"] == 1
    with pytest.raises(ValidationError) as exc:
        book_seats(
            conn, ACTOR, screening_id=screening_id, guest_name="Cy", seats=1, accessible_seats=2
        )
    assert exc.value.code == "accessible_seats_exceed_seats"


def test_admission_lifecycle_and_cancel_cascade(conn: sqlite3.Connection) -> None:
    screening_id = _screening(conn, _room(conn))
    first = book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Ana", seats=2)
    second = book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Ben")
    admitted = admit_booking(conn, ACTOR, int(first["id"]))  # type: ignore[arg-type]
    assert admitted["status"] == "admitted"
    with pytest.raises(StateError):
        cancel_booking(conn, ACTOR, int(first["id"]))  # type: ignore[arg-type]
    start_screening(conn, ACTOR, screening_id)
    with pytest.raises(StateError) as exc:
        admit_booking(conn, ACTOR, int(second["id"]))  # type: ignore[arg-type]
    assert exc.value.code == "cinema_not_admitting"
    with pytest.raises(StateError):
        book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Cy")
    completed = complete_screening(conn, ACTOR, screening_id)
    assert completed["status"] == "completed" and completed["seats_admitted"] == 2
    # Cancelling a screening cancels every booking still holding seats.
    other = _screening(conn, 1, "2027-03-01T21:00")
    held = book_seats(conn, ACTOR, screening_id=other, guest_name="Dee", seats=2)
    cancelled = cancel_screening(conn, ACTOR, other)
    assert cancelled["status"] == "cancelled" and cancelled["seats_booked"] == 0
    assert get_booking(conn, int(held["id"]))["status"] == "cancelled"  # type: ignore[arg-type]


def test_invoice_once_named_only(conn: sqlite3.Connection) -> None:
    screening_id = _screening(conn, _room(conn))
    named = book_seats(
        conn, ACTOR, screening_id=screening_id, guest_name="Ana", seats=2, customer_id=1
    )
    invoiced = invoice_booking(conn, ACTOR, int(named["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert invoiced["invoiced_invoice_id"] is not None
    with pytest.raises(StateError) as exc:
        invoice_booking(conn, ACTOR, int(named["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert exc.value.code == "cinema_booking_already_invoiced"
    walk_up = book_seats(conn, ACTOR, screening_id=screening_id, guest_name="Ben")
    with pytest.raises(StateError) as exc:
        invoice_booking(conn, ACTOR, int(walk_up["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert exc.value.code == "cinema_booking_has_no_customer"
    cancel_booking(conn, ACTOR, int(walk_up["id"]))  # type: ignore[arg-type]
    with pytest.raises(StateError) as exc:
        invoice_booking(conn, ACTOR, int(walk_up["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    assert exc.value.code == "cinema_booking_cancelled"
    assert len(list_bookings(conn, customer_id=1)) == 1


def test_room_status_guard_and_suspended_customer(conn: sqlite3.Connection) -> None:
    room_id = _room(conn)
    screening_id = _screening(conn, room_id)
    with pytest.raises(StateError) as exc:
        set_room_status(conn, ACTOR, room_id, "maintenance", now=datetime(2027, 3, 1, 12, 0))
    assert exc.value.code == "cinema_room_has_screenings"
    cancel_screening(conn, ACTOR, screening_id)
    room = set_room_status(conn, ACTOR, room_id, "maintenance", now=datetime(2027, 3, 1, 12, 0))
    assert room["status"] == "maintenance"
    with pytest.raises(StateError) as exc:
        _screening(conn, room_id, "2027-03-02T19:00")
    assert exc.value.code == "cinema_room_not_available"
    set_room_status(conn, ACTOR, room_id, "available")
    other = _screening(conn, room_id, "2027-03-02T19:00")
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError):
        book_seats(conn, ACTOR, screening_id=other, guest_name="Ana", customer_id=1)


def test_report(conn: sqlite3.Connection) -> None:
    screening_id = _screening(conn, _room(conn, capacity=10))
    named = book_seats(
        conn,
        ACTOR,
        screening_id=screening_id,
        guest_name="Ana",
        seats=4,
        accessible_seats=1,
        customer_id=1,
    )
    admit_booking(conn, ACTOR, int(named["id"]))  # type: ignore[arg-type]
    invoice_booking(conn, ACTOR, int(named["id"]), due_date="2027-03-15")  # type: ignore[arg-type]
    report = cinema_report(conn)
    assert report["rooms_by_format"] == {"standard": 0, "3d": 0, "imax": 1}
    assert report["screenings_by_status"]["scheduled"] == 1  # type: ignore[index]
    assert report["seats_booked"] == 4 and report["seats_admitted"] == 4
    assert report["accessible_seats_booked"] == 1
    assert report["capacity_offered"] == 10
    assert report["occupancy_basis_points"] == 4000
    assert report["revenue_cents"] == 6000 and report["invoiced_cents"] == 6000
