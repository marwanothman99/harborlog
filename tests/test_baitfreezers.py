"""Bait freezer lockers: monthly rentals, deposits, temperature excursions."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from harborlog import baitfreezers
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def _locker(conn: sqlite3.Connection, code: str = "BF1", **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": code,
        "location": "Bait shed",
        "capacity_kg": 50,
        "setpoint_c_x10": -220,
        "monthly_cents": 4500,
        "deposit_cents": 10000,
    }
    kwargs.update(overrides)
    return baitfreezers.create_locker(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _rent(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "locker_id": 1,
        "customer_id": 1,
        "contents": "squid",
        "declared_kg": 40,
        "starts_on": "2027-11-01",
        "ends_on": "2028-04-01",
    }
    kwargs.update(overrides)
    return baitfreezers.rent_locker(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_duplicate_and_validation(seeded: sqlite3.Connection) -> None:
    locker = _locker(seeded)
    assert locker["alarm_threshold_c_x10"] == -170
    assert baitfreezers.list_lockers(seeded, status="available")[0]["code"] == "BF1"
    assert baitfreezers.list_lockers(seeded, status="closed") == []
    with pytest.raises(MoorwiseError) as caught:
        _locker(seeded)
    assert caught.value.code == "duplicate_bait_freezer_code"
    for overrides, code in [
        ({"capacity_kg": 0}, "invalid_freezer_capacity_kg"),
        ({"capacity_kg": 501}, "invalid_freezer_capacity_kg"),
        ({"capacity_kg": True}, "invalid_freezer_capacity_kg"),
        ({"setpoint_c_x10": -49}, "invalid_freezer_setpoint"),
        ({"setpoint_c_x10": -301}, "invalid_freezer_setpoint"),
        ({"monthly_cents": -1}, "negative_value"),
        ({"deposit_cents": -1}, "negative_value"),
    ]:
        with pytest.raises(MoorwiseError) as caught:
            _locker(seeded, code="BF2", **overrides)
        assert caught.value.code == code


def test_rent_capacity_overlap_and_adjacency(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    with pytest.raises(MoorwiseError) as caught:
        _rent(seeded, declared_kg=51)
    assert caught.value.code == "bait_exceeds_capacity"
    rental = _rent(seeded, declared_kg=50)
    assert rental["monthly_cents"] == 4500
    assert rental["deposit_status"] == "held"
    with pytest.raises(MoorwiseError) as caught:
        _rent(seeded, starts_on="2028-03-01", ends_on="2028-06-01")
    assert caught.value.code == "bait_freezer_occupied"
    # Adjacent window starting the day the first ends is free.
    second = _rent(seeded, starts_on="2028-04-01", ends_on="2028-09-01")
    assert second["id"] == 2
    assert len(baitfreezers.list_rentals(seeded, locker_id=1, status="active")) == 2
    assert baitfreezers.get_rental(seeded, 1)["locker_code"] == "BF1"


def test_invoice_months_once_per_month_and_deposit_forfeit(
    seeded: sqlite3.Connection,
) -> None:
    _locker(seeded)
    _rent(seeded)
    invoice = baitfreezers.invoice_rental_months(
        seeded, ACTOR, rental_id=1, months=2, due_date="2027-12-01"
    )
    assert invoice["total_cents"] == 9000
    # Five whole months in the window; three remain billable, not four.
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.invoice_rental_months(
            seeded, ACTOR, rental_id=1, months=4, due_date="2028-01-01"
        )
    assert caught.value.code == "bait_freezer_months_exceeded"
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.return_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "bait_freezer_deposit_not_returnable"
    baitfreezers.end_rental(seeded, ACTOR, 1)
    settled = baitfreezers.forfeit_deposit(seeded, ACTOR, 1)
    assert settled["deposit_status"] == "forfeited"
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.return_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "bait_freezer_deposit_settled"
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.end_rental(seeded, ACTOR, 1)
    assert caught.value.code == "invalid_bait_freezer_rental_transition"


def test_cancelled_rental_returns_deposit_and_never_invoices(
    seeded: sqlite3.Connection,
) -> None:
    _locker(seeded)
    _rent(seeded)
    baitfreezers.cancel_rental(seeded, ACTOR, 1)
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.forfeit_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "bait_freezer_deposit_not_forfeitable"
    assert baitfreezers.return_deposit(seeded, ACTOR, 1)["deposit_status"] == "returned"
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.invoice_rental_months(
            seeded, ACTOR, rental_id=1, months=1, due_date="2027-12-01"
        )
    assert caught.value.code == "bait_freezer_rental_cancelled"
    # Cancelling frees the window for a new rental.
    assert _rent(seeded)["id"] == 2


def test_zero_rate_invoice_refused(seeded: sqlite3.Connection) -> None:
    _locker(seeded, monthly_cents=0, deposit_cents=0)
    _rent(seeded)
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.invoice_rental_months(
            seeded, ACTOR, rental_id=1, months=1, due_date="2027-12-01"
        )
    assert caught.value.code == "no_bait_freezer_charge"


def test_temperature_readings_and_excursions(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    normal = baitfreezers.record_reading(
        seeded, ACTOR, locker_id=1, recorded_at="2027-11-02T08:00", temperature_c_x10=-170
    )
    # Exactly at the alarm threshold is not an excursion; above it is.
    assert normal["excursion"] == 0
    warm = baitfreezers.record_reading(
        seeded, ACTOR, locker_id=1, recorded_at="2027-11-02T09:00", temperature_c_x10=-169
    )
    assert warm["excursion"] == 1
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.record_reading(
            seeded, ACTOR, locker_id=1, recorded_at="2027-11-02T09:00", temperature_c_x10=-200
        )
    assert caught.value.code == "duplicate_freezer_reading"
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.record_reading(
            seeded, ACTOR, locker_id=1, recorded_at="2027-11-02T10:00", temperature_c_x10=101
        )
    assert caught.value.code == "invalid_freezer_temperature"
    assert len(baitfreezers.list_readings(seeded, locker_id=1)) == 2
    assert len(baitfreezers.list_readings(seeded, excursions_only=True)) == 1
    # A later normal reading clears the locker from current excursion.
    baitfreezers.record_reading(
        seeded, ACTOR, locker_id=1, recorded_at="2027-11-02T11:00", temperature_c_x10=-220
    )
    report = baitfreezers.bait_freezers_report(seeded, date(2027, 11, 2))
    assert report["readings"] == 3
    assert report["excursions"] == 1
    assert report["lockers_in_excursion"] == 0


def test_status_guard_and_report(seeded: sqlite3.Connection) -> None:
    _locker(seeded)
    _locker(seeded, code="BF2")
    _rent(seeded)
    with pytest.raises(MoorwiseError) as caught:
        baitfreezers.set_locker_status(seeded, ACTOR, 1, "maintenance", today=date(2027, 12, 1))
    assert caught.value.code == "bait_freezer_has_active_rentals"
    report = baitfreezers.bait_freezers_report(seeded, date(2027, 12, 1))
    assert report["lockers"] == 2
    assert report["occupied"] == 1
    assert report["free"] == 1
    assert report["active_rentals"] == 1
    assert report["monthly_recurring_cents"] == 4500
    assert report["deposits_held_cents"] == 10000
    baitfreezers.end_rental(seeded, ACTOR, 1)
    assert (
        baitfreezers.set_locker_status(seeded, ACTOR, 1, "maintenance", today=date(2027, 12, 1))[
            "status"
        ]
        == "maintenance"
    )
    with pytest.raises(MoorwiseError) as caught:
        _rent(seeded, starts_on="2028-05-01", ends_on="2028-08-01")
    assert caught.value.code == "bait_freezer_not_available"
