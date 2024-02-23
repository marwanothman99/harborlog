import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.charters import (
    SCHEMA_SQL,
    book_charter,
    charters_report,
    create_boat,
    get_boat,
    invoice_booking,
    list_bookings,
    set_boat_status,
    transition_booking,
)
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def seeded() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2027-12-31",
    )
    create_boat(
        connection, ACTOR, vessel_id=1, hourly_cents=15000, max_guests=8, captain_required=True
    )
    yield connection
    connection.close()


def _book(
    conn: sqlite3.Connection,
    start: str,
    end: str,
    guests: int = 6,
    captain_name: str = "Sam Skipper",
) -> dict[str, object]:
    return book_charter(
        conn,
        ACTOR,
        boat_id=1,
        customer_id=1,
        starts_at=start,
        ends_at=end,
        guests=guests,
        captain_name=captain_name,
    )


def test_quote_rounds_up_to_started_hours(seeded: sqlite3.Connection) -> None:
    booking = _book(seeded, "2027-06-01T09:00", "2027-06-01T10:30")
    assert booking["status"] == "booked"
    assert booking["quoted_cents"] == 30000  # 90 minutes bills 2 hours at 15000
    assert booking["vessel_name"] == "Analytical"
    exact = _book(seeded, "2027-06-01T10:30", "2027-06-01T12:30")
    assert exact["quoted_cents"] == 30000  # exactly 2 hours, adjacency allowed


def test_overlap_conflict_and_cancel_frees_window(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2027-06-01T09:00", "2027-06-01T12:00")
    with pytest.raises(ConflictError) as exc:
        _book(seeded, "2027-06-01T11:00", "2027-06-01T13:00")
    assert exc.value.code == "boat_occupied"
    transition_booking(seeded, ACTOR, 1, "cancelled")
    rebooked = _book(seeded, "2027-06-01T11:00", "2027-06-01T13:00")
    assert rebooked["id"] == 2


def test_guests_captain_and_duration_rules(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _book(seeded, "2027-06-01T09:00", "2027-06-01T11:00", guests=9)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(ValidationError) as exc:
        _book(seeded, "2027-06-01T09:00", "2027-06-01T11:00", captain_name="  ")
    assert exc.value.code == "captain_required"
    with pytest.raises(ValidationError) as exc:
        _book(seeded, "2027-06-01T08:00", "2027-06-01T20:01")
    assert exc.value.code == "charter_too_long"
    full_day = _book(seeded, "2027-06-02T08:00", "2027-06-02T20:00")
    assert full_day["quoted_cents"] == 180000  # exactly 12 hours is allowed
    with pytest.raises(ValidationError) as exc:
        _book(seeded, "2027-06-03T11:00", "2027-06-03T11:00")
    assert exc.value.code == "invalid_charter_interval"


def test_duplicate_boat_and_availability_gates(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        create_boat(seeded, ACTOR, vessel_id=1, hourly_cents=9000, max_guests=4)
    assert exc.value.code == "duplicate_charter_boat"
    _book(seeded, "2099-06-01T09:00", "2099-06-01T11:00")
    with pytest.raises(StateError) as exc:
        set_boat_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "boat_has_future_bookings"
    transition_booking(seeded, ACTOR, 1, "cancelled")
    set_boat_status(seeded, ACTOR, 1, "maintenance", now=datetime(2099, 1, 1))
    assert get_boat(seeded, 1)["status"] == "maintenance"
    with pytest.raises(StateError) as exc:
        _book(seeded, "2099-06-02T09:00", "2099-06-02T11:00")
    assert exc.value.code == "boat_not_available"
    set_boat_status(seeded, ACTOR, 1, "available")
    set_customer_status(seeded, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        _book(seeded, "2099-06-02T09:00", "2099-06-02T11:00")
    assert exc.value.code == "customer_not_active"


def test_complete_and_invoice_once(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2027-06-01T09:00", "2027-06-01T10:30")
    with pytest.raises(StateError) as exc:
        invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-06-15")
    assert exc.value.code == "booking_not_completed"
    transition_booking(seeded, ACTOR, 1, "completed")
    with pytest.raises(StateError) as exc:
        transition_booking(seeded, ACTOR, 1, "cancelled")
    assert exc.value.code == "invalid_booking_transition"
    invoice = invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-06-15")
    assert invoice["total_cents"] == 30000
    assert invoice["status"] == "draft"
    with pytest.raises(StateError) as exc:
        invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-06-15")
    assert exc.value.code == "booking_already_invoiced"


def test_report_counts_and_revenue_by_month(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2027-06-01T09:00", "2027-06-01T11:00")
    _book(seeded, "2027-07-01T09:00", "2027-07-01T10:30")
    _book(seeded, "2027-07-02T09:00", "2027-07-02T10:00")
    transition_booking(seeded, ACTOR, 1, "completed")
    transition_booking(seeded, ACTOR, 2, "completed")
    transition_booking(seeded, ACTOR, 3, "cancelled")
    invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-06-15")
    invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-07-15")
    report = charters_report(seeded)
    assert report["booked"] == 0
    assert report["completed"] == 2
    assert report["cancelled"] == 1
    assert report["revenue_by_month"] == [
        {"month": "2027-06", "revenue_cents": 30000},
        {"month": "2027-07", "revenue_cents": 30000},
    ]
    assert report["total_revenue_cents"] == 60000
    assert [row["id"] for row in list_bookings(seeded, status="completed")] == [1, 2]


def test_audit_trail(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2027-06-01T09:00", "2027-06-01T11:00")
    transition_booking(seeded, ACTOR, 1, "completed")
    invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-06-15")
    rows = seeded.execute(
        "SELECT action, entity FROM audit_log WHERE entity LIKE 'charter%' ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [
        ("create", "charter_boat"),
        ("book", "charter_booking"),
        ("completed", "charter_booking"),
        ("invoice", "charter_booking"),
    ]
