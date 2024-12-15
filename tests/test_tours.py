import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from moorwise.tours import (
    SCHEMA_SQL,
    board_ticket,
    book_ticket,
    cancel_departure,
    cancel_ticket,
    complete_departure,
    create_tour,
    depart_departure,
    get_departure,
    get_ticket,
    get_tour,
    list_departures,
    list_tickets,
    list_tours,
    schedule_departure,
    set_tour_price,
    tour_report,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def _tour(
    conn: sqlite3.Connection,
    code: str = "HBR-SUNSET",
    *,
    duration_minutes: int = 90,
    capacity: int = 10,
    price_cents: int = 2500,
) -> dict[str, object]:
    return create_tour(
        conn,
        ACTOR,
        code=code,
        name="Sunset harbour tour",
        duration_minutes=duration_minutes,
        capacity=capacity,
        price_cents=price_cents,
    )


def _departure(
    conn: sqlite3.Connection,
    *,
    tour_id: int = 1,
    departs_at: str = "2027-06-01T18:00",
) -> dict[str, object]:
    return schedule_departure(conn, ACTOR, tour_id=tour_id, departs_at=departs_at)


def test_tour_creation_defaults_and_validation(conn: sqlite3.Connection) -> None:
    tour = _tour(conn)
    assert tour["code"] == "HBR-SUNSET"
    assert tour["duration_minutes"] == 90
    assert tour["capacity"] == 10
    assert tour["price_cents"] == 2500
    assert get_tour(conn, 1)["name"] == "Sunset harbour tour"
    _tour(conn, "HBR-DAWN", duration_minutes=60, capacity=40, price_cents=1500)
    assert [t["code"] for t in list_tours(conn)] == ["HBR-DAWN", "HBR-SUNSET"]
    with pytest.raises(ConflictError) as exc:
        _tour(conn)
    assert exc.value.code == "duplicate_tour_code"
    with pytest.raises(ValidationError) as exc:
        _tour(conn, "ZERO", duration_minutes=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        _tour(conn, "BOOL", capacity=True)  # type: ignore[arg-type]
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        _tour(conn, "NEG", price_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(NotFoundError) as exc:
        get_tour(conn, 99)
    assert exc.value.code == "tour_not_found"


def test_schedule_departure_overlap_rules(conn: sqlite3.Connection) -> None:
    _tour(conn)  # 90 minutes
    departure = _departure(conn)
    assert departure["status"] == "scheduled"
    assert departure["tour_code"] == "HBR-SUNSET"
    assert departure["returns_at"] == "2027-06-01T19:30"
    assert departure["seats_sold"] == 0
    assert departure["seats_available"] == 10
    assert departure["revenue_cents"] == 0
    with pytest.raises(ConflictError) as exc:
        _departure(conn)
    assert exc.value.code == "duplicate_tour_departure"
    # 19:29 starts one minute before the first sailing returns.
    with pytest.raises(ConflictError) as exc:
        _departure(conn, departs_at="2027-06-01T19:29")
    assert exc.value.code == "tour_departure_overlap"
    # Exactly at return time is allowed (half-open interval).
    _departure(conn, departs_at="2027-06-01T19:30")
    assert [d["departs_at"] for d in list_departures(conn)] == [
        "2027-06-01T18:00",
        "2027-06-01T19:30",
    ]
    assert len(list_departures(conn, status="scheduled")) == 2
    assert list_departures(conn, status="departed") == []
    # A cancelled departure frees its slot for rescheduling.
    cancel_departure(conn, ACTOR, 2)
    _departure(conn, departs_at="2027-06-01T19:30")
    with pytest.raises(ValidationError) as exc:
        _departure(conn, departs_at="2027-06-01 21:30")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(NotFoundError) as exc:
        get_departure(conn, 99)
    assert exc.value.code == "tour_departure_not_found"


def test_booking_capacity_and_snapshot(conn: sqlite3.Connection) -> None:
    _tour(conn, capacity=10, price_cents=2500)
    _departure(conn)
    ticket = book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ada", seats=6, customer_id=1)
    assert ticket["fare_cents"] == 15000  # 6 x 2500 snapshot
    assert ticket["customer_name"] == "Ada Lovelace"
    assert ticket["tour_code"] == "HBR-SUNSET"
    assert get_departure(conn, 1)["seats_available"] == 4
    # Five seats cannot fit in the four remaining; refused whole.
    with pytest.raises(ConflictError) as exc:
        book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=5)
    assert exc.value.code == "tour_departure_full"
    assert get_departure(conn, 1)["seats_sold"] == 6
    # Exact fill is allowed; walk-up has no customer record.
    walk_up = book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=4)
    assert walk_up["customer_id"] is None
    assert walk_up["customer_name"] is None
    assert get_departure(conn, 1)["seats_available"] == 0
    # Repricing never rewrites sold tickets, only new sales.
    cancel_ticket(conn, ACTOR, 2)
    set_tour_price(conn, ACTOR, 1, 3000)
    repriced = book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=2)
    assert repriced["fare_cents"] == 6000  # 2 x 3000
    assert get_ticket(conn, 1)["fare_cents"] == 15000
    assert get_departure(conn, 1)["revenue_cents"] == 21000
    assert [t["id"] for t in list_tickets(conn, status="booked")] == [1, 3]
    assert [t["id"] for t in list_tickets(conn, customer_id=1)] == [1]
    with pytest.raises(ValidationError) as exc:
        book_ticket(conn, ACTOR, departure_id=1, passenger_name="  ", seats=1)
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ada", seats=0)
    assert exc.value.code == "not_positive"


def test_booking_requires_active_customer(conn: sqlite3.Connection) -> None:
    _tour(conn)
    _departure(conn)
    set_customer_status(conn, ACTOR, 2, "closed")
    with pytest.raises(StateError) as exc:
        book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=1, customer_id=2)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError):
        book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ghost", seats=1, customer_id=99)


def test_departure_and_ticket_transitions(conn: sqlite3.Connection) -> None:
    _tour(conn)
    _departure(conn)
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ada", seats=2)
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=1)
    boarded = board_ticket(conn, ACTOR, 1)
    assert boarded["status"] == "boarded"
    with pytest.raises(StateError) as exc:
        board_ticket(conn, ACTOR, 1)
    assert exc.value.code == "invalid_tour_ticket_transition"
    with pytest.raises(StateError) as exc:
        cancel_ticket(conn, ACTOR, 1)  # boarded seats cannot cancel
    assert exc.value.code == "invalid_tour_ticket_transition"
    with pytest.raises(StateError) as exc:
        complete_departure(conn, ACTOR, 1)  # must depart first
    assert exc.value.code == "invalid_tour_departure_transition"
    depart_departure(conn, ACTOR, 1)
    # Boarding and booking both close once the tour sails.
    with pytest.raises(StateError) as exc:
        board_ticket(conn, ACTOR, 2)
    assert exc.value.code == "tour_departure_not_boarding"
    with pytest.raises(StateError) as exc:
        book_ticket(conn, ACTOR, departure_id=1, passenger_name="Late", seats=1)
    assert exc.value.code == "tour_departure_not_bookable"
    with pytest.raises(StateError) as exc:
        cancel_departure(conn, ACTOR, 1)  # already departed
    assert exc.value.code == "invalid_tour_departure_transition"
    completed = complete_departure(conn, ACTOR, 1)
    assert completed["status"] == "completed"
    assert completed["seats_boarded"] == 2


def test_cancel_departure_cancels_held_tickets(conn: sqlite3.Connection) -> None:
    _tour(conn)
    _departure(conn)
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ada", seats=3)
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=2)
    board_ticket(conn, ACTOR, 1)
    cancelled = cancel_departure(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert cancelled["seats_sold"] == 0
    assert cancelled["revenue_cents"] == 0
    assert [t["status"] for t in list_tickets(conn)] == ["cancelled", "cancelled"]


def test_tour_report_exact(conn: sqlite3.Connection) -> None:
    assert tour_report(conn) == {
        "tours": 0,
        "departures_by_status": {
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
        "by_tour": [],
    }
    _tour(conn, capacity=10, price_cents=2500)
    _tour(conn, "HBR-DAWN", duration_minutes=60, capacity=40, price_cents=1500)
    _departure(conn)  # tour 1, capacity 10
    _departure(conn, departs_at="2027-06-01T19:30")  # tour 1 again
    _departure(conn, tour_id=2, departs_at="2027-06-01T06:00")  # capacity 40
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ada", seats=6)
    board_ticket(conn, ACTOR, 1)
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Grace", seats=2)
    book_ticket(conn, ACTOR, departure_id=2, passenger_name="Ada", seats=5)
    cancel_ticket(conn, ACTOR, 3)
    book_ticket(conn, ACTOR, departure_id=3, passenger_name="Grace", seats=10)
    depart_departure(conn, ACTOR, 1)
    complete_departure(conn, ACTOR, 1)
    cancel_departure(conn, ACTOR, 2)
    report = tour_report(conn)
    assert report["tours"] == 2
    assert report["departures_by_status"] == {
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
    # Held seats: 6 boarded + 2 booked on departure 1, 10 booked on 3.
    assert report["seats_sold"] == 18
    assert report["seats_boarded"] == 6
    # Revenue: 8 x 2500 + 10 x 1500 = 20000 + 15000.
    assert report["revenue_cents"] == 35000
    # Cancelled departure 2 offers no capacity: 10 + 40.
    assert report["capacity_offered"] == 50
    assert report["occupancy_basis_points"] == 3600  # 18/50 floored
    assert report["by_tour"] == [
        {
            "tour_code": "HBR-DAWN",
            "departures": 1,
            "seats_sold": 10,
            "revenue_cents": 15000,
        },
        {
            "tour_code": "HBR-SUNSET",
            "departures": 1,
            "seats_sold": 8,
            "revenue_cents": 20000,
        },
    ]


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    _tour(conn)
    _departure(conn)
    book_ticket(conn, ACTOR, departure_id=1, passenger_name="Ada", seats=2)
    board_ticket(conn, ACTOR, 1)
    depart_departure(conn, ACTOR, 1)
    complete_departure(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity IN ('tour', 'tour_departure', 'tour_ticket') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "tour", 1),
        ("schedule", "tour_departure", 1),
        ("book", "tour_ticket", 1),
        ("board", "tour_ticket", 1),
        ("depart", "tour_departure", 1),
        ("complete", "tour_departure", 1),
    ]
