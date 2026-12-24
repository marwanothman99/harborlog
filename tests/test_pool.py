import sqlite3
from datetime import datetime

import pytest

from harborlog import pool
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_lane(
    conn: sqlite3.Connection,
    code: str = "LANE1",
    length_m: int = 25,
    depth_cm: int = 140,
    temperature_c: int = 28,
) -> dict[str, object]:
    return pool.create_lane(
        conn,
        ACTOR,
        code=code,
        name="Harbour pool lane",
        length_m=length_m,
        depth_cm=depth_cm,
        temperature_c=temperature_c,
        capacity=6,
        hourly_cents=1800,
        deposit_cents=3000,
    )


def book(conn: sqlite3.Connection, starts: str, ends: str, guests: int = 3) -> dict[str, object]:
    return pool.book_lane(
        conn, ACTOR, lane_id=1, customer_id=1, starts_at=starts, ends_at=ends, guests=guests
    )


def test_lane_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    lane = make_lane(seeded)
    assert lane["length_m"] == 25 and lane["depth_cm"] == 140 and lane["temperature_c"] == 28
    assert lane["status"] == "available"
    make_lane(seeded, code="LANE2", length_m=50)
    assert [row["code"] for row in pool.list_lanes(seeded)] == ["LANE1", "LANE2"]
    assert [row["code"] for row in pool.list_lanes(seeded, status="available")] == [
        "LANE1",
        "LANE2",
    ]
    assert pool.get_lane(seeded, 2)["length_m"] == 50
    with pytest.raises(MoorwiseError) as exc:
        make_lane(seeded)
    assert exc.value.code == "duplicate_pool_code"
    with pytest.raises(MoorwiseError) as exc:
        pool.list_lanes(seeded, status="drained")
    assert exc.value.code == "invalid_choice"


def test_dimension_ranges(seeded: sqlite3.Connection) -> None:
    # Boundaries are inclusive; implausible dimensions are refused.
    make_lane(seeded, code="MIN", length_m=10, depth_cm=80, temperature_c=20)
    make_lane(seeded, code="MAX", length_m=100, depth_cm=500, temperature_c=34)
    cases = (
        ({"length_m": 9}, "invalid_pool_length_m"),
        ({"length_m": 101}, "invalid_pool_length_m"),
        ({"depth_cm": 79}, "invalid_pool_depth_cm"),
        ({"depth_cm": 501}, "invalid_pool_depth_cm"),
        ({"temperature_c": 19}, "invalid_pool_temperature_c"),
        ({"temperature_c": 85}, "invalid_pool_temperature_c"),
    )
    for overrides, code in cases:
        with pytest.raises(MoorwiseError) as exc:
            make_lane(seeded, code="BAD", **overrides)
        assert exc.value.code == code


def test_booking_capacity_overlap_adjacent_and_too_long(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    booking = book(seeded, "2027-03-01T08:00", "2027-03-01T09:30")
    assert booking["deposit_cents"] == 3000 and booking["deposit_status"] == "held"
    assert booking["hourly_cents"] == 1800 and booking["lane_code"] == "LANE1"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T09:00", "2027-03-01T10:00")
    assert exc.value.code == "pool_lane_occupied"
    adjacent = book(seeded, "2027-03-01T09:30", "2027-03-01T10:30")
    assert adjacent["id"] == 2
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T09:00", guests=7)
    assert exc.value.code == "guests_exceed_capacity"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T12:30")
    assert exc.value.code == "pool_booking_too_long"
    # Exactly four hours is allowed.
    assert book(seeded, "2027-03-03T08:00", "2027-03-03T12:00")["id"] == 3


def test_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    make_lane(seeded, code="LANE2")
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:30")
    with pytest.raises(MoorwiseError) as exc:
        pool.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "pool_booking_not_completed"
    pool.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = pool.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # 1.5 hours bills 2 started hours at the snapshotted 1800 cents.
    assert invoice["total_cents"] == 3600
    with pytest.raises(MoorwiseError) as exc:
        pool.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "pool_booking_already_invoiced"
    settled = pool.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as exc:
        pool.settle_deposit(seeded, ACTOR, 1, "returned")
    assert exc.value.code == "pool_deposit_already_settled"
    report = pool.pool_report(seeded)
    assert report["lanes"] == 2
    assert report["lanes_by_status"] == {"available": 2, "maintenance": 0, "closed": 0}
    assert report["completed"] == 1
    assert report["deposits_held_cents"] == 0
    assert report["deposits_forfeited_cents"] == 3000
    assert report["revenue_by_month"] == [{"month": "2027-03", "revenue_cents": 3600}]


def test_cancelled_deposit_only_returned(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    pool.transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(MoorwiseError) as exc:
        pool.settle_deposit(seeded, ACTOR, 1, "forfeited")
    assert exc.value.code == "pool_deposit_forfeit_needs_completed"
    assert pool.settle_deposit(seeded, ACTOR, 1, "returned")["deposit_status"] == "returned"


def test_lane_status_guard(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    book(seeded, "2027-03-01T08:00", "2027-03-01T09:00")
    with pytest.raises(MoorwiseError) as exc:
        pool.set_lane_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 2, 1, 9, 0))
    assert exc.value.code == "pool_lane_has_future_bookings"
    pool.transition_booking(seeded, ACTOR, 1, "cancelled")
    closed = pool.set_lane_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 2, 1, 9, 0))
    assert closed["status"] == "closed"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T09:00")
    assert exc.value.code == "pool_lane_not_available"
