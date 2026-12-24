"""Harbour crane lifts: capacity, slots, pricing, invoicing."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from harborlog import cranes
from harborlog.errors import ConflictError, NotFoundError, StateError, ValidationError
from tests.conftest import ACTOR


def add_crane(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "cr-1",
        "name": "Harbour Crane One",
        "capacity_tonnes": 20,
        "base_fee_cents": 15000,
        "per_tonne_cents": 1200,
    }
    kwargs.update(overrides)
    return cranes.add_crane(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def book(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "crane_id": 1,
        "vessel_id": 1,
        "customer_id": 1,
        "vessel_weight_kg": 8500,
        "starts_at": "2027-05-01T09:00",
        "duration_minutes": 60,
    }
    kwargs.update(overrides)
    return cranes.book_lift(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_add_crane_normalises_code_and_refuses_duplicate(seeded: sqlite3.Connection) -> None:
    crane = add_crane(seeded)
    assert crane["code"] == "CR-1"
    assert crane["status"] == "available"
    with pytest.raises(ConflictError) as exc:
        add_crane(seeded, code="CR-1")
    assert exc.value.code == "duplicate_crane_code"
    assert cranes.list_cranes(seeded)[0]["id"] == 1


def test_add_crane_validation(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        add_crane(seeded, capacity_tonnes=0)
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError):
        add_crane(seeded, base_fee_cents=-1)


def test_book_lift_quote_load_and_snapshot(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    lift = book(seeded)
    # 8500kg bills 9 tonnes: 15000 + 9 * 1200 = 25800.
    assert lift["billed_tonnes"] == 9
    assert lift["quote_cents"] == 25800
    assert lift["load_basis_points"] == 4250
    assert lift["ends_at"] == "2027-05-01T10:00"
    assert cranes.lift_quote(seeded, 1)["quote_cents"] == 25800


def test_exact_capacity_allowed_one_kilo_over_refused(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    lift = book(seeded, vessel_weight_kg=20000)
    assert lift["load_basis_points"] == 10000
    with pytest.raises(StateError) as exc:
        book(seeded, vessel_weight_kg=20001, starts_at="2027-05-01T11:00")
    assert exc.value.code == "vessel_too_heavy_for_crane"


def test_slot_overlap_half_open_and_vessel_clash(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    add_crane(seeded, code="CR-2", name="Second")
    book(seeded)
    # Touching slot on the same crane is fine.
    book(seeded, starts_at="2027-05-01T10:00")
    with pytest.raises(ConflictError) as exc:
        book(seeded, starts_at="2027-05-01T09:30")
    assert exc.value.code == "crane_slot_taken"
    # Same vessel overlapping on another crane clashes too.
    with pytest.raises(ConflictError) as exc2:
        book(seeded, crane_id=2, starts_at="2027-05-01T09:15")
    assert exc2.value.code == "vessel_already_booked_lift"
    # Cancelling frees the slot.
    cranes.cancel_lift(seeded, ACTOR, 1)
    assert book(seeded, starts_at="2027-05-01T09:00", duration_minutes=30)["status"] == "scheduled"


def test_book_requires_available_crane_and_owned_vessel(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    cranes.set_crane_status(seeded, ACTOR, 1, "maintenance")
    with pytest.raises(StateError) as exc:
        book(seeded)
    assert exc.value.code == "crane_not_available"
    cranes.set_crane_status(seeded, ACTOR, 1, "available")
    with pytest.raises(NotFoundError) as exc2:
        book(seeded, customer_id=99)
    assert exc2.value.code in {"customer_not_found", "not_found"}


def test_duration_and_datetime_validation(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    with pytest.raises(ValidationError) as exc:
        book(seeded, duration_minutes=721)
    assert exc.value.code == "lift_too_long"
    with pytest.raises(ValidationError) as exc2:
        book(seeded, starts_at="2027-05-01 09:00")
    assert exc2.value.code == "invalid_datetime"


def test_crane_status_guard_with_live_lift(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    book(seeded)
    with pytest.raises(ConflictError) as exc:
        cranes.set_crane_status(seeded, ACTOR, 1, "maintenance", now=datetime(2027, 5, 1, 8, 0))
    assert exc.value.code == "crane_has_live_lifts"
    # Once the slot is past, maintenance is allowed.
    updated = cranes.set_crane_status(
        seeded, ACTOR, 1, "maintenance", now=datetime(2027, 5, 1, 10, 0)
    )
    assert updated["status"] == "maintenance"


def test_lifecycle_and_invoice_once(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    book(seeded)
    with pytest.raises(StateError) as exc:
        cranes.complete_lift(seeded, ACTOR, 1)
    assert exc.value.code == "invalid_crane_lift_transition"
    with pytest.raises(StateError) as exc2:
        cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-05-15")
    assert exc2.value.code == "crane_lift_not_completed"
    cranes.start_lift(seeded, ACTOR, 1)
    with pytest.raises(StateError):
        cranes.cancel_lift(seeded, ACTOR, 1)
    cranes.complete_lift(seeded, ACTOR, 1)
    invoice = cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-05-15")
    assert invoice["total_cents"] == 25800
    with pytest.raises(StateError) as exc3:
        cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-05-15")
    assert exc3.value.code == "crane_lift_already_invoiced"


def test_zero_price_lift_not_invoicable(seeded: sqlite3.Connection) -> None:
    add_crane(seeded, base_fee_cents=0, per_tonne_cents=0)
    book(seeded)
    cranes.start_lift(seeded, ACTOR, 1)
    cranes.complete_lift(seeded, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-05-15")
    assert exc.value.code == "no_crane_lift_charge"


def test_overdue_and_report(seeded: sqlite3.Connection) -> None:
    add_crane(seeded)
    book(seeded)
    book(seeded, starts_at="2027-05-02T09:00")
    overdue = cranes.overdue_lifts(seeded, now=datetime(2027, 5, 1, 10, 1))
    assert [row["id"] for row in overdue] == [1]
    cranes.start_lift(seeded, ACTOR, 1)
    cranes.complete_lift(seeded, ACTOR, 1)
    cranes.invoice_lift(seeded, ACTOR, 1, due_date="2027-05-15")
    report = cranes.crane_report(seeded)
    assert report["lifted_kg"] == 8500
    assert report["pipeline_quote_cents"] == 25800
    assert report["invoiced_revenue_cents"] == 25800
    assert report["lifts_by_status"]["completed"] == 1
    by_crane = report["by_crane"]
    assert isinstance(by_crane, list) and by_crane[0]["lifted_kg"] == 8500
