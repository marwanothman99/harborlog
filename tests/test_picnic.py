import sqlite3
from datetime import datetime

import pytest

from harborlog import picnic
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_area(conn: sqlite3.Connection) -> dict[str, object]:
    return picnic.create_area(
        conn,
        ACTOR,
        code="BBQ1",
        name="North lawn",
        capacity=20,
        grills=2,
        hourly_cents=1500,
        deposit_cents=5000,
    )


def book(conn: sqlite3.Connection, starts: str, ends: str, guests: int = 10) -> dict[str, object]:
    return picnic.book_area(
        conn, ACTOR, area_id=1, customer_id=1, starts_at=starts, ends_at=ends, guests=guests
    )


def test_area_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    area = make_area(seeded)
    assert area["code"] == "BBQ1" and area["status"] == "available"
    assert [row["code"] for row in picnic.list_areas(seeded)] == ["BBQ1"]
    with pytest.raises(MoorwiseError) as exc:
        make_area(seeded)
    assert exc.value.code == "duplicate_picnic_code"


def test_booking_capacity_overlap_and_adjacent(seeded: sqlite3.Connection) -> None:
    make_area(seeded)
    booking = book(seeded, "2027-03-01T12:00", "2027-03-01T14:30")
    assert booking["deposit_cents"] == 5000 and booking["deposit_status"] == "held"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T14:00", "2027-03-01T16:00")
    assert exc.value.code == "picnic_area_occupied"
    adjacent = book(seeded, "2027-03-01T14:30", "2027-03-01T16:00")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T12:00", "2027-03-02T13:00", guests=21)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T17:00")
    assert exc.value.code == "picnic_booking_too_long"


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_area(seeded)
    book(seeded, "2027-03-01T12:00", "2027-03-01T14:30")
    with pytest.raises(MoorwiseError) as exc:
        picnic.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "picnic_booking_not_completed"
    picnic.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = picnic.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5 hours bills 3 started hours at the snapshotted 1500 cents.
    assert invoice["total_cents"] == 4500
    with pytest.raises(MoorwiseError) as exc:
        picnic.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "picnic_booking_already_invoiced"
    settled = picnic.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        picnic.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "picnic_deposit_already_settled"
    report = picnic.picnic_report(seeded)
    assert report["completed"] == 1
    assert report["deposits_held_cents"] == 0
    assert report["deposits_forfeited_cents"] == 5000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 4500}]


def test_cancelled_deposit_only_returned(seeded: sqlite3.Connection) -> None:
    make_area(seeded)
    book(seeded, "2027-03-01T12:00", "2027-03-01T13:00")
    picnic.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        picnic.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "picnic_deposit_forfeit_needs_completed"
    assert picnic.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"


def test_area_status_guard(seeded: sqlite3.Connection) -> None:
    make_area(seeded)
    book(seeded, "2027-03-01T12:00", "2027-03-01T13:00")
    with pytest.raises(MoorwiseError) as exc:
        picnic.set_area_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert exc.value.code == "picnic_area_has_future_bookings"
    picnic.transition_booking(seeded, ACTOR, 1, "cancelled")
    closed = picnic.set_area_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert closed["status"] == "closed"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T12:00", "2027-03-02T13:00")
    assert exc.value.code == "picnic_area_not_available"
