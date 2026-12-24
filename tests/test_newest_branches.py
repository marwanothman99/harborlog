"""Branch tests for the newest modules (rounds 27-28).

Each test pins a refusal, filter or boundary branch that the module's
own happy-path tests do not reach: boolean scalars where a whole
number or flag is required, list filters, status moves that skip the
out-of-service guard, single-component invoices, and cancelled
bookings presented for invoicing.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

import pytest

from harborlog import courts, helipads, outboards, pool, trailers, watertaxi
from harborlog.billing import get_invoice
from harborlog.errors import MoorwiseError
from harborlog.outboard_motors import register_motor
from harborlog.registry import create_customer
from tests.conftest import ACTOR


def code_of(fn: object, *args: object, **kwargs: object) -> str:
    with pytest.raises(MoorwiseError) as caught:
        fn(*args, **kwargs)  # type: ignore[operator]
    return caught.value.code


def invoice_lines(conn: sqlite3.Connection, invoice: dict[str, object]) -> list[dict[str, object]]:
    lines = get_invoice(conn, int(invoice["id"]))["lines"]  # type: ignore[arg-type]
    assert isinstance(lines, list)
    return lines


# --- pool lanes ----------------------------------------------------------


def make_lane(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "LANE1",
        "name": "Harbour pool lane",
        "length_m": 25,
        "depth_cm": 140,
        "temperature_c": 28,
        "capacity": 6,
        "hourly_cents": 1800,
        "deposit_cents": 3000,
    }
    kwargs.update(overrides)
    return pool.create_lane(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_pool_boolean_dimension_refused(seeded: sqlite3.Connection) -> None:
    # True is an int in Python; a 1-metre lane must not slip through
    # the range check disguised as a boolean.
    assert code_of(make_lane, seeded, length_m=True) == "invalid_pool_length_m"
    assert code_of(make_lane, seeded, depth_cm=False) == "invalid_pool_depth_cm"
    assert code_of(make_lane, seeded, temperature_c=28.5) == "invalid_pool_temperature_c"
    assert pool.list_lanes(seeded) == []


def test_pool_booking_list_filters_and_status_round_trip(seeded: sqlite3.Connection) -> None:
    make_lane(seeded)
    pool.book_lane(
        seeded,
        ACTOR,
        lane_id=1,
        customer_id=1,
        starts_at="2027-03-01T08:00",
        ends_at="2027-03-01T09:00",
        guests=3,
    )
    pool.book_lane(
        seeded,
        ACTOR,
        lane_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T10:00",
        guests=2,
    )
    pool.transition_booking(seeded, ACTOR, 2, "cancelled")
    assert [row["id"] for row in pool.list_bookings(seeded, status="booked")] == [1]
    assert [row["id"] for row in pool.list_bookings(seeded, status="cancelled")] == [2]
    assert len(pool.list_bookings(seeded)) == 2
    assert code_of(pool.list_bookings, seeded, status="drained") == "invalid_choice"
    # Back to available skips the future-booking guard entirely.
    pool.set_lane_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 3, 2, 9, 0))
    back = pool.set_lane_status(seeded, ACTOR, 1, "available", now=datetime(2027, 2, 1, 9, 0))
    assert back["status"] == "available"


# --- courts --------------------------------------------------------------


def make_court(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "TEN1",
        "name": "Harbour court",
        "kind": "tennis",
        "surface": "hard",
        "floodlit": False,
        "hourly_cents": 1800,
        "deposit_cents": 3000,
        "racket_cents": 500,
        "ball_cents": 700,
    }
    kwargs.update(overrides)
    return courts.create_court(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def book_court(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "court_id": 1,
        "customer_id": 1,
        "starts_at": "2027-03-01T17:00",
        "ends_at": "2027-03-01T18:00",
        "players": 2,
    }
    kwargs.update(overrides)
    return courts.book_court(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_court_non_boolean_floodlit_and_players_refused(seeded: sqlite3.Connection) -> None:
    assert code_of(make_court, seeded, floodlit=1) == "invalid_court_floodlit"
    assert code_of(make_court, seeded, floodlit="yes") == "invalid_court_floodlit"
    make_court(seeded)
    assert code_of(book_court, seeded, players=True) == "invalid_court_players"
    assert code_of(book_court, seeded, players=2.0) == "invalid_court_players"
    assert courts.list_bookings(seeded) == []


def test_court_invoice_without_equipment_has_one_line(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book_court(seeded)
    book_court(seeded, starts_at="2027-03-01T18:00", ends_at="2027-03-01T19:00")
    courts.transition_booking(seeded, ACTOR, 2, "cancelled")
    assert [row["id"] for row in courts.list_bookings(seeded, status="booked")] == [1]
    assert [row["id"] for row in courts.list_bookings(seeded, status="cancelled")] == [2]
    courts.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = courts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    # One started hour, no rackets and no balls: a single line.
    assert invoice["total_cents"] == 1800
    lines = invoice_lines(seeded, invoice)
    assert len(lines) == 1
    assert lines[0]["quantity"] == 1 and lines[0]["unit_cents"] == 1800


def test_court_invoice_rackets_only_and_balls_only(seeded: sqlite3.Connection) -> None:
    make_court(seeded)
    book_court(seeded, rackets=2)
    book_court(
        seeded,
        starts_at="2027-03-01T18:00",
        ends_at="2027-03-01T19:00",
        ball_tubes=1,
    )
    courts.transition_booking(seeded, ACTOR, 1, "completed")
    courts.transition_booking(seeded, ACTOR, 2, "completed")
    rackets = courts.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert rackets["total_cents"] == 1800 + 2 * 500
    assert [line["description"] for line in invoice_lines(seeded, rackets)][1] == "Racket hire"
    balls = courts.invoice_booking(seeded, ACTOR, booking_id=2, due_date="2027-03-15")
    assert balls["total_cents"] == 1800 + 700
    assert [line["description"] for line in invoice_lines(seeded, balls)][1] == "Balls (tube)"


# --- water taxi ----------------------------------------------------------


def make_boat(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "WT1",
        "name": "Taxi One",
        "capacity": 6,
        "fare_cents": 1200,
    }
    kwargs.update(overrides)
    return watertaxi.add_boat(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_trip(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "boat_id": 1,
        "from_pier": "Marina",
        "to_pier": "Old Town",
        "departs_at": "2027-03-01T09:00",
        "duration_minutes": 25,
    }
    kwargs.update(overrides)
    return watertaxi.schedule_trip(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_taxi_status_moves_between_out_of_service_states(seeded: sqlite3.Connection) -> None:
    make_boat(seeded)
    make_trip(seeded)
    # Out of service under an upcoming trip is refused from available.
    assert (
        code_of(
            watertaxi.set_boat_status,
            seeded,
            ACTOR,
            1,
            "maintenance",
            now=datetime(2027, 2, 1, 9, 0),
        )
        == "taxi_boat_has_trips"
    )
    watertaxi.cancel_trip(seeded, ACTOR, 1)
    assert watertaxi.set_boat_status(seeded, ACTOR, 1, "maintenance")["status"] == "maintenance"
    # Maintenance to retired and back to available skip the guard:
    # only leaving "available" can strand a scheduled trip.
    assert watertaxi.set_boat_status(seeded, ACTOR, 1, "retired")["status"] == "retired"
    assert watertaxi.set_boat_status(seeded, ACTOR, 1, "available")["status"] == "available"
    assert [row["code"] for row in watertaxi.list_boats(seeded, status="available")] == ["WT1"]
    assert watertaxi.list_boats(seeded, status="retired") == []


def test_taxi_cancelled_booking_not_invoiced(seeded: sqlite3.Connection) -> None:
    make_boat(seeded)
    make_trip(seeded)
    booking = watertaxi.book_seats(
        seeded, ACTOR, trip_id=1, passenger_name="Ada", seats=2, customer_id=1
    )
    assert booking["fare_cents"] == 2400
    watertaxi.cancel_booking(seeded, ACTOR, 1)
    assert (
        code_of(watertaxi.invoice_booking, seeded, ACTOR, 1, due_date="2027-03-15")
        == "taxi_booking_cancelled"
    )
    assert [row["id"] for row in watertaxi.list_bookings(seeded, status="cancelled")] == [1]
    assert watertaxi.list_bookings(seeded, trip_id=1, customer_id=1, status="booked") == []
    assert [row["id"] for row in watertaxi.list_trips(seeded, boat_id=1, status="scheduled")] == [1]
    assert watertaxi.list_trips(seeded, boat_id=99) == []


# --- outboard servicing --------------------------------------------------


def make_motor(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "customer_id": 1,
        "serial_number": "YM123456",
        "make": "Yamaha",
        "model": "F40",
        "model_year": 2024,
        "horsepower_x10": 400,
        "shaft_length_cm": 51,
        "fuel_type": "petrol_four_stroke",
    }
    kwargs.update(overrides)
    return register_motor(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "motor_id": 1,
        "customer_id": 1,
        "kind": "annual_service",
        "scheduled_on": "2027-03-01",
        "promised_on": "2027-03-05",
        "engine_hours": 320,
        "labour_cents": 15000,
        "parts_cents": 9200,
        "consumables_cents": 3100,
        "disposal_cents": 700,
    }
    kwargs.update(overrides)
    return outboards.schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_outboard_default_transition_date_is_today(seeded: sqlite3.Connection) -> None:
    make_motor(seeded)
    today = date.today()
    make_job(
        seeded,
        scheduled_on=today.isoformat(),
        promised_on=(today + timedelta(days=4)).isoformat(),
    )
    received = outboards.receive_job(seeded, ACTOR, 1)
    assert received["status"] == "received"
    assert received["received_on"] == today.isoformat()
    started = outboards.start_job(seeded, ACTOR, 1)
    assert started["started_on"] == today.isoformat()


def test_outboard_cancel_and_list_filters(seeded: sqlite3.Connection) -> None:
    make_motor(seeded)
    make_job(seeded)
    assert [row["id"] for row in outboards.list_jobs(seeded, motor_id=1, customer_id=1)] == [1]
    assert [row["id"] for row in outboards.list_jobs(seeded, kind="annual_service")] == [1]
    assert outboards.list_jobs(seeded, kind="repair") == []
    assert code_of(outboards.list_jobs, seeded, motor_id=-1) == "negative_value"
    assert code_of(outboards.list_jobs, seeded, customer_id=True) == "negative_value"
    cancelled = outboards.cancel_job(seeded, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert [row["id"] for row in outboards.list_jobs(seeded, status="cancelled")] == [1]
    # Cancelling frees the motor for a fresh job.
    make_job(seeded, kind="diagnostic")
    assert outboards.get_job(seeded, 2)["status"] == "scheduled"


# --- helipads ------------------------------------------------------------


def make_pad(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "HP-1",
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


def book_pad(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "pad_id": 1,
        "customer_id": 1,
        "aircraft_registration": "G-ABCD",
        "aircraft_weight_kg": 3000,
        "passengers": 4,
        "starts_at": "2027-05-01T09:00",
        "duration_minutes": 90,
    }
    kwargs.update(overrides)
    return helipads.book_slot(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def land_and_depart(
    conn: sqlite3.Connection, booking_id: int, landed: str, departed: str
) -> dict[str, object]:
    helipads.land_booking(
        conn, ACTOR, booking_id, wind_knots=10, gust_knots=15, visibility_m=5000, at=landed
    )
    return helipads.depart_booking(conn, ACTOR, booking_id, at=departed)


def test_helipad_weather_check_boolean_and_unavailable_pad(seeded: sqlite3.Connection) -> None:
    make_pad(seeded)
    assert (
        code_of(
            helipads.weather_check, seeded, 1, wind_knots=True, gust_knots=15, visibility_m=5000
        )
        == "invalid_integer"
    )
    assert (
        code_of(
            helipads.weather_check, seeded, 1, wind_knots=10, gust_knots=15, visibility_m=5000.5
        )
        == "invalid_integer"
    )
    # Calm weather on a closed pad is still not a landing.
    helipads.set_pad_status(seeded, ACTOR, 1, "closed", now=datetime(2027, 4, 1, 9, 0))
    check = helipads.weather_check(seeded, 1, wind_knots=10, gust_knots=15, visibility_m=5000)
    assert check["ok"] is False
    assert check["reasons"] == ["helipad HP-1 is closed"]


def test_helipad_booking_list_filters(seeded: sqlite3.Connection) -> None:
    make_pad(seeded)
    make_pad(seeded, code="HP-2", name="South Helipad")
    book_pad(seeded)
    book_pad(seeded, pad_id=2, aircraft_registration="G-EFGH", starts_at="2027-05-01T11:00")
    assert [row["id"] for row in helipads.list_bookings(seeded, pad_id=1)] == [1]
    assert [
        row["id"] for row in helipads.list_bookings(seeded, customer_id=1, status="booked")
    ] == [
        1,
        2,
    ]
    assert helipads.list_bookings(seeded, status="departed") == []
    assert code_of(helipads.list_bookings, seeded, pad_id=-1) == "not_positive"
    assert code_of(helipads.list_bookings, seeded, customer_id=True) == "not_positive"
    assert code_of(helipads.list_bookings, seeded, status="airborne") == "invalid_choice"


def test_helipad_overdue_rejects_non_datetime(seeded: sqlite3.Connection) -> None:
    make_pad(seeded)
    book_pad(seeded)
    assert code_of(helipads.overdue_bookings, seeded, now="2027-05-01T10:31") == "invalid_datetime"
    overdue = helipads.overdue_bookings(seeded, now=datetime(2027, 5, 1, 10, 31))
    assert [row["id"] for row in overdue] == [1]


def test_helipad_invoice_single_component_lines(seeded: sqlite3.Connection) -> None:
    # Parking-only pad: no landing fee, so one parking line.
    make_pad(seeded, landing_cents=0)
    book_pad(seeded)
    departed = land_and_depart(seeded, 1, "2027-05-01T09:05", "2027-05-01T10:05")
    assert departed["charge_cents"] == 4000
    invoice = helipads.invoice_booking(seeded, ACTOR, 1, due_date="2027-05-15")
    assert invoice["total_cents"] == 4000
    lines = invoice_lines(seeded, invoice)
    assert len(lines) == 1
    assert str(lines[0]["description"]).startswith("Helipad parking")
    # Landing-only pad: free parking, so one landing line.
    make_pad(seeded, code="HP-2", name="South Helipad", hourly_cents=0)
    book_pad(seeded, pad_id=2, aircraft_registration="G-EFGH", starts_at="2027-05-02T09:00")
    departed = land_and_depart(seeded, 2, "2027-05-02T09:05", "2027-05-02T12:05")
    assert departed["parked_hours"] == 3
    assert departed["charge_cents"] == 25000
    invoice = helipads.invoice_booking(seeded, ACTOR, 2, due_date="2027-05-15")
    assert invoice["total_cents"] == 25000
    lines = invoice_lines(seeded, invoice)
    assert len(lines) == 1
    assert str(lines[0]["description"]).startswith("Helipad landing")


# --- trailer storage -----------------------------------------------------


def make_bay(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "T1",
        "max_length_cm": 900,
        "max_axles": 3,
        "base_monthly_cents": 5000,
        "per_axle_monthly_cents": 1500,
        "per_metre_monthly_cents": 700,
        "covered": True,
    }
    kwargs.update(overrides)
    return trailers.create_bay(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def book_trailer(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "bay_id": 1,
        "customer_id": 1,
        "plate": "AB-123",
        "length_cm": 650,
        "axles": 2,
        "starts_on": "2027-11-01",
        "ends_on": "2028-04-01",
    }
    kwargs.update(overrides)
    return trailers.book_trailer(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_trailer_non_text_plate_and_non_boolean_covered(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    assert code_of(book_trailer, seeded, plate=123456) == "invalid_plate"
    assert code_of(book_trailer, seeded, plate=None) == "invalid_plate"
    assert code_of(trailers.list_bays, seeded, covered="yes") == "invalid_covered"
    assert code_of(trailers.list_bays, seeded, covered=1) == "invalid_covered"
    assert [row["code"] for row in trailers.list_bays(seeded, covered=True)] == ["T1"]
    assert trailers.list_bays(seeded, covered=False) == []
    assert len(trailers.list_bays(seeded)) == 1


def test_trailer_vessel_zero_means_no_vessel(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    # The CLI passes 0 for an omitted --vessel-id; that is "no vessel",
    # not a lookup of vessel 0.
    booking = book_trailer(seeded, vessel_id=0)
    assert booking["vessel_id"] is None
    assert booking["monthly_cents"] == 12900


def test_trailer_vessel_must_belong_to_customer(seeded: sqlite3.Connection) -> None:
    make_bay(seeded)
    create_customer(seeded, ACTOR, name="Grace Hopper", email="grace@example.com")
    # Vessel 1 belongs to customer 1; customer 2 cannot store against it.
    assert code_of(book_trailer, seeded, customer_id=2, vessel_id=1) == "vessel_customer_mismatch"
    assert trailers.list_bookings(seeded) == []
    booking = book_trailer(seeded, customer_id=1, vessel_id=1)
    assert booking["vessel_id"] == 1
    assert [row["id"] for row in trailers.list_bookings(seeded, customer_id=1)] == [1]
    assert trailers.list_bookings(seeded, customer_id=2) == []
