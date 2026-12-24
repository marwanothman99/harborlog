import sqlite3
from datetime import datetime

import pytest

from harborlog import courtesy, courtesy_reports
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def make_car(conn: sqlite3.Connection) -> dict[str, object]:
    return courtesy.create_car(
        conn,
        ACTOR,
        code="CAR1",
        plate="ab-123 c",
        seats=5,
        hourly_cents=1200,
        fuel_percent=80,
        odometer_km=10000,
    )


def book(
    conn: sqlite3.Connection,
    starts: str = "2027-03-01T09:00",
    ends: str = "2027-03-01T12:30",
    licence_expires: str = "2028-01-01",
) -> dict[str, object]:
    return courtesy.book_car(
        conn,
        ACTOR,
        car_id=1,
        customer_id=1,
        starts_at=starts,
        ends_at=ends,
        licence="dl-123 45",
        licence_expires_on=licence_expires,
    )


def test_car_crud_plate_and_duplicates(seeded: sqlite3.Connection) -> None:
    car = make_car(seeded)
    assert car["plate"] == "AB123C" and car["status"] == "available"
    assert [row["code"] for row in courtesy.list_cars(seeded)] == ["CAR1"]
    with pytest.raises(MoorwiseError) as exc:
        make_car(seeded)
    assert exc.value.code == "duplicate_car_code"
    with pytest.raises(MoorwiseError) as exc:
        courtesy.create_car(seeded, ACTOR, code="CAR2", plate="AB123C", seats=2, hourly_cents=900)
    assert exc.value.code == "duplicate_car_plate"
    with pytest.raises(MoorwiseError) as exc:
        courtesy.normalise_plate("!")
    assert exc.value.code == "invalid_plate"


def test_booking_licence_overlap_and_adjacent(seeded: sqlite3.Connection) -> None:
    make_car(seeded)
    booking = book(seeded)
    assert booking["licence"] == "DL12345" and booking["status"] == "booked"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-01T12:00", "2027-03-01T14:00")
    assert exc.value.code == "car_occupied"
    adjacent = book(seeded, "2027-03-01T12:30", "2027-03-01T14:00")
    assert adjacent["id"] == 2
    courtesy.cancel_booking(seeded, ACTOR, 2)
    rebooked = book(seeded, "2027-03-01T12:30", "2027-03-01T14:00")
    assert rebooked["id"] == 3
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T09:00", "2027-03-02T11:00", licence_expires="2027-03-01")
    assert exc.value.code == "licence_expired"
    with pytest.raises(MoorwiseError) as exc:
        book(seeded, "2027-03-02T08:00", "2027-03-02T21:00")
    assert exc.value.code == "courtesy_booking_too_long"


def test_checkout_return_invoice_and_report(seeded: sqlite3.Connection) -> None:
    make_car(seeded)
    book(seeded)
    with pytest.raises(MoorwiseError) as exc:
        courtesy.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "courtesy_booking_not_returned"
    out = courtesy.check_out(seeded, ACTOR, 1, at="2027-03-01T09:00")
    assert out["fuel_out_percent"] == 80 and out["odometer_out_km"] == 10000
    assert courtesy.get_car(seeded, 1)["status"] == "out"
    with pytest.raises(MoorwiseError) as exc:
        courtesy.set_car_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "car_out"
    with pytest.raises(MoorwiseError) as exc:
        courtesy.return_car(
            seeded, ACTOR, 1, fuel_in_percent=60, odometer_km=9999, at="2027-03-01T11:30"
        )
    assert exc.value.code == "odometer_backwards"
    returned = courtesy.return_car(
        seeded, ACTOR, 1, fuel_in_percent=60, odometer_km=10085, at="2027-03-01T11:30"
    )
    # 2.5 hours bills 3 started hours at 1200 plus 20 fuel points at 60.
    assert returned["charge_cents"] == 4800
    assert returned["fuel_used_percent"] == 20
    assert returned["distance_km"] == 85
    car = courtesy.get_car(seeded, 1)
    assert car["status"] == "available" and car["fuel_percent"] == 60
    assert car["odometer_km"] == 10085
    invoice = courtesy.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert invoice["total_cents"] == 4800
    with pytest.raises(MoorwiseError) as exc:
        courtesy.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert exc.value.code == "courtesy_booking_already_invoiced"
    report = courtesy_reports.courtesy_report(seeded)
    assert report["revenue_cents"] == 4800
    assert report["fuel_used_percent"] == 20
    assert report["distance_km"] == 85
    assert report["bookings_by_status"]["returned"] == 1


def test_low_fuel_refuel_and_overdue(seeded: sqlite3.Connection) -> None:
    courtesy.create_car(
        seeded,
        ACTOR,
        code="CAR1",
        plate="AB123C",
        seats=5,
        hourly_cents=1200,
        fuel_percent=20,
    )
    book(seeded)
    with pytest.raises(MoorwiseError) as exc:
        courtesy.check_out(seeded, ACTOR, 1, at="2027-03-01T09:00")
    assert exc.value.code == "car_fuel_too_low"
    courtesy.refuel_car(seeded, ACTOR, 1, 90)
    with pytest.raises(MoorwiseError) as exc:
        courtesy.refuel_car(seeded, ACTOR, 1, 80)
    assert exc.value.code == "fuel_level_decrease"
    courtesy.check_out(seeded, ACTOR, 1, at="2027-03-01T09:00")
    # Due back 12:30; exactly one hour late is not overdue, 13:31 is.
    assert courtesy_reports.overdue_bookings(seeded, datetime(2027, 3, 1, 13, 30)) == []
    overdue = courtesy_reports.overdue_bookings(seeded, datetime(2027, 3, 1, 13, 31))
    assert [row["id"] for row in overdue] == [1]
