import sqlite3
from datetime import date

import pytest

from harborlog.errors import NotFoundError, StateError, ValidationError
from harborlog.trailers import (
    billable_metres,
    book_trailer,
    create_bay,
    get_bay,
    get_booking,
    invoice_booking_months,
    list_bays,
    list_bookings,
    quote_trailer,
    set_bay_status,
    trailer_report,
    transition_booking,
)
from tests.conftest import ACTOR


def _bay(conn: sqlite3.Connection, code: str = "T1", **overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "max_length_cm": 900,
        "max_axles": 3,
        "base_monthly_cents": 5000,
        "per_axle_monthly_cents": 1500,
        "per_metre_monthly_cents": 700,
        "covered": True,
    }
    values.update(overrides)
    return create_bay(conn, ACTOR, **values)  # type: ignore[arg-type]


def _book(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "bay_id": 1,
        "customer_id": 1,
        "plate": "AB-123",
        "length_cm": 650,
        "axles": 2,
        "starts_on": "2027-11-01",
        "ends_on": "2028-04-01",
    }
    values.update(overrides)
    return book_trailer(conn, ACTOR, **values)  # type: ignore[arg-type]


def test_bay_crud_and_duplicate_code(seeded: sqlite3.Connection) -> None:
    bay = _bay(seeded)
    assert bay["code"] == "T1"
    assert bay["covered"] == 1
    assert get_bay(seeded, 1)["max_axles"] == 3
    assert [row["code"] for row in list_bays(seeded, covered=True)] == ["T1"]
    assert list_bays(seeded, covered=False) == []
    with pytest.raises(Exception) as excinfo:
        _bay(seeded)
    assert getattr(excinfo.value, "code", "") == "duplicate_trailer_bay_code"
    with pytest.raises(ValidationError):
        _bay(seeded, "T2", max_axles=7)
    with pytest.raises(ValidationError):
        _bay(seeded, "T2", covered=1)


def test_quote_prices_axles_and_started_metres(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    assert billable_metres(600) == 6
    assert billable_metres(601) == 7
    quote = quote_trailer(seeded, bay_id=1, length_cm=650, axles=2)
    # 5000 base + 2*1500 axles + 7 started metres * 700.
    assert quote["base_cents"] == 5000
    assert quote["axle_cents"] == 3000
    assert quote["length_cents"] == 4900
    assert quote["monthly_cents"] == 12900
    assert quote["fits"] is True
    too_big = quote_trailer(seeded, bay_id=1, length_cm=950, axles=4)
    assert too_big["fits"] is False


def test_booking_snapshots_price_and_normalises_plate(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    booking = _book(seeded, vessel_id=1)
    assert booking["plate"] == "AB123"
    assert booking["monthly_cents"] == 12900
    assert booking["bay_code"] == "T1"
    assert get_booking(seeded, 1)["status"] == "booked"
    assert len(list_bookings(seeded, customer_id=1, status="booked")) == 1


def test_booking_fit_and_vessel_gates(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    with pytest.raises(ValidationError) as excinfo:
        _book(seeded, length_cm=901)
    assert excinfo.value.code == "trailer_too_long"
    with pytest.raises(ValidationError) as excinfo:
        _book(seeded, axles=4)
    assert excinfo.value.code == "trailer_too_many_axles"
    with pytest.raises(ValidationError) as excinfo:
        _book(seeded, plate="bad plate!")
    assert excinfo.value.code == "invalid_plate"
    with pytest.raises(NotFoundError) as excinfo:
        _book(seeded, customer_id=99)
    assert excinfo.value.code == "customer_not_found"


def test_overlap_plate_clash_and_adjacent_allowed(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    _bay(seeded, "T2")
    _book(seeded)
    with pytest.raises(Exception) as excinfo:
        _book(seeded, plate="ZZ9")
    assert getattr(excinfo.value, "code", "") == "trailer_bay_occupied"
    with pytest.raises(Exception) as excinfo:
        _book(seeded, bay_id=2)
    assert getattr(excinfo.value, "code", "") == "trailer_plate_already_stored"
    adjacent = _book(seeded, starts_on="2028-04-01", ends_on="2028-09-01")
    assert adjacent["status"] == "booked"


def test_lifecycle_and_bay_status_guard(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    _book(seeded)
    with pytest.raises(StateError) as excinfo:
        set_bay_status(seeded, ACTOR, 1, "maintenance", date(2027, 12, 1))
    assert excinfo.value.code == "trailer_bay_has_future_bookings"
    with pytest.raises(StateError):
        transition_booking(seeded, ACTOR, 1, "collected")
    assert transition_booking(seeded, ACTOR, 1, "stored")["status"] == "stored"
    assert transition_booking(seeded, ACTOR, 1, "collected")["status"] == "collected"
    with pytest.raises(StateError):
        transition_booking(seeded, ACTOR, 1, "cancelled")
    assert (
        set_bay_status(seeded, ACTOR, 1, "maintenance", date(2027, 12, 1))["status"]
        == "maintenance"
    )


def test_invoice_months_component_lines(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    _book(seeded)
    invoice = invoice_booking_months(seeded, ACTOR, booking_id=1, months=2, due_date="2027-12-01")
    assert invoice["total_cents"] == 25800
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [line["unit_cents"] for line in lines] == [5000, 3000, 4900]
    assert get_booking(seeded, 1)["invoiced_months"] == 2
    with pytest.raises(StateError) as excinfo:
        invoice_booking_months(seeded, ACTOR, booking_id=1, months=4, due_date="2028-01-01")
    assert excinfo.value.code == "trailer_months_exceeded"


def test_cancelled_and_zero_charge_not_invoiced(seeded: sqlite3.Connection) -> None:
    _bay(
        seeded,
        base_monthly_cents=0,
        per_axle_monthly_cents=0,
        per_metre_monthly_cents=0,
    )
    _book(seeded)
    with pytest.raises(StateError) as excinfo:
        invoice_booking_months(seeded, ACTOR, booking_id=1, months=1, due_date="2027-12-01")
    assert excinfo.value.code == "no_trailer_storage_charge"
    transition_booking(seeded, ACTOR, 1, "cancelled")
    with pytest.raises(StateError) as excinfo:
        invoice_booking_months(seeded, ACTOR, booking_id=1, months=1, due_date="2027-12-01")
    assert excinfo.value.code == "trailer_booking_cancelled"


def test_report_counts_occupancy_and_revenue(seeded: sqlite3.Connection) -> None:
    _bay(seeded)
    _bay(seeded, "T2", covered=False)
    _book(seeded)
    report = trailer_report(seeded, date(2027, 12, 1))
    assert report["bays"] == 2
    assert report["covered_bays"] == 1
    assert report["active_bookings"] == 1
    assert report["stored_axles"] == 2
    assert report["occupancy_basis_points"] == 5000
    assert report["monthly_recurring_cents"] == 12900
    empty = trailer_report(seeded, date(2029, 1, 1))
    assert empty["active_bookings"] == 0
    assert empty["monthly_recurring_cents"] == 0
