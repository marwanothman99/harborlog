import sqlite3
from datetime import datetime

import pytest

from harborlog import observatory
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_deck(conn: sqlite3.Connection) -> dict[str, object]:
    return observatory.create_deck(
        conn,
        ACTOR,
        code="DECK1",
        name="North deck",
        capacity=30,
        telescopes=4,
        hourly_cents=2500,
        guide_hourly_cents=1800,
        deposit_cents=10000,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    guests: int = 12,
    telescopes: int = 0,
    guide: bool = False,
    purpose: str = "stargazing",
) -> dict[str, object]:
    return observatory.book_deck(
        conn,
        ACTOR,
        deck_id=1,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        guests=guests,
        purpose=purpose,
        telescopes=telescopes,
        guide=guide,
    )


def test_deck_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    deck = make_deck(seeded)
    assert deck["code"] == "DECK1" and deck["status"] == "available"
    assert deck["telescopes"] == 4 and deck["guide_hourly_cents"] == 1800
    assert [row["code"] for row in observatory.list_decks(seeded)] == ["DECK1"]
    assert observatory.get_deck(seeded, 1)["name"] == "North deck"
    with pytest.raises(MoorwiseError) as exc:
        make_deck(seeded)
    assert exc.value.code == "duplicate_observatory_code"


def test_booking_overlap_adjacent_and_limits(seeded: sqlite3.Connection) -> None:
    make_deck(seeded)
    booking = book(seeded, "2027-03-01T20:00", "2027-03-01T22:30", telescopes=3, guide=True)
    assert booking["deposit_cents"] == 10000 and booking["deposit_status"] == "held"
    assert booking["hourly_cents"] == 2500 and booking["guide_hourly_cents"] == 1800
    assert booking["guide_requested"] == 1 and booking["deck_code"] == "DECK1"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T22:00", "2027-03-01T23:00")
    assert exc.value.code == "observatory_deck_occupied"
    adjacent = book(seeded, "2027-03-01T22:30", "2027-03-01T23:30")
    assert adjacent["id"] == 2 and adjacent["guide_hourly_cents"] == 0
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T20:00", "2027-03-02T21:00", guests=31)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T20:00", "2027-03-02T21:00", telescopes=5)
    assert exc.value.code == "observatory_telescopes_exceed_deck"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T16:00", "2027-03-02T23:00")
    assert exc.value.code == "observatory_booking_too_long"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T20:00", "2027-03-02T21:00", purpose="party")
    assert exc.value.code == "invalid_choice"


def test_invoice_with_guide_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_deck(seeded)
    book(seeded, "2027-03-01T20:00", "2027-03-01T22:30", telescopes=3, guide=True)
    with pytest.raises(MoorwiseError) as exc:
        observatory.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "observatory_booking_not_completed"
    observatory.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = observatory.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 2.5 hours bills 3 started hours: deck 3*2500 + guide 3*1800.
    assert invoice["total_cents"] == 12900
    with pytest.raises(MoorwiseError) as exc:
        observatory.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "observatory_booking_already_invoiced"
    settled = observatory.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        observatory.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "observatory_deposit_already_settled"
    report = observatory.observatory_report(seeded)
    assert report["decks"] == 1 and report["telescopes"] == 4
    assert report["completed"] == 1 and report["telescopes_reserved"] == 3
    assert report["guided_bookings"] == 1
    assert report["deposits_held_cents"] == 0
    assert report["deposits_forfeited_cents"] == 10000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 12900}]


def test_invoice_without_guide_and_cancelled_deposit(seeded: sqlite3.Connection) -> None:
    make_deck(seeded)
    book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    observatory.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = observatory.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert invoice["total_cents"] == 2500
    book(seeded, "2027-03-02T20:00", "2027-03-02T21:00")
    observatory.transition_booking(seeded, ACTOR, 2, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        observatory.settle_deposit(seeded, ACTOR, 2, "forfeited")
    assert exc.value.code == "observatory_deposit_forfeit_needs_completed"
    assert observatory.settle_deposit(seeded, ACTOR, 2, "returned")["deposit_status"] == "returned"
    assert len(observatory.list_bookings(seeded, status="cancelled")) == 1


def test_deck_status_guard(seeded: sqlite3.Connection) -> None:
    make_deck(seeded)
    book(seeded, "2027-03-01T20:00", "2027-03-01T21:00")
    with pytest.raises(MoorwiseError) as exc:
        observatory.set_deck_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert exc.value.code == "observatory_deck_has_future_bookings"
    observatory.transition_booking(seeded, ACTOR, 1, "cancelled")
    closed = observatory.set_deck_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert closed["status"] == "closed"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T20:00", "2027-03-02T21:00")
    assert exc.value.code == "observatory_deck_not_available"
    assert observatory.list_decks(seeded, status="closed")[0]["code"] == "DECK1"
