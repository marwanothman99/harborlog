import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.moorings import (
    SCHEMA_SQL,
    book_mooring,
    create_mooring,
    list_moorings,
    list_stays,
    moorings_report,
    record_inspection,
    set_mooring_status,
    transition_stay,
)
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def seeded() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
    )
    create_mooring(
        connection,
        ACTOR,
        code="M1",
        max_length_cm=1200,
        max_weight_kg=8000,
        nightly_cents=2000,
        last_inspected_on="2027-01-01",
    )
    yield connection
    connection.close()


def _book(
    conn: sqlite3.Connection,
    start: str = "2027-06-01",
    end: str = "2027-06-08",
    weight: int = 5000,
) -> dict[str, object]:
    return book_mooring(
        conn,
        ACTOR,
        mooring_id=1,
        vessel_id=1,
        vessel_weight_kg=weight,
        starts_on=start,
        ends_on=end,
    )


def test_book_quote_and_adjacency(seeded: sqlite3.Connection) -> None:
    stay = _book(seeded)
    # 7 nights x 2000 = 14000, less 5% length-of-stay discount.
    assert stay["quoted_cents"] == 13300
    assert stay["status"] == "booked"
    adjacent = _book(seeded, "2027-06-08", "2027-06-10")
    assert adjacent["quoted_cents"] == 4000
    with pytest.raises(ConflictError) as exc:
        _book(seeded, "2027-06-07", "2027-06-09")
    assert exc.value.code == "mooring_occupied"


def test_long_stay_discount_tier(seeded: sqlite3.Connection) -> None:
    stay = _book(seeded, "2027-06-01", "2027-07-01")
    # 30 nights x 2000 = 60000, less 20%.
    assert stay["quoted_cents"] == 48000


def test_fit_boundaries(seeded: sqlite3.Connection) -> None:
    create_mooring(
        seeded,
        ACTOR,
        code="M2",
        max_length_cm=1000,
        max_weight_kg=5000,
        nightly_cents=1000,
        last_inspected_on="2027-01-01",
    )
    exact = book_mooring(
        seeded,
        ACTOR,
        mooring_id=2,
        vessel_id=1,
        vessel_weight_kg=5000,
        starts_on="2027-06-01",
        ends_on="2027-06-03",
    )
    assert exact["quoted_cents"] == 2000
    with pytest.raises(ValidationError) as exc:
        _book(seeded, weight=8001)
    assert exc.value.code == "vessel_too_heavy"
    create_vessel(
        seeded,
        ACTOR,
        customer_id=1,
        name="Longship",
        registration="REG-2",
        length_cm=1201,
        beam_cm=400,
        draft_cm=200,
    )
    with pytest.raises(ValidationError) as exc:
        book_mooring(
            seeded,
            ACTOR,
            mooring_id=1,
            vessel_id=2,
            vessel_weight_kg=1000,
            starts_on="2027-08-01",
            ends_on="2027-08-03",
        )
    assert exc.value.code == "vessel_too_long"


def test_inspection_gate(seeded: sqlite3.Connection) -> None:
    # Inspected 2027-01-01: a stay starting exactly 365 days later is fine.
    ok = _book(seeded, "2028-01-01", "2028-01-03")
    assert ok["status"] == "booked"
    with pytest.raises(StateError) as exc:
        _book(seeded, "2028-01-02", "2028-01-04")
    assert exc.value.code == "mooring_inspection_overdue"
    create_mooring(
        seeded,
        ACTOR,
        code="M9",
        max_length_cm=2000,
        max_weight_kg=9000,
        nightly_cents=1000,
    )
    with pytest.raises(StateError) as exc:
        book_mooring(
            seeded,
            ACTOR,
            mooring_id=2,
            vessel_id=1,
            vessel_weight_kg=1000,
            starts_on="2027-06-01",
            ends_on="2027-06-03",
        )
    assert exc.value.code == "mooring_inspection_overdue"
    record_inspection(seeded, ACTOR, 2, "2027-05-01", today=date(2027, 5, 2))
    booked = book_mooring(
        seeded,
        ACTOR,
        mooring_id=2,
        vessel_id=1,
        vessel_weight_kg=1000,
        starts_on="2027-06-01",
        ends_on="2027-06-03",
    )
    assert booked["quoted_cents"] == 2000
    with pytest.raises(ValidationError) as exc:
        record_inspection(seeded, ACTOR, 2, "2027-06-01", today=date(2027, 5, 2))
    assert exc.value.code == "inspection_in_future"


def test_vessel_and_mooring_state_gates(seeded: sqlite3.Connection) -> None:
    set_mooring_status(seeded, ACTOR, 1, "maintenance", today=date(2027, 1, 1))
    with pytest.raises(StateError) as exc:
        _book(seeded)
    assert exc.value.code == "mooring_not_available"
    set_mooring_status(seeded, ACTOR, 1, "available", today=date(2027, 1, 1))
    seeded.execute("UPDATE vessels SET status = 'sold' WHERE id = 1")
    with pytest.raises(StateError) as exc:
        _book(seeded)
    assert exc.value.code == "vessel_not_active"


def test_status_guard_and_transitions(seeded: sqlite3.Connection) -> None:
    stay = _book(seeded)
    with pytest.raises(StateError) as exc:
        set_mooring_status(seeded, ACTOR, 1, "closed", today=date(2027, 5, 1))
    assert exc.value.code == "mooring_has_future_stays"
    stay_id = int(str(stay["id"]))
    with pytest.raises(StateError) as exc:
        transition_stay(seeded, ACTOR, stay_id, "completed")
    assert exc.value.code == "invalid_stay_transition"
    assert transition_stay(seeded, ACTOR, stay_id, "occupied")["status"] == "occupied"
    assert transition_stay(seeded, ACTOR, stay_id, "completed")["status"] == "completed"
    second = _book(seeded, "2027-07-01", "2027-07-03")
    cancelled = transition_stay(seeded, ACTOR, int(str(second["id"])), "cancelled")
    assert cancelled["status"] == "cancelled"
    # Cancelled stay frees the window.
    assert _book(seeded, "2027-07-01", "2027-07-03")["status"] == "booked"
    assert len(list_stays(seeded, mooring_id=1)) == 3
    assert [m["code"] for m in list_moorings(seeded)] == ["M1"]


def test_duplicate_code_refused(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        create_mooring(
            seeded,
            ACTOR,
            code="M1",
            max_length_cm=1000,
            max_weight_kg=1000,
            nightly_cents=100,
        )
    assert exc.value.code == "duplicate_mooring_code"


def test_report_occupancy_and_inspections_due(seeded: sqlite3.Connection) -> None:
    _book(seeded, "2027-06-01", "2027-06-08")
    create_mooring(
        seeded,
        ACTOR,
        code="M2",
        max_length_cm=1000,
        max_weight_kg=5000,
        nightly_cents=1000,
        last_inspected_on="2026-07-15",
    )
    create_mooring(
        seeded,
        ACTOR,
        code="M3",
        max_length_cm=1000,
        max_weight_kg=5000,
        nightly_cents=1000,
    )
    report = moorings_report(seeded, date(2027, 6, 3))
    assert report["moorings_total"] == 3
    assert report["occupied_today"] == 1
    assert report["available_today"] == 2
    due = report["inspections_due"]
    assert isinstance(due, list)
    # M1 due 2028-01-01 (outside 60 days); M2 due 2027-07-15; M3 never.
    assert [entry["code"] for entry in due] == ["M2", "M3"]
    assert due[0]["inspection_due_on"] == "2027-07-15"
    assert due[0]["overdue"] is False
    assert due[1]["inspection_due_on"] is None
    assert due[1]["overdue"] is True
