import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.parasailing import (
    SCHEMA_SQL,
    board_booking,
    book_seats,
    cancel_booking,
    cancel_slot,
    complete_slot,
    depart_slot,
    get_booking,
    get_slot,
    list_bookings,
    list_slots,
    parasailing_report,
    record_wind,
    schedule_slot,
    set_slot_price,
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


def _slot(
    conn: sqlite3.Connection,
    departs_at: str = "2027-03-01T09:00",
    *,
    capacity: int = 6,
    price_cents: int = 4500,
) -> dict[str, object]:
    return schedule_slot(
        conn, ACTOR, departs_at=departs_at, capacity=capacity, price_cents=price_cents
    )


def test_schedule_slot_starts_empty(conn: sqlite3.Connection) -> None:
    slot = _slot(conn, capacity=8)
    assert slot["id"] == 1
    assert slot["departs_at"] == "2027-03-01T09:00"
    assert slot["capacity"] == 8
    assert slot["price_cents"] == 4500
    assert slot["status"] == "scheduled"
    assert slot["wind_knots"] is None
    assert slot["over_wind_limit"] is False
    assert slot["seats_booked"] == 0
    assert slot["seats_boarded"] == 0
    assert slot["seats_available"] == 8
    assert slot["occupancy_basis_points"] == 0
    assert slot["revenue_cents"] == 0


def test_schedule_slot_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _slot(conn, "2027-03-01 09:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        _slot(conn, "2027-02-30T09:00")
    assert exc.value.code == "invalid_datetime"
    for capacity in (0, -3, True):
        with pytest.raises(ValidationError) as exc:
            _slot(conn, capacity=capacity)
        assert exc.value.code == "not_positive"
    for price in (-1, True):
        with pytest.raises(ValidationError) as exc:
            _slot(conn, price_cents=price)
        assert exc.value.code == "negative_value"
    assert list_slots(conn) == []
    # A free slot is recorded as given, never silently repriced.
    assert _slot(conn, price_cents=0)["price_cents"] == 0


def test_duplicate_slot_refused_until_cancelled(conn: sqlite3.Connection) -> None:
    _slot(conn)
    with pytest.raises(ConflictError) as exc:
        _slot(conn)
    assert exc.value.code == "duplicate_parasail_slot"
    _slot(conn, "2027-03-01T10:00")
    cancel_slot(conn, ACTOR, 1)
    replacement = _slot(conn)
    assert replacement["id"] == 3
    assert [slot["id"] for slot in list_slots(conn)] == [1, 3, 2]
    assert [slot["id"] for slot in list_slots(conn, status="scheduled")] == [3, 2]


def test_book_seats_snapshots_fare(conn: sqlite3.Connection) -> None:
    _slot(conn)
    booking = book_seats(conn, ACTOR, slot_id=1, passenger_name="  Ada  ", seats=2, customer_id=1)
    assert booking["id"] == 1
    assert booking["passenger_name"] == "Ada"
    assert booking["customer_id"] == 1
    assert booking["customer_name"] == "Ada Lovelace"
    assert booking["seats"] == 2
    assert booking["fare_cents"] == 9000
    assert booking["status"] == "booked"
    assert booking["departs_at"] == "2027-03-01T09:00"
    assert booking["slot_status"] == "scheduled"
    # Repricing never rewrites a sold fare; new sales pay the new price.
    set_slot_price(conn, ACTOR, 1, price_cents=5000)
    assert get_booking(conn, 1)["fare_cents"] == 9000
    walk_up = book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace")
    assert walk_up["customer_id"] is None
    assert walk_up["customer_name"] is None
    assert walk_up["fare_cents"] == 5000
    slot = get_slot(conn, 1)
    assert slot["seats_booked"] == 3
    assert slot["seats_available"] == 3
    assert slot["occupancy_basis_points"] == 5000
    assert slot["revenue_cents"] == 14000


def test_book_seats_validation_and_customer_state(conn: sqlite3.Connection) -> None:
    _slot(conn)
    with pytest.raises(ValidationError) as exc:
        book_seats(conn, ACTOR, slot_id=1, passenger_name="   ")
    assert exc.value.code == "blank_field"
    for seats in (0, -2, True):
        with pytest.raises(ValidationError) as exc:
            book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", seats=seats)
        assert exc.value.code == "not_positive"
    with pytest.raises(NotFoundError):
        book_seats(conn, ACTOR, slot_id=99, passenger_name="Ada")
    with pytest.raises(NotFoundError):
        book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", customer_id=99)
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace", customer_id=2)
    assert exc.value.code == "customer_not_active"
    assert list_bookings(conn) == []


def test_capacity_refused_whole_and_freed_by_cancellation(
    conn: sqlite3.Connection,
) -> None:
    _slot(conn, capacity=5)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", seats=3)
    with pytest.raises(ConflictError) as exc:
        book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace", seats=3)
    assert exc.value.code == "parasail_slot_full"
    # The refused booking wrote nothing; the exact remainder still fits.
    assert len(list_bookings(conn)) == 1
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace", seats=2)
    assert get_slot(conn, 1)["occupancy_basis_points"] == 10000
    cancel_booking(conn, ACTOR, 2)
    assert get_slot(conn, 1)["seats_available"] == 2
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Alan", seats=2)
    assert get_slot(conn, 1)["seats_booked"] == 5


def test_wind_limit_gates_departure(conn: sqlite3.Connection) -> None:
    _slot(conn)
    # No reading recorded: the gate has nothing to judge.
    _slot(conn, "2027-03-01T10:00")
    assert depart_slot(conn, ACTOR, 2)["status"] == "departed"
    # Exactly at the limit may still fly.
    record_wind(conn, ACTOR, 1, wind_knots=25)
    slot = get_slot(conn, 1)
    assert slot["wind_knots"] == 25
    assert slot["over_wind_limit"] is False
    # One knot over grounds the slot, and the refusal changes nothing.
    record_wind(conn, ACTOR, 1, wind_knots=26)
    assert get_slot(conn, 1)["over_wind_limit"] is True
    with pytest.raises(StateError) as exc:
        depart_slot(conn, ACTOR, 1)
    assert exc.value.code == "parasail_wind_too_high"
    assert get_slot(conn, 1)["status"] == "scheduled"
    # A calmer later reading replaces the grounding one.
    record_wind(conn, ACTOR, 1, wind_knots=12)
    assert depart_slot(conn, ACTOR, 1)["status"] == "departed"


def test_record_wind_validation_and_state(conn: sqlite3.Connection) -> None:
    _slot(conn)
    for wind in (-1, True):
        with pytest.raises(ValidationError) as exc:
            record_wind(conn, ACTOR, 1, wind_knots=wind)
        assert exc.value.code == "negative_value"
    assert get_slot(conn, 1)["wind_knots"] is None
    depart_slot(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        record_wind(conn, ACTOR, 1, wind_knots=10)
    assert exc.value.code == "parasail_slot_not_scheduled"
    with pytest.raises(StateError) as exc:
        set_slot_price(conn, ACTOR, 1, price_cents=100)
    assert exc.value.code == "parasail_slot_not_scheduled"


def test_slot_transitions(conn: sqlite3.Connection) -> None:
    _slot(conn)
    with pytest.raises(StateError) as exc:
        complete_slot(conn, ACTOR, 1)
    assert exc.value.code == "invalid_parasail_slot_transition"
    depart_slot(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        depart_slot(conn, ACTOR, 1)
    assert exc.value.code == "invalid_parasail_slot_transition"
    with pytest.raises(StateError) as exc:
        cancel_slot(conn, ACTOR, 1)
    assert exc.value.code == "invalid_parasail_slot_transition"
    with pytest.raises(StateError) as exc:
        book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada")
    assert exc.value.code == "parasail_slot_not_bookable"
    assert complete_slot(conn, ACTOR, 1)["status"] == "completed"
    with pytest.raises(NotFoundError):
        get_slot(conn, 99)


def test_boarding_and_booking_transitions(conn: sqlite3.Connection) -> None:
    _slot(conn)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", seats=2)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace")
    boarded = board_booking(conn, ACTOR, 1)
    assert boarded["status"] == "boarded"
    assert get_slot(conn, 1)["seats_boarded"] == 2
    with pytest.raises(StateError) as exc:
        board_booking(conn, ACTOR, 1)
    assert exc.value.code == "invalid_parasail_booking_transition"
    with pytest.raises(StateError) as exc:
        cancel_booking(conn, ACTOR, 1)
    assert exc.value.code == "invalid_parasail_booking_transition"
    depart_slot(conn, ACTOR, 1)
    # Boarding closed at departure; the unboarded booking stays booked.
    with pytest.raises(StateError) as exc:
        board_booking(conn, ACTOR, 2)
    assert exc.value.code == "parasail_not_boarding"
    assert get_booking(conn, 2)["status"] == "booked"
    with pytest.raises(NotFoundError):
        get_booking(conn, 99)


def test_cancel_slot_cancels_held_bookings(conn: sqlite3.Connection) -> None:
    _slot(conn)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", seats=2)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace")
    board_booking(conn, ACTOR, 2)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Alan")
    cancel_booking(conn, ACTOR, 3)
    slot = cancel_slot(conn, ACTOR, 1)
    assert slot["status"] == "cancelled"
    assert slot["seats_booked"] == 0
    assert slot["revenue_cents"] == 0
    assert [booking["status"] for booking in list_bookings(conn)] == [
        "cancelled",
        "cancelled",
        "cancelled",
    ]
    with pytest.raises(StateError) as exc:
        book_seats(conn, ACTOR, slot_id=1, passenger_name="Edsger")
    assert exc.value.code == "parasail_slot_not_bookable"


def test_list_bookings_filters(conn: sqlite3.Connection) -> None:
    _slot(conn)
    _slot(conn, "2027-03-01T10:00")
    book_seats(conn, ACTOR, slot_id=2, passenger_name="Grace", customer_id=2)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", customer_id=1)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Walk-up")
    cancel_booking(conn, ACTOR, 3)
    assert [booking["id"] for booking in list_bookings(conn)] == [2, 3, 1]
    assert [booking["id"] for booking in list_bookings(conn, slot_id=1)] == [2, 3]
    assert [booking["id"] for booking in list_bookings(conn, customer_id=2)] == [1]
    assert [booking["id"] for booking in list_bookings(conn, status="cancelled")] == [3]
    with pytest.raises(ValidationError) as exc:
        list_bookings(conn, status="flying")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        list_slots(conn, status="flying")
    assert exc.value.code == "invalid_choice"


def test_report_exact(conn: sqlite3.Connection) -> None:
    _slot(conn, capacity=6, price_cents=4500)
    _slot(conn, "2027-03-01T10:00", capacity=4, price_cents=3000)
    _slot(conn, "2027-03-01T11:00", capacity=10, price_cents=2000)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", seats=2)
    board_booking(conn, ACTOR, 1)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace")
    book_seats(conn, ACTOR, slot_id=2, passenger_name="Alan", seats=2)
    cancel_booking(conn, ACTOR, 3)
    book_seats(conn, ACTOR, slot_id=3, passenger_name="Edsger", seats=5)
    cancel_slot(conn, ACTOR, 3)
    record_wind(conn, ACTOR, 2, wind_knots=30)
    depart_slot(conn, ACTOR, 1)
    complete_slot(conn, ACTOR, 1)
    assert parasailing_report(conn) == {
        "slots_by_status": {
            "scheduled": 1,
            "departed": 0,
            "cancelled": 1,
            "completed": 1,
        },
        "bookings_by_status": {"booked": 1, "boarded": 1, "cancelled": 2},
        "seats_booked": 3,
        "seats_boarded": 2,
        "capacity_offered": 10,
        "occupancy_basis_points": 3000,
        "revenue_cents": 13500,
        "slots_over_wind_limit": 1,
    }


def test_report_empty(conn: sqlite3.Connection) -> None:
    assert parasailing_report(conn) == {
        "slots_by_status": {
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
        "revenue_cents": 0,
        "slots_over_wind_limit": 0,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _slot(conn)
    record_wind(conn, ACTOR, 1, wind_knots=14)
    set_slot_price(conn, ACTOR, 1, price_cents=5000)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Ada", seats=2, customer_id=1)
    board_booking(conn, ACTOR, 1)
    book_seats(conn, ACTOR, slot_id=1, passenger_name="Grace")
    cancel_booking(conn, ACTOR, 2)
    depart_slot(conn, ACTOR, 1)
    complete_slot(conn, ACTOR, 1)
    _slot(conn, "2027-03-01T11:00")
    book_seats(conn, ACTOR, slot_id=2, passenger_name="Alan")
    cancel_slot(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity LIKE 'parasail%' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "schedule", "parasail_slot", 1, "2027-03-01T09:00"),
        (ACTOR, "wind", "parasail_slot", 1, "14 knots"),
        (ACTOR, "price", "parasail_slot", 1, "5000"),
        (ACTOR, "book", "parasail_booking", 1, "slot 1 seats 2 fare 10000"),
        (ACTOR, "board", "parasail_booking", 1, "boarded"),
        (ACTOR, "book", "parasail_booking", 2, "slot 1 seats 1 fare 5000"),
        (ACTOR, "cancel", "parasail_booking", 2, "cancelled"),
        (ACTOR, "depart", "parasail_slot", 1, "departed"),
        (ACTOR, "complete", "parasail_slot", 1, "completed"),
        (ACTOR, "schedule", "parasail_slot", 2, "2027-03-01T11:00"),
        (ACTOR, "book", "parasail_booking", 3, "slot 2 seats 1 fare 4500"),
        (ACTOR, "cancel", "parasail_booking", 3, "slot cancelled"),
        (ACTOR, "cancel", "parasail_slot", 2, "cancelled"),
    ]
