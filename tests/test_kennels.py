"""Pet boarding kennels: runs, stays, care logs, deposits, invoicing."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from harborlog import kennels
from harborlog.errors import MoorwiseError
from tests.conftest import ACTOR


def _run(conn: sqlite3.Connection, code: str = "K1", **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": code,
        "name": "Harbour run",
        "species": "dog",
        "size": "large",
        "max_weight_kg": 40,
        "nightly_cents": 3500,
        "deposit_cents": 10000,
        "walk_cents": 800,
    }
    kwargs.update(overrides)
    return kennels.create_run(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def _book(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "run_id": 1,
        "customer_id": 1,
        "pet_name": "Rex",
        "species": "dog",
        "weight_kg": 30,
        "vaccination_expires_on": "2028-06-01",
        "starts_on": "2027-11-01",
        "ends_on": "2027-11-05",
        "walks_per_day": 2,
    }
    kwargs.update(overrides)
    return kennels.book_kennel(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_duplicate_and_validation(seeded: sqlite3.Connection) -> None:
    run = _run(seeded)
    assert run["species"] == "dog"
    assert kennels.list_runs(seeded, species="dog")[0]["code"] == "K1"
    assert kennels.list_runs(seeded, species="cat") == []
    with pytest.raises(MoorwiseError) as caught:
        _run(seeded)
    assert caught.value.code == "duplicate_kennel_code"
    for overrides, code in [
        ({"species": "fish"}, "invalid_choice"),
        ({"size": "huge"}, "invalid_choice"),
        ({"max_weight_kg": 0}, "invalid_kennel_max_weight_kg"),
        ({"max_weight_kg": True}, "invalid_kennel_max_weight_kg"),
        ({"nightly_cents": -1}, "negative_value"),
        ({"walk_cents": -1}, "negative_value"),
    ]:
        with pytest.raises(MoorwiseError) as caught:
            _run(seeded, code="K2", **overrides)
        assert caught.value.code == code


def test_booking_gates_overlap_and_adjacency(seeded: sqlite3.Connection) -> None:
    _run(seeded)
    for overrides, code in [
        ({"species": "cat"}, "kennel_species_mismatch"),
        ({"weight_kg": 41}, "pet_exceeds_kennel_weight"),
        ({"vaccination_expires_on": "2027-11-04"}, "kennel_vaccination_expired"),
        ({"walks_per_day": 5}, "invalid_kennel_walks_per_day"),
        ({"ends_on": "2028-01-15"}, "kennel_stay_too_long"),
    ]:
        with pytest.raises(MoorwiseError) as caught:
            _book(seeded, **overrides)
        assert caught.value.code == code
    # Vaccination expiring exactly on checkout covers the stay.
    booking = _book(seeded, weight_kg=40, vaccination_expires_on="2027-11-05")
    assert booking["nights"] == 4
    assert booking["walks"] == 8
    assert booking["boarding_cents"] == 14000
    assert booking["walks_cents"] == 6400
    assert booking["total_cents"] == 20400
    assert booking["deposit_status"] == "held"
    with pytest.raises(MoorwiseError) as caught:
        _book(seeded, starts_on="2027-11-04", ends_on="2027-11-08")
    assert caught.value.code == "kennel_occupied"
    second = _book(seeded, starts_on="2027-11-05", ends_on="2027-11-07")
    assert second["id"] == 2
    assert len(kennels.list_bookings(seeded, run_id=1, status="booked")) == 2


def test_mixed_run_takes_either_species(seeded: sqlite3.Connection) -> None:
    _run(seeded, species="mixed", size="small", max_weight_kg=10)
    booking = _book(seeded, species="cat", pet_name="Miso", weight_kg=5, walks_per_day=0)
    assert booking["species"] == "cat"
    assert booking["walks_cents"] == 0


def test_lifecycle_care_invoice_and_deposit(seeded: sqlite3.Connection) -> None:
    _run(seeded)
    _book(seeded)
    with pytest.raises(MoorwiseError) as caught:
        kennels.record_care(seeded, ACTOR, booking_id=1, kind="feeding", at="2027-11-01T08:00")
    assert caught.value.code == "kennel_pet_not_checked_in"
    with pytest.raises(MoorwiseError) as caught:
        kennels.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-12-01")
    assert caught.value.code == "kennel_booking_not_checked_out"
    with pytest.raises(MoorwiseError) as caught:
        kennels.return_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "kennel_deposit_not_returnable"
    kennels.check_in(seeded, ACTOR, 1)
    log = kennels.record_care(
        seeded, ACTOR, booking_id=1, kind="walk", at="2027-11-02T09:00", notes="harbour loop"
    )
    assert log["pet_name"] == "Rex"
    kennels.record_care(seeded, ACTOR, booking_id=1, kind="feeding", at="2027-11-02T18:00")
    assert len(kennels.list_care_logs(seeded, booking_id=1)) == 2
    assert len(kennels.list_care_logs(seeded, kind="walk")) == 1
    kennels.check_out(seeded, ACTOR, 1)
    invoiced = kennels.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-12-01")
    assert invoiced["invoiced_invoice_id"] is not None
    with pytest.raises(MoorwiseError) as caught:
        kennels.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-12-01")
    assert caught.value.code == "kennel_booking_already_invoiced"
    kennels.forfeit_deposit(seeded, ACTOR, 1)
    with pytest.raises(MoorwiseError) as caught:
        kennels.return_deposit(seeded, ACTOR, 1)
    assert caught.value.code == "kennel_deposit_settled"
    report = kennels.kennels_report(seeded, date(2027, 11, 3))
    assert report["invoiced_cents"] == 20400
    assert report["pipeline_cents"] == 20400
    assert report["deposits_forfeited_cents"] == 10000
    assert report["care_logs_by_kind"] == {
        "feeding": 1,
        "walk": 1,
        "medication": 0,
        "vet": 0,
    }


def test_cancelled_deposit_and_zero_charge(seeded: sqlite3.Connection) -> None:
    _run(seeded, nightly_cents=0, walk_cents=0)
    _book(seeded, walks_per_day=0)
    kennels.check_in(seeded, ACTOR, 1)
    kennels.check_out(seeded, ACTOR, 1)
    with pytest.raises(MoorwiseError) as caught:
        kennels.invoice_booking(seeded, ACTOR, booking_id=1, due_date="2027-12-01")
    assert caught.value.code == "no_kennel_charge"
    kennels.return_deposit(seeded, ACTOR, 1)
    _book(seeded, starts_on="2027-12-01", ends_on="2027-12-03", walks_per_day=0)
    with pytest.raises(MoorwiseError) as caught:
        kennels.forfeit_deposit(seeded, ACTOR, 2)
    assert caught.value.code == "kennel_deposit_not_forfeitable"
    kennels.cancel_booking(seeded, ACTOR, 2)
    kennels.return_deposit(seeded, ACTOR, 2)
    assert kennels.get_booking(seeded, 2)["deposit_status"] == "returned"


def test_status_guard_overdue_and_report(seeded: sqlite3.Connection) -> None:
    _run(seeded)
    _book(seeded)
    with pytest.raises(MoorwiseError) as caught:
        kennels.set_run_status(seeded, ACTOR, 1, "maintenance", today=date(2027, 10, 1))
    assert caught.value.code == "kennel_has_future_bookings"
    kennels.check_in(seeded, ACTOR, 1)
    assert kennels.overdue_bookings(seeded, date(2027, 11, 5)) == []
    overdue = kennels.overdue_bookings(seeded, date(2027, 11, 6))
    assert [row["id"] for row in overdue] == [1]
    report = kennels.kennels_report(seeded, date(2027, 11, 3))
    assert report["runs"] == 1
    assert report["pets_in_residence"] == 1
    assert report["occupancy_basis_points"] == 10000
    assert report["deposits_held_cents"] == 10000
    kennels.check_out(seeded, ACTOR, 1)
    kennels.set_run_status(seeded, ACTOR, 1, "maintenance", today=date(2027, 11, 6))
    assert kennels.get_run(seeded, 1)["status"] == "maintenance"
