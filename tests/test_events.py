import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.events import (
    SCHEMA_SQL,
    book_event,
    create_venue,
    events_report,
    invoice_event,
    list_events,
    set_venue_status,
    transition_event,
)
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def seeded() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_venue(connection, ACTOR, code="CLUB", name="Clubhouse", capacity=80, hourly_cents=5000)
    yield connection
    connection.close()


def _book(conn: sqlite3.Connection, start: str, end: str, guests: int = 40) -> dict[str, object]:
    return book_event(
        conn,
        ACTOR,
        venue_id=1,
        customer_id=1,
        title="Regatta dinner",
        starts_at=start,
        ends_at=end,
        guests=guests,
    )


def test_book_and_adjacency(seeded: sqlite3.Connection) -> None:
    first = _book(seeded, "2027-06-01T18:00", "2027-06-01T21:00")
    assert first["status"] == "booked"
    second = _book(seeded, "2027-06-01T21:00", "2027-06-01T22:30")
    assert second["id"] == 2
    with pytest.raises(ConflictError) as exc:
        _book(seeded, "2027-06-01T20:00", "2027-06-01T23:00")
    assert exc.value.code == "venue_occupied"


def test_capacity_duration_and_customer_gates(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        _book(seeded, "2027-06-01T18:00", "2027-06-01T20:00", guests=81)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(ValidationError) as exc:
        _book(seeded, "2027-06-01T08:00", "2027-06-01T20:01")
    assert exc.value.code == "event_too_long"
    set_customer_status(seeded, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        _book(seeded, "2027-06-02T18:00", "2027-06-02T20:00")
    assert exc.value.code == "customer_not_active"


def test_venue_status_guard(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2099-06-01T18:00", "2099-06-01T20:00")
    with pytest.raises(StateError) as exc:
        set_venue_status(seeded, ACTOR, 1, "closed")
    assert exc.value.code == "venue_has_future_events"
    transition_event(seeded, ACTOR, 1, "cancelled")
    assert set_venue_status(seeded, ACTOR, 1, "closed")["status"] == "closed"
    with pytest.raises(StateError) as exc:
        _book(seeded, "2099-06-02T18:00", "2099-06-02T20:00")
    assert exc.value.code == "venue_not_available"


def test_invoice_per_started_hour_once(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2027-06-01T18:00", "2027-06-01T19:30")
    with pytest.raises(StateError) as exc:
        invoice_event(seeded, ACTOR, event_id=1, due_date="2027-06-15")
    assert exc.value.code == "event_not_completed"
    transition_event(seeded, ACTOR, 1, "completed")
    invoice = invoice_event(seeded, ACTOR, event_id=1, due_date="2027-06-15")
    assert invoice["total_cents"] == 10000  # 90 minutes bills 2 hours at 5000
    with pytest.raises(StateError) as exc:
        invoice_event(seeded, ACTOR, event_id=1, due_date="2027-06-15")
    assert exc.value.code == "event_already_invoiced"
    with pytest.raises(StateError) as exc:
        transition_event(seeded, ACTOR, 1, "cancelled")
    assert exc.value.code == "invalid_event_transition"


def test_duplicate_venue_and_report(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        create_venue(seeded, ACTOR, code="CLUB", name="Other", capacity=10, hourly_cents=100)
    assert exc.value.code == "duplicate_venue_code"
    _book(seeded, "2027-06-01T18:00", "2027-06-01T20:00")
    _book(seeded, "2027-07-01T18:00", "2027-07-01T20:00")
    transition_event(seeded, ACTOR, 1, "completed")
    invoice_event(seeded, ACTOR, event_id=1, due_date="2027-06-15")
    report = events_report(seeded)
    assert report["booked"] == 1 and report["completed"] == 1
    assert report["revenue_by_month"] == [{"month": "2027-06", "revenue_cents": 10000}]
    assert len(list_events(seeded, status="booked")) == 1
