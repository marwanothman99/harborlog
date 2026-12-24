"""Branch tests for karaoke, yoga and battery lockers."""

import sqlite3
from datetime import datetime

import pytest

from harborlog import (
    battery_locker_reports,
    battery_lockers,
    battery_sessions,
    karaoke,
    yoga,
)
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def _locker(conn: sqlite3.Connection, code: str = "BL1", **overrides: object) -> None:
    kwargs: dict[str, object] = {
        "code": code,
        "location": "Charging shed",
        "connector": "xt60",
        "max_watts": 100,
        "max_battery_wh": 1000,
        "session_cents": 500,
        "energy_cents_per_kwh": 60,
        "deposit_cents": 5000,
    }
    kwargs.update(overrides)
    battery_lockers.create_locker(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _charging(conn: sqlite3.Connection, locker_id: int = 1) -> int:
    session = battery_sessions.book_session(
        conn,
        ACTOR,
        locker_id=locker_id,
        customer_id=1,
        battery_serial="BAT-001",
        connector="xt60",
        battery_wh=500,
        start_percent=20,
        target_percent=80,
        starts_at="2028-01-10T09:00",
        ends_at="2028-01-10T13:00",
    )
    battery_sessions.start_session(conn, ACTOR, int(session["id"]))  # type: ignore[arg-type]
    return int(session["id"])  # type: ignore[arg-type]


def test_karaoke_invoice_without_refreshments(seeded: sqlite3.Connection) -> None:
    karaoke.create_room(
        seeded,
        ACTOR,
        code="KAR1",
        name="Harbour karaoke",
        kind="standard",
        capacity=8,
        microphones=4,
        screens=2,
        songs=1000,
        soundproof=False,
        hourly_cents=2500,
        deposit_cents=4000,
        refreshment_cents=900,
    )
    booking = karaoke.book_room(
        seeded,
        ACTOR,
        room_id=1,
        customer_id=1,
        starts_at="2027-03-01T19:00",
        ends_at="2027-03-01T20:00",
        singers=4,
        microphones_used=2,
        refreshment_packs=0,
        song_requests=0,
    )
    karaoke.transition_booking(seeded, ACTOR, int(booking["id"]), "completed")  # type: ignore[arg-type]
    invoiced = karaoke.invoice_booking(
        seeded,
        ACTOR,
        booking_id=int(booking["id"]),
        due_date="2027-03-15",  # type: ignore[arg-type]
    )
    assert invoiced["total_cents"] == 2500
    assert len(invoiced["lines"]) == 1  # type: ignore[arg-type]


def test_yoga_instructor_validation(seeded: sqlite3.Connection) -> None:
    yoga.create_studio(
        seeded,
        ACTOR,
        code="YOG1",
        name="Harbour yoga studio",
        kind="indoor",
        capacity=16,
        mats=12,
        props=8,
        heated=True,
        temperature_c=36,
        hourly_cents=2500,
        deposit_cents=4000,
        mat_cents=300,
    )
    for instructor in (123, "x" * 121):
        with pytest.raises(MoorwiseError) as caught:
            yoga.book_studio(
                seeded,
                ACTOR,
                studio_id=1,
                customer_id=1,
                starts_at="2027-03-01T09:00",
                ends_at="2027-03-01T10:00",
                participants=4,
                instructor=instructor,  # type: ignore[arg-type]
            )
        assert caught.value.code == "invalid_yoga_instructor"


def test_battery_reading_order_and_start_guards(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    session_id = _charging(seeded)
    with pytest.raises(MoorwiseError) as caught:
        battery_locker_reports.record_reading(
            seeded,
            ACTOR,
            session_id=session_id,
            recorded_at="2028-01-10T08:59",
            percent=25,
            temperature_c_x10=250,
        )
    assert caught.value.code == "battery_reading_before_start"
    with pytest.raises(MoorwiseError) as caught:
        battery_locker_reports.record_reading(
            seeded,
            ACTOR,
            session_id=session_id,
            recorded_at="2028-01-10T09:30",
            percent=10,
            temperature_c_x10=250,
        )
    assert caught.value.code == "battery_charge_went_backwards"
    battery_locker_reports.record_reading(
        seeded,
        ACTOR,
        session_id=session_id,
        recorded_at="2028-01-10T10:00",
        percent=50,
        temperature_c_x10=250,
    )
    with pytest.raises(MoorwiseError) as caught:
        battery_locker_reports.record_reading(
            seeded,
            ACTOR,
            session_id=session_id,
            recorded_at="2028-01-10T09:45",
            percent=55,
            temperature_c_x10=250,
        )
    assert caught.value.code == "battery_reading_out_of_order"


def test_battery_status_and_overdue_now_validation(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    with pytest.raises(MoorwiseError) as caught:
        battery_lockers.set_locker_status(
            seeded,
            ACTOR,
            1,
            "closed",
            now="2028-01-10",  # type: ignore[arg-type]
        )
    assert caught.value.code == "invalid_datetime"
    # Returning to available skips the live-session guard entirely.
    session_id = _charging(seeded)
    assert battery_lockers.set_locker_status(seeded, ACTOR, 1, "available")["status"] == (
        "available"
    )
    with pytest.raises(MoorwiseError) as caught:
        battery_locker_reports.overdue_sessions(seeded, now="2028-01-10")  # type: ignore[arg-type]
    assert caught.value.code == "invalid_datetime"
    # Default now: the 2028 session is not overdue yet.
    assert battery_locker_reports.overdue_sessions(seeded) == []
    overdue = battery_locker_reports.overdue_sessions(seeded, now=datetime(2028, 1, 10, 13, 1))
    assert [row["id"] for row in overdue] == [session_id]


def test_battery_complete_backwards_and_single_line_invoices(
    seeded: sqlite3.Connection,
) -> None:
    _locker(seeded, session_cents=0)
    session_id = _charging(seeded)
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.complete_session(
            seeded, ACTOR, session_id, actual_wh=100, final_percent=10
        )
    assert caught.value.code == "battery_charge_went_backwards"
    battery_sessions.complete_session(seeded, ACTOR, session_id, actual_wh=280, final_percent=80)
    invoice = battery_sessions.invoice_session(
        seeded, ACTOR, session_id=session_id, due_date="2028-01-25"
    )
    assert invoice["total_cents"] == 17
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]

    _locker(seeded, code="BL2", energy_cents_per_kwh=0)
    second = _charging(seeded, locker_id=2)
    battery_sessions.complete_session(seeded, ACTOR, second, actual_wh=280, final_percent=80)
    invoice = battery_sessions.invoice_session(
        seeded, ACTOR, session_id=second, due_date="2028-01-25"
    )
    assert invoice["total_cents"] == 500
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]
