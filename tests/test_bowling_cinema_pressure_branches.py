"""Branch tests for bowling, cinema and pressure washing."""

import sqlite3
from datetime import datetime

import pytest

from harborlog import bowling
from harborlog.billing import get_invoice
from harborlog.cinema import add_room, book_seats, schedule_screening
from harborlog.cinema_reports import invoice_booking
from harborlog.errors import MoorwiseError
from harborlog.pressure import book_job, create_unit, list_units, overdue_jobs, set_unit_status
from tests.conftest import ACTOR


def test_bowling_no_shoe_invoice_and_bumpers_type(seeded: sqlite3.Connection) -> None:
    bowling.create_lane(
        seeded,
        ACTOR,
        code="B1",
        name="Lane",
        kind="tenpin",
        pinsetter="freefall",
        bumpers=True,
        hourly_cents=2400,
        deposit_cents=0,
        shoe_cents=400,
    )
    with pytest.raises(MoorwiseError) as exc:
        bowling.book_lane(
            seeded,
            ACTOR,
            lane_id=1,
            customer_id=1,
            starts_at="2027-03-01T10:00",
            ends_at="2027-03-01T11:00",
            players=2,
            games=1,
            shoes=0,
            bumpers="yes",  # type: ignore[arg-type]
        )
    assert exc.value.code == "invalid_bowling_bumpers"
    booking = bowling.book_lane(
        seeded,
        ACTOR,
        lane_id=1,
        customer_id=1,
        starts_at="2027-03-01T10:00",
        ends_at="2027-03-01T11:00",
        players=2,
        games=1,
        shoes=0,
        bumpers=False,
    )
    bowling.transition_booking(seeded, ACTOR, 1, "completed")
    invoice = bowling.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-03-15")
    assert invoice["total_cents"] == 2400
    assert len(get_invoice(seeded, int(invoice["id"]))["lines"]) == 1  # type: ignore[arg-type]
    assert booking["shoes"] == 0


def test_cinema_zero_fare_invoice_refused(seeded: sqlite3.Connection) -> None:
    add_room(
        seeded,
        ACTOR,
        code="SCR1",
        name="Screen",
        capacity=10,
        ticket_cents=0,
        format="standard",
        accessible_seats=0,
    )
    schedule_screening(
        seeded,
        ACTOR,
        room_id=1,
        film_title="Free",
        starts_at="2027-03-01T19:00",
        runtime_minutes=90,
    )
    book_seats(seeded, ACTOR, screening_id=1, guest_name="Ada", seats=2, customer_id=1)
    with pytest.raises(MoorwiseError) as exc:
        invoice_booking(seeded, ACTOR, 1, due_date="2027-03-15")
    assert exc.value.code == "no_cinema_fare"


def _unit(conn: sqlite3.Connection) -> None:
    create_unit(
        conn,
        ACTOR,
        code="PW1",
        name="Washer",
        max_pressure_bar=300,
        flow_litres_per_minute=15,
        setup_cents=1000,
        detergent_cents_per_litre=800,
    )


def test_pressure_window_and_overdue_branches(seeded: sqlite3.Connection) -> None:
    _unit(seeded)
    base = {
        "unit_id": 1,
        "vessel_id": 1,
        "customer_id": 1,
        "surface": "hull",
        "area_m2_x10": 100,
        "pressure_bar": 100,
        "detergent_litres_x10": 0,
    }
    with pytest.raises(MoorwiseError) as exc:
        book_job(seeded, ACTOR, starts_at="2027-3-01T10:00", ends_at="2027-03-01T11:00", **base)
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(MoorwiseError) as exc:
        book_job(seeded, ACTOR, starts_at="2027-03-01T10:00", ends_at="2027-03-01T19:00", **base)
    assert exc.value.code == "pressure_job_too_long"
    with pytest.raises(MoorwiseError) as exc:
        book_job(seeded, ACTOR, starts_at="2027-03-01T11:00", ends_at="2027-03-01T11:00", **base)
    assert exc.value.code == "invalid_interval"
    with pytest.raises(MoorwiseError) as exc:
        overdue_jobs(seeded, now="2027-03-01")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_datetime"
    assert overdue_jobs(seeded, now=datetime(2027, 3, 1)) == []


def test_pressure_unit_list_and_status_round_trip(seeded: sqlite3.Connection) -> None:
    _unit(seeded)
    assert [u["code"] for u in list_units(seeded)] == ["PW1"]
    set_unit_status(seeded, ACTOR, 1, "maintenance")
    # maintenance -> retired skips the live-jobs guard (only from available)
    assert set_unit_status(seeded, ACTOR, 1, "retired")["status"] == "retired"
    assert set_unit_status(seeded, ACTOR, 1, "available")["status"] == "available"
