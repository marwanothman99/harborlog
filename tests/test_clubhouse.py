import sqlite3
from datetime import datetime

import pytest

from harborlog import catering, clubhouse
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(conn: sqlite3.Connection) -> dict[str, object]:
    return clubhouse.create_room(
        conn,
        ACTOR,
        code="HALL1",
        name="Main hall",
        capacity=60,
        hourly_cents=4000,
        deposit_cents=20000,
    )


def make_item(conn: sqlite3.Connection) -> dict[str, object]:
    return catering.create_catering_item(
        conn,
        ACTOR,
        code="BUFFET",
        name="Harbour buffet",
        unit="per guest",
        unit_cents=1800,
    )


def book(conn: sqlite3.Connection, starts: str, ends: str, guests: int = 40) -> dict[str, object]:
    return clubhouse.book_room(
        conn, ACTOR, room_id=1, customer_id=1, starts_at=starts, ends_at=ends, guests=guests
    )


def test_room_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["code"] == "HALL1" and room["status"] == "available"
    assert [row["code"] for row in clubhouse.list_rooms(seeded)] == ["HALL1"]
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_room_code"


def test_booking_capacity_overlap_and_adjacent(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(seeded, "2027-03-05T18:00", "2027-03-05T21:30")
    assert booking["deposit_cents"] == 20000 and booking["deposit_status"] == "held"
    assert booking["catering"] == [] and booking["catering_cents"] == 0
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-05T21:00", "2027-03-05T23:00")
    assert exc.value.code == "clubhouse_room_occupied"
    adjacent = book(seeded, "2027-03-05T21:30", "2027-03-05T23:00")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-06T18:00", "2027-03-06T20:00", guests=61)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-06T08:00", "2027-03-06T21:00")
    assert exc.value.code == "clubhouse_booking_too_long"


def test_catering_add_merge_cap_and_snapshot(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_item(seeded)
    book(seeded, "2027-03-05T18:00", "2027-03-05T21:30")
    line = catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=30)
    assert line["quantity"] == 30 and line["unit_cents"] == 1800
    merged = catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=10)
    assert merged["id"] == line["id"] and merged["quantity"] == 40
    with pytest.raises(MoorwiseError) as exc:
        catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=1)
    assert exc.value.code == "catering_exceeds_guests"
    # Repricing the catalog never rewrites the snapshotted line.
    catering.reprice_catering_item(seeded, ACTOR, 1, 2500)
    booking = clubhouse.get_booking(seeded, 1)
    assert booking["catering_cents"] == 40 * 1800
    assert clubhouse.list_bookings(seeded)[0]["catering_cents"] == 40 * 1800


def test_catering_remove_and_discontinued(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_item(seeded)
    book(seeded, "2027-03-05T18:00", "2027-03-05T20:00", guests=10)
    catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=10)
    cleared = catering.remove_catering(seeded, ACTOR, booking_id=1, item_id=1)
    assert cleared["catering"] == [] and cleared["catering_cents"] == 0
    with pytest.raises(MoorwiseError) as exc:
        catering.remove_catering(seeded, ACTOR, booking_id=1, item_id=1)
    assert exc.value.code == "catering_line_not_found"
    catering.set_catering_status(seeded, ACTOR, 1, "discontinued")
    with pytest.raises(MoorwiseError) as exc:
        catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=5)
    assert exc.value.code == "catering_item_not_active"
    with pytest.raises(MoorwiseError) as exc:
        make_item(seeded)
    assert exc.value.code == "duplicate_catering_code"


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_item(seeded)
    book(seeded, "2027-03-05T18:00", "2027-03-05T21:30")
    catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=40)
    with pytest.raises(MoorwiseError) as exc:
        clubhouse.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-20")
    assert exc.value.code == "clubhouse_booking_not_completed"
    clubhouse.transition_booking(seeded, ACTOR, 1, "completed")
    with pytest.raises(MoorwiseError) as exc:
        catering.add_catering(seeded, ACTOR, booking_id=1, item_id=1, quantity=1)
    assert exc.value.code == "clubhouse_booking_not_booked"
    invoice = clubhouse.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-20")
    # 3.5 hours bills 4 started hours at 4000, plus 40 covers at 1800.
    assert invoice["total_cents"] == 4 * 4000 + 40 * 1800
    with pytest.raises(MoorwiseError) as exc:
        clubhouse.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-20")
    assert exc.value.code == "clubhouse_booking_already_invoiced"
    settled = clubhouse.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        clubhouse.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "clubhouse_deposit_already_settled"
    report = clubhouse.clubhouse_report(seeded)
    assert report["rooms"] == 1 and report["catering_items"] == 1
    assert report["completed"] == 1
    assert report["deposits_held_cents"] == 0
    assert report["deposits_forfeited_cents"] == 20000
    assert report["catering_ordered_cents"] == 40 * 1800
    assert report["revenue_by_month"] == [
        {"month": "2027-03", "revenue_cents": 4 * 4000 + 40 * 1800}
    ]


def test_cancelled_deposit_only_returned(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-05T18:00", "2027-03-05T20:00")
    clubhouse.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        clubhouse.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "clubhouse_deposit_forfeit_needs_completed"
    assert clubhouse.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-05T18:00", "2027-03-05T20:00")
    with pytest.raises(MoorwiseError) as exc:
        clubhouse.set_room_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 3, 1, 9, 0))
    assert exc.value.code == "clubhouse_room_has_future_bookings"
    clubhouse.transition_booking(seeded, ACTOR, 1, "cancelled")
    closed = clubhouse.set_room_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 3, 1, 9, 0))
    assert closed["status"] == "closed"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-06T18:00", "2027-03-06T20:00")
    assert exc.value.code == "clubhouse_room_not_available"
