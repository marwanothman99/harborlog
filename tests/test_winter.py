import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from moorwise.winter import (
    SCHEMA_SQL,
    book_winter,
    create_space,
    get_booking,
    invoice_booking_months,
    list_bookings,
    list_spaces,
    set_space_status,
    transition_booking,
    winter_report,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
    )
    yield connection
    connection.close()


def _space(
    conn: sqlite3.Connection,
    code: str = "W1",
    *,
    max_length_cm: int = 1200,
    max_beam_cm: int = 450,
    monthly_cents: int = 30000,
    indoor: bool = True,
) -> dict[str, object]:
    return create_space(
        conn,
        ACTOR,
        code=code,
        max_length_cm=max_length_cm,
        max_beam_cm=max_beam_cm,
        monthly_cents=monthly_cents,
        indoor=indoor,
    )


def _book(
    conn: sqlite3.Connection,
    space_id: int = 1,
    starts_on: str = "2026-11-01",
    ends_on: str = "2027-04-01",
) -> dict[str, object]:
    return book_winter(
        conn,
        ACTOR,
        space_id=space_id,
        vessel_id=1,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def test_create_space_duplicate_and_filters(conn: sqlite3.Connection) -> None:
    space = _space(conn)
    assert space["status"] == "available"
    assert space["indoor"] == 1
    _space(conn, "W2", indoor=False, monthly_cents=18000)
    with pytest.raises(ConflictError) as exc:
        _space(conn)
    assert exc.value.code == "duplicate_winter_space_code"
    assert [row["code"] for row in list_spaces(conn, indoor=True)] == ["W1"]
    assert [row["code"] for row in list_spaces(conn, indoor=False)] == ["W2"]
    assert len(list_spaces(conn)) == 2


def test_booking_snapshots_rate_and_overlap_rules(conn: sqlite3.Connection) -> None:
    _space(conn)
    booking = _book(conn)
    assert booking["status"] == "booked"
    assert booking["monthly_cents"] == 30000
    assert booking["space_code"] == "W1"
    assert booking["customer_id"] == 1
    with pytest.raises(ConflictError) as exc:
        _book(conn, starts_on="2027-03-01", ends_on="2027-05-01")
    assert exc.value.code == "winter_space_occupied"
    # Adjacency on the end date is free; cancelling frees the window.
    adjacent = _book(conn, starts_on="2027-04-01", ends_on="2027-05-01")
    assert adjacent["id"] == 2
    transition_booking(conn, ACTOR, 2, "cancelled")
    rebooked = _book(conn, starts_on="2027-04-01", ends_on="2027-05-01")
    assert rebooked["id"] == 3
    assert [row["id"] for row in list_bookings(conn, status="booked")] == [1, 3]


def test_fit_clearance_boundary(conn: sqlite3.Connection) -> None:
    # Vessel 1000x350 needs 1050x400 with 50cm clearance: exact fit passes.
    _space(conn, max_length_cm=1050, max_beam_cm=400)
    assert _book(conn)["status"] == "booked"
    _space(conn, "W2", max_length_cm=1049, max_beam_cm=400)
    with pytest.raises(ValidationError) as exc:
        _book(conn, space_id=2)
    assert exc.value.code == "vessel_does_not_fit"
    assert "length" in exc.value.message
    _space(conn, "W3", max_length_cm=1050, max_beam_cm=399)
    with pytest.raises(ValidationError) as exc:
        _book(conn, space_id=3)
    assert exc.value.code == "vessel_does_not_fit"
    assert "beam" in exc.value.message


def test_space_status_guard(conn: sqlite3.Connection) -> None:
    _space(conn)
    _book(conn)
    with pytest.raises(StateError) as exc:
        set_space_status(conn, ACTOR, 1, "maintenance", today=date(2027, 1, 15))
    assert exc.value.code == "winter_space_has_future_bookings"
    # Booking ending exactly today does not block.
    closed = set_space_status(conn, ACTOR, 1, "closed", today=date(2027, 4, 1))
    assert closed["status"] == "closed"
    with pytest.raises(StateError) as exc:
        _book(conn, starts_on="2027-11-01", ends_on="2028-04-01")
    assert exc.value.code == "winter_space_not_available"


def test_transitions(conn: sqlite3.Connection) -> None:
    _space(conn)
    _book(conn)
    with pytest.raises(StateError) as exc:
        transition_booking(conn, ACTOR, 1, "launched")
    assert exc.value.code == "invalid_winter_booking_transition"
    assert transition_booking(conn, ACTOR, 1, "stored")["status"] == "stored"
    with pytest.raises(StateError):
        transition_booking(conn, ACTOR, 1, "cancelled")
    assert transition_booking(conn, ACTOR, 1, "launched")["status"] == "launched"
    with pytest.raises(StateError):
        transition_booking(conn, ACTOR, 1, "stored")


def test_invoice_whole_months(conn: sqlite3.Connection) -> None:
    _space(conn)
    # 2026-11-01..2027-04-01 is exactly 5 whole months at 30000.
    _book(conn)
    invoice = invoice_booking_months(conn, ACTOR, booking_id=1, months=2, due_date="2026-12-01")
    assert invoice["total_cents"] == 60000
    assert get_booking(conn, 1)["invoiced_months"] == 2
    invoice = invoice_booking_months(conn, ACTOR, booking_id=1, months=3, due_date="2027-02-01")
    assert invoice["total_cents"] == 90000
    with pytest.raises(StateError) as exc:
        invoice_booking_months(conn, ACTOR, booking_id=1, months=1, due_date="2027-03-01")
    assert exc.value.code == "winter_months_exceeded"
    assert get_booking(conn, 1)["invoiced_months"] == 5


def test_invoice_partial_month_and_cancelled(conn: sqlite3.Connection) -> None:
    _space(conn)
    # 2026-11-15..2027-02-10 is 2 whole months; the tail is not billable.
    _book(conn, starts_on="2026-11-15", ends_on="2027-02-10")
    invoice = invoice_booking_months(conn, ACTOR, booking_id=1, months=2, due_date="2026-12-01")
    assert invoice["total_cents"] == 60000
    with pytest.raises(StateError) as exc:
        invoice_booking_months(conn, ACTOR, booking_id=1, months=1, due_date="2027-01-01")
    assert exc.value.code == "winter_months_exceeded"
    _space(conn, "W2")
    _book(conn, space_id=2)
    transition_booking(conn, ACTOR, 2, "cancelled")
    with pytest.raises(StateError) as exc:
        invoice_booking_months(conn, ACTOR, booking_id=2, months=1, due_date="2026-12-01")
    assert exc.value.code == "winter_booking_cancelled"


def test_report_occupancy_and_mrr(conn: sqlite3.Connection) -> None:
    _space(conn)  # indoor 30000
    _space(conn, "W2", indoor=False, monthly_cents=18000)
    _space(conn, "W3", indoor=False, monthly_cents=18000)
    _book(conn)
    _book(conn, space_id=2)
    set_space_status(conn, ACTOR, 3, "maintenance", today=date(2027, 1, 15))
    report = winter_report(conn, date(2027, 1, 15))
    assert report["as_of"] == "2027-01-15"
    assert report["by_kind"] == [
        {"kind": "indoor", "total": 1, "free": 0, "occupied": 1, "out_of_service": 0},
        {"kind": "outdoor", "total": 2, "free": 0, "occupied": 1, "out_of_service": 1},
    ]
    assert report["active_bookings"] == 2
    assert report["monthly_recurring_cents"] == 48000
    # Outside the booking window nothing is occupied or recurring.
    summer = winter_report(conn, date(2027, 6, 1))
    assert summer["active_bookings"] == 0
    assert summer["monthly_recurring_cents"] == 0
