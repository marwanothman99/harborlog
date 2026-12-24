"""Battery charging lockers: sessions, readings, deposits, invoicing."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from harborlog import battery_locker_reports, battery_lockers, battery_sessions
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def _locker(conn: sqlite3.Connection, code: str = "BL1", **overrides: object) -> dict[str, object]:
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
    return battery_lockers.create_locker(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _book(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "locker_id": 1,
        "customer_id": 1,
        "battery_serial": "BAT-001",
        "connector": "xt60",
        "battery_wh": 500,
        "start_percent": 20,
        "target_percent": 80,
        "starts_at": "2028-01-10T09:00",
        "ends_at": "2028-01-10T13:00",
    }
    kwargs.update(overrides)
    return battery_sessions.book_session(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_duplicate_validation_and_quote(seeded: sqlite3.Connection) -> None:
    locker = _locker(seeded, code="bl1")
    assert locker["code"] == "BL1"
    assert battery_lockers.list_lockers(seeded, connector="xt60")[0]["id"] == 1
    assert battery_lockers.list_lockers(seeded, status="closed") == []
    with pytest.raises(MoorwiseError) as caught:
        _locker(seeded)
    assert caught.value.code == "duplicate_battery_locker_code"
    for overrides, code in [
        ({"connector": "type2"}, "invalid_choice"),
        ({"max_watts": 0}, "invalid_charger_watts"),
        ({"max_watts": True}, "invalid_charger_watts"),
        ({"max_battery_wh": 100001}, "invalid_battery_wh"),
        ({"session_cents": -1}, "negative_value"),
        ({"energy_cents_per_kwh": -1}, "negative_value"),
        ({"deposit_cents": -1}, "negative_value"),
    ]:
        with pytest.raises(MoorwiseError) as caught:
            _locker(seeded, code="BL2", **overrides)
        assert caught.value.code == code
    quote = battery_lockers.quote_session(
        seeded,
        locker_id=1,
        connector="xt60",
        battery_wh=500,
        start_percent=20,
        target_percent=80,
    )
    # 60% of 500 Wh = 300 Wh; at 100 W that is 180 minutes;
    # 300 Wh at 60 cents/kWh = 18 cents on top of the 500 session fee.
    assert quote["estimated_wh"] == 300
    assert quote["required_minutes"] == 180
    assert quote["estimated_energy_cents"] == 18
    assert quote["estimated_total_cents"] == 518
    assert quote["fits"] is True
    mismatch = battery_lockers.quote_session(
        seeded,
        locker_id=1,
        connector="usb_c",
        battery_wh=500,
        start_percent=20,
        target_percent=80,
    )
    assert mismatch["fits"] is False


def test_book_gates_overlap_and_adjacency(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    for overrides, code in [
        ({"connector": "usb_c"}, "battery_connector_mismatch"),
        ({"battery_wh": 1001}, "battery_too_large"),
        ({"target_percent": 20}, "invalid_charge_target"),
        ({"start_percent": 101}, "invalid_charge_percent"),
        ({"battery_serial": "x"}, "invalid_battery_serial"),
        ({"ends_at": "2028-01-10T11:00"}, "battery_window_too_short"),
        ({"ends_at": "2028-01-11T10:00"}, "battery_session_too_long"),
        ({"ends_at": "2028-01-10T09:00"}, "invalid_interval"),
    ]:
        with pytest.raises(MoorwiseError) as caught:
            _book(seeded, **overrides)
        assert caught.value.code == code
    session = _book(seeded)
    assert session["battery_serial"] == "BAT001"
    assert session["estimated_wh"] == 300
    assert session["deposit_status"] == "held"
    with pytest.raises(MoorwiseError) as caught:
        _book(
            seeded,
            battery_serial="BAT-002",
            starts_at="2028-01-10T12:00",
            ends_at="2028-01-10T16:00",
        )
    assert caught.value.code == "battery_locker_occupied"
    _locker(seeded, code="BL2")
    with pytest.raises(MoorwiseError) as caught:
        _book(seeded, locker_id=2)
    assert caught.value.code == "battery_already_charging"
    adjacent = _book(
        seeded,
        battery_serial="BAT-002",
        starts_at="2028-01-10T13:00",
        ends_at="2028-01-10T17:00",
    )
    assert adjacent["id"] == 2
    assert len(battery_sessions.list_sessions(seeded, locker_id=1, status="booked")) == 2
    assert battery_sessions.get_session(seeded, 1)["locker_code"] == "BL1"


def test_lifecycle_invoice_deposit_and_report(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    _book(seeded)
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.complete_session(seeded, ACTOR, 1, actual_wh=280, final_percent=78)
    assert caught.value.code == "invalid_battery_session_transition"
    battery_sessions.start_session(seeded, ACTOR, 1)
    normal = battery_locker_reports.record_reading(
        seeded,
        ACTOR,
        session_id=1,
        recorded_at="2028-01-10T10:00",
        percent=50,
        temperature_c_x10=300,
        voltage_mv=42000,
    )
    assert normal["alert"] == 0
    assert normal["alert_reason"] == ""
    hot = battery_locker_reports.record_reading(
        seeded,
        ACTOR,
        session_id=1,
        recorded_at="2028-01-10T11:00",
        percent=85,
        temperature_c_x10=460,
    )
    assert hot["alert"] == 1
    assert hot["alert_reason"] == "temperature+over_target"
    with pytest.raises(MoorwiseError) as caught:
        battery_locker_reports.record_reading(
            seeded,
            ACTOR,
            session_id=1,
            recorded_at="2028-01-10T11:00",
            percent=86,
            temperature_c_x10=300,
        )
    assert caught.value.code == "duplicate_battery_reading"
    with pytest.raises(MoorwiseError) as caught:
        battery_locker_reports.record_reading(
            seeded,
            ACTOR,
            session_id=1,
            recorded_at="2028-01-10T12:00",
            percent=80,
            temperature_c_x10=300,
        )
    assert caught.value.code == "battery_charge_went_backwards"
    assert len(battery_locker_reports.list_readings(seeded, alerts_only=True)) == 1
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.complete_session(seeded, ACTOR, 1, actual_wh=501, final_percent=78)
    assert caught.value.code == "battery_energy_exceeds_capacity"
    done = battery_sessions.complete_session(seeded, ACTOR, 1, actual_wh=280, final_percent=78)
    # 280 Wh at 60 cents/kWh ceilings to 17 cents; 500 + 17 = 517.
    assert done["energy_cents"] == 17
    assert done["total_cents"] == 517
    invoice = battery_sessions.invoice_session(seeded, ACTOR, session_id=1, due_date="2028-02-01")
    assert invoice["total_cents"] == 517
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.invoice_session(seeded, ACTOR, session_id=1, due_date="2028-02-01")
    assert caught.value.code == "battery_session_already_invoiced"
    settled = battery_sessions.forfeit_deposit(seeded, ACTOR, 1)
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.return_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "battery_deposit_settled"
    report = battery_locker_reports.battery_lockers_report(seeded)
    assert report["lockers"] == 1
    assert report["delivered_wh"] == 280
    assert report["alerts"] == 1
    assert report["deposits_forfeited_cents"] == 5000
    assert report["invoiced_cents"] == 517


def test_cancel_deposit_reprice_snapshot_and_status_guard(
    seeded: sqlite3.Connection,
) -> None:
    _locker(seeded)
    _book(seeded)
    with pytest.raises(MoorwiseError) as caught:
        battery_lockers.set_locker_status(
            seeded, ACTOR, 1, "maintenance", now=datetime(2028, 1, 10, 8, 0)
        )
    assert caught.value.code == "battery_locker_has_live_sessions"
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.return_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "battery_deposit_not_returnable"
    battery_sessions.cancel_session(seeded, ACTOR, 1)
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.forfeit_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "battery_deposit_not_forfeitable"
    assert battery_sessions.return_deposit(seeded, ACTOR, 1)["deposit_status"] == "returned"
    repriced = battery_lockers.reprice_locker(
        seeded, ACTOR, 1, session_cents=600, energy_cents_per_kwh=70, deposit_cents=6000
    )
    assert repriced["session_cents"] == 600
    # The cancelled session keeps its snapshot.
    assert battery_sessions.get_session(seeded, 1)["session_cents"] == 500
    assert (
        battery_lockers.set_locker_status(
            seeded, ACTOR, 1, "maintenance", now=datetime(2028, 1, 10, 8, 0)
        )["status"]
        == "maintenance"
    )
    with pytest.raises(MoorwiseError) as caught:
        _book(seeded, battery_serial="BAT-003")
    assert caught.value.code == "battery_locker_not_available"


def test_zero_charge_and_overdue(seeded: sqlite3.Connection) -> None:
    _locker(seeded, session_cents=0, energy_cents_per_kwh=0, deposit_cents=0)
    _book(seeded)
    overdue = battery_locker_reports.overdue_sessions(seeded, datetime(2028, 1, 10, 13, 1))
    assert [row["id"] for row in overdue] == [1]
    assert battery_locker_reports.overdue_sessions(seeded, datetime(2028, 1, 10, 13, 0)) == []
    battery_sessions.start_session(seeded, ACTOR, 1)
    battery_sessions.complete_session(seeded, ACTOR, 1, actual_wh=300, final_percent=80)
    with pytest.raises(MoorwiseError) as caught:
        battery_sessions.invoice_session(seeded, ACTOR, session_id=1, due_date="2028-02-01")
    assert caught.value.code == "no_battery_charge"
