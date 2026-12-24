import sqlite3
from datetime import datetime

import pytest

from harborlog import gym, memberships
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_room(conn: sqlite3.Connection, *, members_only: bool = False) -> dict[str, object]:
    return gym.create_room(
        conn,
        ACTOR,
        code="GYM1",
        name="Fitness room",
        capacity=10,
        hourly_cents=2000,
        members_only=members_only,
    )


def add_rowers(conn: sqlite3.Connection, quantity: int = 3) -> dict[str, object]:
    return gym.add_equipment(
        conn,
        ACTOR,
        room_id=1,
        code="ROWER",
        name="Rowing machines",
        kind="cardio",
        quantity=quantity,
    )


def book(
    conn: sqlite3.Connection,
    starts: str,
    ends: str,
    people: int = 4,
    equipment: list[str] | None = None,
) -> dict[str, object]:
    return gym.book_room(
        conn,
        ACTOR,
        room_id=1,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        people=people,
        equipment=equipment or [],
    )


def test_room_and_equipment_crud(seeded: sqlite3.Connection) -> None:
    room = make_room(seeded)
    assert room["code"] == "GYM1" and room["members_only"] == 0
    assert [row["code"] for row in gym.list_rooms(seeded)] == ["GYM1"]
    with pytest.raises(MoorwiseError) as exc:
        make_room(seeded)
    assert exc.value.code == "duplicate_gym_room_code"
    item = add_rowers(seeded)
    assert item["room_code"] == "GYM1" and item["quantity"] == 3
    assert [row["code"] for row in gym.list_equipment(seeded, room_id=1)] == ["ROWER"]
    with pytest.raises(MoorwiseError) as exc:
        add_rowers(seeded)
    assert exc.value.code == "duplicate_gym_equipment_code"


def test_shared_capacity_counts_overlapping_people(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:30", people=7)
    # Three places remain in the overlap; four people do not fit whole.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", people=4)
    assert exc.value.code == "gym_room_full"
    exact = book(seeded, "2027-03-01T09:00", "2027-03-01T10:00", people=3)
    assert exact["people"] == 3
    # Half-open: a booking starting when the first ends shares only
    # with the second booking's three people.
    adjacent = book(seeded, "2027-03-01T09:30", "2027-03-01T10:30", people=7)
    assert adjacent["id"] == 3
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T13:00")
    assert exc.value.code == "gym_booking_too_long"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T09:00")
    assert exc.value.code == "invalid_gym_interval"


def test_equipment_units_reserved_per_window(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    add_rowers(seeded, quantity=3)
    booking = book(seeded, "2027-03-01T08:00", "2027-03-01T09:00", equipment=["ROWER:2"])
    assert booking["equipment"] == [{"code": "ROWER", "name": "Rowing machines", "quantity": 2}]
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T08:30", "2027-03-01T09:30", equipment=["ROWER:2"])
    assert exc.value.code == "gym_equipment_unavailable"
    book(seeded, "2027-03-01T08:30", "2027-03-01T09:30", equipment=["ROWER:1"])
    # Cancelling frees the units for the same window.
    gym.transition_booking(seeded, ACTOR, 1, "cancelled")
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00", equipment=["ROWER:2"])
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T09:00", equipment=["BIKE:1"])
    assert exc.value.code == "gym_equipment_not_found"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T09:00", equipment=["ROWER"])
    assert exc.value.code == "invalid_equipment_request"
    with pytest.raises(MoorwiseError) as exc:
        book(
            seeded,
            "2027-03-02T08:00",
            "2027-03-02T09:00",
            equipment=["ROWER:1", "ROWER:1"],
        )
    assert exc.value.code == "duplicate_equipment_request"


def test_members_only_room_gate(seeded: sqlite3.Connection) -> None:
    make_room(seeded, members_only=True)
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    assert exc.value.code == "gym_membership_required"
    memberships.create_tier(seeded, ACTOR, code="SOCIAL", name="Social", annual_cents=0)
    memberships.join_membership(seeded, ACTOR, customer_id=1, tier_id=1, starts_on="2027-01-01")
    booking = book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    assert booking["status"] == "booked"
    # The term is half-open: the day it ends no longer covers a booking.
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2028-01-01T08:00", "2028-01-01T09:00")
    assert exc.value.code == "gym_membership_required"


def test_status_guards_under_future_bookings(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    add_rowers(seeded)
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00", equipment=["ROWER:1"])
    now = datetime(2027, 2, 1, 8, 0)
    with pytest.raises(MoorwiseError) as exc:
        gym.set_room_status(seeded, ACTOR, 1, "maintenance", now=now)
    assert exc.value.code == "gym_room_has_future_bookings"
    with pytest.raises(MoorwiseError) as exc:
        gym.set_equipment_status(seeded, ACTOR, 1, "maintenance", now=now)
    assert exc.value.code == "gym_equipment_has_future_bookings"
    gym.transition_booking(seeded, ACTOR, 1, "cancelled")
    assert gym.set_room_status(seeded, ACTOR, 1, "maintenance", now=now)["status"] == "maintenance"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T09:00")
    assert exc.value.code == "gym_room_not_available"


def test_invoice_once_and_report(seeded: sqlite3.Connection) -> None:
    make_room(seeded)
    add_rowers(seeded)
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:30", equipment=["ROWER:1"])
    with pytest.raises(MoorwiseError) as exc:
        gym.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "gym_booking_not_completed"
    gym.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = gym.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 90 minutes bills two started hours at the snapshotted 2000 cents.
    assert invoice["total_cents"] == 4000
    with pytest.raises(MoorwiseError) as exc:
        gym.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "gym_booking_already_invoiced"
    report = gym.gym_report(seeded)
    assert report["rooms"] == 1 and report["completed"] == 1
    assert report["equipment_units"] == 3
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 4000}]
