import sqlite3
from datetime import datetime

import pytest

from harborlog import sauna
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(
    conn: sqlite3.Connection, code: str = "SAU1", kind: str = "sauna", temperature_c: int = 85
) -> dict[str, object]:
    return sauna.create_room(
        conn,
        ACTOR,
        code=code,
        name="Harbour sauna",
        kind=kind,
        temperature_c=temperature_c,
        capacity=8,
        hourly_cents=2500,
        deposit_cents=4000,
    )


def book(conn: sqlite3.Connection, starts: str, ends: str, guests: int = 4) -> dict[str, object]:
    return sauna.book_room(
        conn, ACTOR, room_id=1, customer_id=1, starts_at=starts, ends_at=ends, guests=guests
    )


def test_room_crud_kinds_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["kind"] == "sauna" and room["temperature_c"] == 85
    assert room["status"] == "available"
    make_room(seeded, code="STM1", kind="steam", temperature_c=45)
    assert [row["code"] for row in sauna.list_rooms(seeded)] == ["SAU1", "STM1"]
    assert [row["code"] for row in sauna.list_rooms(seeded, kind="steam")] == ["STM1"]
    assert sauna.get_room(seeded, 2)["kind"] == "steam"
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_sauna_code"
    with pytest.raises(MoorwiseError) as exc:
        sauna.list_rooms(seeded, kind="infrared")
    assert exc.value.code == "invalid_choice"


def test_temperature_ranges_by_kind(seeded: sqlite3.Connection) -> None:
    # Boundaries are inclusive; the ranges do not overlap, so a steam
    # room recorded at sauna heat is refused, and vice versa.
    make_room(seeded, code="LOW", temperature_c=60)
    make_room(seeded, code="HIGH", temperature_c=110)
    make_room(seeded, code="SLOW", kind="steam", temperature_c=35)
    make_room(seeded, code="SHIGH", kind="steam", temperature_c=55)
    for kind, temperature in (("sauna", 59), ("sauna", 111), ("steam", 34), ("steam", 85)):
        with pytest.raises(MoorwiseError) as exc:
            make_room(seeded, code="BAD", kind=kind, temperature_c=temperature)
        assert exc.value.code == "invalid_sauna_temperature"
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded, code="BAD", kind="infrared", temperature_c=85)
    assert exc.value.code == "invalid_choice"


def test_booking_capacity_overlap_adjacent_and_too_long(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    booking = book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    assert booking["deposit_cents"] == 4000 and booking["deposit_status"] == "held"
    assert booking["hourly_cents"] == 2500 and booking["room_code"] == "SAU1"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T18:00", "2027-03-01T19:00")
    assert exc.value.code == "sauna_room_occupied"
    adjacent = book(seeded, "2027-03-01T18:30", "2027-03-01T19:30")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T18:00", guests=9)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T20:30")
    assert exc.value.code == "sauna_booking_too_long"
    # Exactly three hours is allowed.
    assert book(seeded, "2027-03-03T17:00", "2027-03-03T20:00")["id"] == 3


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    make_room(seeded, code="STM1", kind="steam", temperature_c=45)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:30")
    with pytest.raises(MoorwiseError) as exc:
        sauna.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "sauna_booking_not_completed"
    sauna.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = sauna.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5 hours bills 2 started hours at the snapshotted 2500 cents.
    assert invoice["total_cents"] == 5000
    with pytest.raises(MoorwiseError) as exc:
        sauna.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "sauna_booking_already_invoiced"
    settled = sauna.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        sauna.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "sauna_deposit_already_settled"
    report = sauna.sauna_report(seeded)
    assert report["rooms"] == 2
    assert report["rooms_by_kind"] == {"sauna": 1, "steam": 1}
    assert report["completed"] == 1
    assert report["deposits_held_cents"] == 0
    assert report["deposits_forfeited_cents"] == 4000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 5000}]


def test_cancelled_deposit_only_returned(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    sauna.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        sauna.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "sauna_deposit_forfeit_needs_completed"
    assert sauna.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"


def test_room_status_guard(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T17:00", "2027-03-01T18:00")
    with pytest.raises(MoorwiseError) as exc:
        sauna.set_room_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 2, 1, 9, 0))
    assert exc.value.code == "sauna_room_has_future_bookings"
    sauna.transition_booking(seeded, ACTOR, 1, "cancelled")
    closed = sauna.set_room_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert closed["status"] == "closed"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T17:00", "2027-03-02T18:00")
    assert exc.value.code == "sauna_room_not_available"
