"""Marina helipad bookings: weight, slots, weather gate, invoicing."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from harborlog import helipads
from harborlog.errors import ConflictError, NotFoundError, StateError, ValidationError
from tests.conftest import ACTOR


def add_pad(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "hp-1",
        "name": "North Helipad",
        "max_weight_kg": 6000,
        "landing_cents": 25000,
        "hourly_cents": 4000,
        "max_wind_knots": 25,
        "max_gust_knots": 35,
        "min_visibility_m": 1500,
    }
    kwargs.update(overrides)
    return helipads.add_pad(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def book(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "pad_id": 1,
        "customer_id": 1,
        "aircraft_registration": "g-abcd",
        "aircraft_weight_kg": 3000,
        "passengers": 4,
        "starts_at": "2027-05-01T09:00",
        "duration_minutes": 90,
    }
    kwargs.update(overrides)
    return helipads.book_slot(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def land(conn: sqlite3.Connection, booking_id: int = 1, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "wind_knots": 10,
        "gust_knots": 15,
        "visibility_m": 5000,
        "at": "2027-05-01T09:05",
    }
    kwargs.update(overrides)
    return helipads.land_booking(conn, ACTOR, booking_id, **kwargs)  # type: ignore[arg-type]


def test_add_pad_normalises_code_and_refuses_duplicate(seeded: sqlite3.Connection) -> None:
    pad = add_pad(seeded)
    assert pad["code"] == "HP-1"
    assert pad["status"] == "available"
    with pytest.raises(ConflictError) as exc:
        add_pad(seeded, code="HP-1")
    assert exc.value.code == "duplicate_helipad_code"
    assert helipads.list_pads(seeded)[0]["id"] == 1


def test_add_pad_validation(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        add_pad(seeded, max_weight_kg=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc2:
        add_pad(seeded, max_gust_knots=20)
    assert exc2.value.code == "gust_below_wind"
    with pytest.raises(ValidationError):
        add_pad(seeded, landing_cents=-1)


def test_book_quote_load_and_registration(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    booking = book(seeded)
    # 90 minutes bills 2 started hours: 25000 + 2 * 4000 = 33000.
    assert booking["aircraft_registration"] == "GABCD"
    assert booking["booked_hours"] == 2
    assert booking["quote_cents"] == 33000
    assert booking["load_basis_points"] == 5000
    assert booking["ends_at"] == "2027-05-01T10:30"
    assert helipads.booking_quote(seeded, 1)["quote_cents"] == 33000


def test_exact_weight_allowed_one_kilo_over_refused(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    booking = book(seeded, aircraft_weight_kg=6000)
    assert booking["load_basis_points"] == 10000
    with pytest.raises(StateError) as exc:
        book(seeded, aircraft_weight_kg=6001, starts_at="2027-05-01T12:00")
    assert exc.value.code == "aircraft_too_heavy_for_helipad"


def test_slot_overlap_half_open_and_aircraft_clash(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    add_pad(seeded, code="HP-2", name="South Helipad")
    book(seeded)
    # Touching slot on the same pad is fine.
    book(seeded, starts_at="2027-05-01T10:30")
    with pytest.raises(ConflictError) as exc:
        book(seeded, aircraft_registration="N12345", starts_at="2027-05-01T09:30")
    assert exc.value.code == "helipad_slot_taken"
    # Same aircraft overlapping on another pad clashes too.
    with pytest.raises(ConflictError) as exc2:
        book(seeded, pad_id=2, starts_at="2027-05-01T09:15")
    assert exc2.value.code == "aircraft_already_booked_helipad"
    # Cancelling frees the slot.
    helipads.cancel_booking(seeded, ACTOR, 1)
    freed = book(seeded, starts_at="2027-05-01T09:00", duration_minutes=30)
    assert freed["status"] == "booked"


def test_book_requires_available_pad_and_active_customer(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    helipads.set_pad_status(seeded, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        book(seeded)
    assert exc.value.code == "helipad_not_available"
    helipads.set_pad_status(seeded, ACTOR, 1, "available")
    with pytest.raises(NotFoundError):
        book(seeded, customer_id=99)


def test_booking_validation(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    with pytest.raises(ValidationError) as exc:
        book(seeded, duration_minutes=1441)
    assert exc.value.code == "helipad_booking_too_long"
    with pytest.raises(ValidationError) as exc2:
        book(seeded, passengers=31)
    assert exc2.value.code == "too_many_passengers"
    with pytest.raises(ValidationError) as exc3:
        book(seeded, aircraft_registration="!!")
    assert exc3.value.code == "invalid_aircraft_registration"
    with pytest.raises(ValidationError) as exc4:
        book(seeded, starts_at="2027-05-01 09:00")
    assert exc4.value.code == "invalid_datetime"


def test_pad_status_guard_with_live_booking(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    book(seeded)
    with pytest.raises(ConflictError) as exc:
        helipads.set_pad_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 5, 1, 8, 0))
    assert exc.value.code == "helipad_has_live_bookings"
    updated = helipads.set_pad_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 5, 1, 10, 30))
    assert updated["status"] == "closed"


def test_weather_check_reports_each_reason(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    calm = helipads.weather_check(seeded, 1, wind_knots=25, gust_knots=35, visibility_m=1500)
    assert calm["ok"] is True
    assert calm["reasons"] == []
    rough = helipads.weather_check(seeded, 1, wind_knots=26, gust_knots=36, visibility_m=1499)
    assert rough["ok"] is False
    reasons = rough["reasons"]
    assert isinstance(reasons, list) and len(reasons) == 3


def test_landing_weather_gate_and_recorded_conditions(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    book(seeded)
    with pytest.raises(StateError) as exc:
        land(seeded, wind_knots=26, gust_knots=30)
    assert exc.value.code == "helipad_weather_unsafe"
    # A refused landing writes nothing.
    assert helipads.get_booking(seeded, 1)["status"] == "booked"
    assert helipads.get_booking(seeded, 1)["wind_knots"] is None
    # Exactly at every limit still lands.
    landed = land(seeded, wind_knots=25, gust_knots=35, visibility_m=1500)
    assert landed["status"] == "landed"
    assert landed["wind_knots"] == 25
    with pytest.raises(StateError) as exc2:
        land(seeded)
    assert exc2.value.code == "invalid_helipad_transition"


def test_departure_prices_actual_stay_and_overstay(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    book(seeded)
    land(seeded)
    with pytest.raises(ValidationError) as exc:
        helipads.depart_booking(seeded, ACTOR, 1, at="2027-05-01T09:00")
    assert exc.value.code == "departure_before_landing"
    # Landed 09:05, departed 12:20: 195 minutes bills 4 hours, and the
    # slot ended 10:30 so the overstay is 110 minutes.
    departed = helipads.depart_booking(seeded, ACTOR, 1, at="2027-05-01T12:20")
    assert departed["parked_hours"] == 4
    assert departed["overstay_minutes"] == 110
    assert departed["charge_cents"] == 25000 + 4 * 4000


def test_lifecycle_and_invoice_once(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    book(seeded)
    with pytest.raises(StateError) as exc:
        helipads.depart_booking(seeded, ACTOR, 1, at="2027-05-01T10:00")
    assert exc.value.code == "invalid_helipad_transition"
    with pytest.raises(StateError) as exc2:
        helipads.invoice_booking(seeded, ACTOR, 1, due_date="2027-05-15")
    assert exc2.value.code == "helipad_booking_not_departed"
    land(seeded)
    with pytest.raises(StateError):
        helipads.cancel_booking(seeded, ACTOR, 1)
    helipads.depart_booking(seeded, ACTOR, 1, at="2027-05-01T10:05")
    invoice = helipads.invoice_booking(seeded, ACTOR, 1, due_date="2027-05-15")
    # One parked hour: 25000 + 4000.
    assert invoice["total_cents"] == 29000
    with pytest.raises(StateError) as exc3:
        helipads.invoice_booking(seeded, ACTOR, 1, due_date="2027-05-15")
    assert exc3.value.code == "helipad_booking_already_invoiced"


def test_zero_price_stay_not_invoicable(seeded: sqlite3.Connection) -> None:
    add_pad(seeded, landing_cents=0, hourly_cents=0)
    book(seeded)
    land(seeded)
    helipads.depart_booking(seeded, ACTOR, 1, at="2027-05-01T10:05")
    with pytest.raises(StateError) as exc:
        helipads.invoice_booking(seeded, ACTOR, 1, due_date="2027-05-15")
    assert exc.value.code == "no_helipad_charge"


def test_overdue_and_report(seeded: sqlite3.Connection) -> None:
    add_pad(seeded)
    book(seeded)
    book(seeded, starts_at="2027-05-02T09:00")
    overdue = helipads.overdue_bookings(seeded, now=datetime(2027, 5, 1, 10, 31))
    assert [row["id"] for row in overdue] == [1]
    land(seeded)
    helipads.depart_booking(seeded, ACTOR, 1, at="2027-05-01T11:05")
    helipads.invoice_booking(seeded, ACTOR, 1, due_date="2027-05-15")
    report = helipads.helipad_report(seeded)
    assert report["landings"] == 1
    assert report["passengers_carried"] == 4
    assert report["overstay_minutes"] == 35
    assert report["pipeline_quote_cents"] == 33000
    assert report["invoiced_revenue_cents"] == 33000
    by_pad = report["by_pad"]
    assert isinstance(by_pad, list) and by_pad[0]["landings"] == 1
