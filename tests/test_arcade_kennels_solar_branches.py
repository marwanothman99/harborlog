"""Branch tests for arcade, kennels and solar cleaning."""

import sqlite3
from datetime import datetime

import pytest

from harborlog import arcade, kennels, solar
from harborlog.billing import get_invoice
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def test_arcade_invoice_without_token_packs(seeded: sqlite3.Connection) -> None:
    arcade.create_room(
        seeded,
        ACTOR,
        code="ARC1",
        name="Harbour arcade",
        kind="games",
        capacity=8,
        machines=6,
        minimum_age=0,
        hourly_cents=3000,
        deposit_cents=5000,
        token_pack_cents=600,
    )
    booking = arcade.book_room(
        seeded,
        ACTOR,
        room_id=1,
        customer_id=1,
        starts_at="2027-03-01T19:00",
        ends_at="2027-03-01T20:00",
        players=4,
        youngest_age=14,
        token_packs=0,
    )
    arcade.transition_booking(seeded, ACTOR, int(booking["id"]), "completed")  # type: ignore[arg-type]
    invoiced = arcade.invoice_booking(
        seeded,
        ACTOR,
        booking_id=int(booking["id"]),
        due_date="2027-03-15",  # type: ignore[arg-type]
    )
    assert invoiced["total_cents"] == 3000
    assert len(invoiced["lines"]) == 1  # type: ignore[arg-type]


def test_kennel_invoice_without_walks(seeded: sqlite3.Connection) -> None:
    kennels.create_run(
        seeded,
        ACTOR,
        code="K1",
        name="Harbour run",
        species="dog",
        size="large",
        max_weight_kg=40,
        nightly_cents=3500,
        deposit_cents=10000,
        walk_cents=800,
    )
    booking = kennels.book_kennel(
        seeded,
        ACTOR,
        run_id=1,
        customer_id=1,
        pet_name="Rex",
        species="dog",
        weight_kg=30,
        vaccination_expires_on="2028-06-01",
        starts_on="2027-11-01",
        ends_on="2027-11-03",
        walks_per_day=0,
    )
    kennels.check_in(seeded, ACTOR, int(booking["id"]))  # type: ignore[arg-type]
    kennels.check_out(seeded, ACTOR, int(booking["id"]))  # type: ignore[arg-type]
    invoiced = kennels.invoice_booking(
        seeded,
        ACTOR,
        booking_id=int(booking["id"]),
        due_date="2027-11-15",  # type: ignore[arg-type]
    )
    invoice = get_invoice(seeded, int(invoiced["invoiced_invoice_id"]))  # type: ignore[arg-type]
    assert invoice["total_cents"] == 7000
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]


def _solar_array(conn: sqlite3.Connection, setup_cents: int = 1200) -> None:
    solar.create_array(
        conn,
        ACTOR,
        code="SOL1",
        customer_id=1,
        vessel_id=1,
        name="Cabin roof array",
        location="Cabin roof",
        mounting="vessel",
        panel_count=20,
        capacity_watts=8000,
        tilt_degrees=30,
        clean_cents_per_panel=450,
        setup_cents=setup_cents,
    )


def test_solar_window_and_completion_branches(seeded: sqlite3.Connection) -> None:
    _solar_array(seeded)
    for starts, ends, code in [
        ("2027-3-01T09:00", "2027-03-01T10:00", "invalid_datetime"),
        ("not-a-date", "2027-03-01T10:00", "invalid_datetime"),
        ("2027-03-01T10:00", "2027-03-01T10:00", "invalid_interval"),
        ("2027-03-01T09:00", "2027-03-01T18:00", "solar_job_too_long"),
    ]:
        with pytest.raises(MoorwiseError) as exc:
            solar.book_job(
                seeded,
                ACTOR,
                array_id=1,
                customer_id=1,
                method="wet",
                panels=20,
                starts_at=starts,
                ends_at=ends,
            )
        assert exc.value.code == code
    solar.book_job(
        seeded,
        ACTOR,
        array_id=1,
        customer_id=1,
        method="wet",
        panels=20,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:00",
    )
    solar.start_job(seeded, ACTOR, 1)
    with pytest.raises(MoorwiseError) as exc:
        solar.complete_job(
            seeded,
            ACTOR,
            1,
            panels_cleaned=21,
            water_litres=300,
            output_before_watts=5200,
            output_after_watts=7100,
        )
    assert exc.value.code == "solar_panels_cleaned_exceeds_booked"


def test_solar_invoice_without_setup_and_status_branches(
    seeded: sqlite3.Connection,
) -> None:
    _solar_array(seeded, setup_cents=0)
    with pytest.raises(MoorwiseError) as exc:
        solar.set_array_status(seeded, ACTOR, 1, "maintenance", now="soon")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(MoorwiseError) as exc:
        solar.overdue_jobs(seeded, now="soon")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_datetime"
    # Out-of-service to out-of-service skips the live-jobs guard.
    solar.set_array_status(seeded, ACTOR, 1, "maintenance")
    solar.set_array_status(seeded, ACTOR, 1, "retired")
    solar.set_array_status(seeded, ACTOR, 1, "available", now=datetime(2027, 1, 1))
    solar.book_job(
        seeded,
        ACTOR,
        array_id=1,
        customer_id=1,
        method="dry",
        panels=20,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T11:00",
    )
    solar.start_job(seeded, ACTOR, 1)
    solar.complete_job(
        seeded,
        ACTOR,
        1,
        panels_cleaned=20,
        water_litres=0,
        output_before_watts=5200,
        output_after_watts=7100,
    )
    invoiced = solar.invoice_job(seeded, ACTOR, job_id=1, due_date="2027-03-15")
    invoice = get_invoice(seeded, int(invoiced["invoice_id"]))  # type: ignore[arg-type]
    assert invoice["total_cents"] == 9000
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]
