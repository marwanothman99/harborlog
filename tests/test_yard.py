import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from moorwise.yard import (
    SCHEMA_SQL,
    create_space,
    get_haul_out,
    invoice_haul_out,
    list_haul_outs,
    list_spaces,
    schedule_haul_out,
    set_space_status,
    transition_haul_out,
    yard_report,
)

ACTOR = "test-operator"


@pytest.fixture()
def yard() -> Iterator[sqlite3.Connection]:
    """One customer, one 10m vessel, and the yard tables on a fresh database."""
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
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
    yield connection
    connection.close()


def make_space(conn: sqlite3.Connection, code: str = "Y1") -> dict[str, object]:
    return create_space(conn, ACTOR, code=code, length_cm=1200, beam_cm=450)


def test_space_lifecycle_and_duplicate_code(yard: sqlite3.Connection) -> None:
    space = make_space(yard)
    assert space["code"] == "Y1"
    assert space["status"] == "available"
    assert [s["code"] for s in list_spaces(yard)] == ["Y1"]
    with pytest.raises(ConflictError) as exc:
        make_space(yard)
    assert exc.value.code == "duplicate_yard_space_code"
    closed = set_space_status(yard, ACTOR, 1, "closed")
    assert closed["status"] == "closed"
    assert list_spaces(yard, status="available") == []


def test_schedule_fit_refusal_uses_clearance(yard: sqlite3.Connection) -> None:
    # Vessel is 1000x350; with 50cm clearance it needs 1050x400.
    create_space(yard, ACTOR, code="SHORT", length_cm=1049, beam_cm=450)
    with pytest.raises(ConflictError) as exc:
        schedule_haul_out(
            yard,
            ACTOR,
            vessel_id=1,
            space_id=1,
            lift_on="2027-03-01",
            launch_on="2027-03-15",
            daily_cents=2500,
        )
    assert exc.value.code == "vessel_does_not_fit"
    create_space(yard, ACTOR, code="EXACT", length_cm=1050, beam_cm=400)
    haul = schedule_haul_out(
        yard,
        ACTOR,
        vessel_id=1,
        space_id=2,
        lift_on="2027-03-01",
        launch_on="2027-03-15",
        daily_cents=2500,
    )
    assert haul["status"] == "scheduled"
    assert haul["space_code"] == "EXACT"


def test_overlap_refused_and_adjacency_allowed(yard: sqlite3.Connection) -> None:
    make_space(yard)
    schedule_haul_out(
        yard,
        ACTOR,
        vessel_id=1,
        space_id=1,
        lift_on="2027-03-01",
        launch_on="2027-03-15",
        daily_cents=2500,
    )
    with pytest.raises(ConflictError) as exc:
        schedule_haul_out(
            yard,
            ACTOR,
            vessel_id=1,
            space_id=1,
            lift_on="2027-03-14",
            launch_on="2027-03-20",
            daily_cents=2500,
        )
    assert exc.value.code == "yard_space_occupied"
    # Half-open: lifting on the previous launch day is free.
    adjacent = schedule_haul_out(
        yard,
        ACTOR,
        vessel_id=1,
        space_id=1,
        lift_on="2027-03-15",
        launch_on="2027-03-22",
        daily_cents=2500,
    )
    assert adjacent["lift_on"] == "2027-03-15"
    assert len(list_haul_outs(yard, status="scheduled")) == 2


def test_open_ended_haul_out_blocks_indefinitely(yard: sqlite3.Connection) -> None:
    make_space(yard)
    schedule_haul_out(yard, ACTOR, vessel_id=1, space_id=1, lift_on="2027-03-01", daily_cents=2500)
    with pytest.raises(ConflictError) as exc:
        schedule_haul_out(
            yard,
            ACTOR,
            vessel_id=1,
            space_id=1,
            lift_on="2028-01-01",
            launch_on="2028-02-01",
            daily_cents=2500,
        )
    assert exc.value.code == "yard_space_occupied"
    # A new open-ended haul-out also clashes with a later fixed booking.
    make_space(yard, code="Y2")
    schedule_haul_out(
        yard,
        ACTOR,
        vessel_id=1,
        space_id=2,
        lift_on="2027-06-01",
        launch_on="2027-06-15",
        daily_cents=2500,
    )
    with pytest.raises(ConflictError) as exc:
        schedule_haul_out(
            yard,
            ACTOR,
            vessel_id=1,
            space_id=2,
            lift_on="2027-03-01",
            daily_cents=2500,
        )
    assert exc.value.code == "yard_space_occupied"


def test_cancelled_haul_out_frees_space(yard: sqlite3.Connection) -> None:
    make_space(yard)
    haul = schedule_haul_out(
        yard, ACTOR, vessel_id=1, space_id=1, lift_on="2027-03-01", daily_cents=2500
    )
    transition_haul_out(yard, ACTOR, int(str(haul["id"])), "cancelled")
    again = schedule_haul_out(
        yard, ACTOR, vessel_id=1, space_id=1, lift_on="2027-03-01", daily_cents=2500
    )
    assert again["status"] == "scheduled"


def test_space_status_blocked_by_active_haul_out(yard: sqlite3.Connection) -> None:
    make_space(yard)
    schedule_haul_out(
        yard,
        ACTOR,
        vessel_id=1,
        space_id=1,
        lift_on="2027-03-01",
        launch_on="2027-03-15",
        daily_cents=2500,
    )
    with pytest.raises(StateError) as exc:
        set_space_status(yard, ACTOR, 1, "maintenance")
    assert exc.value.code == "yard_space_has_haul_outs"


def test_transitions_and_launch_date_rules(yard: sqlite3.Connection) -> None:
    make_space(yard)
    haul = schedule_haul_out(
        yard, ACTOR, vessel_id=1, space_id=1, lift_on="2027-03-01", daily_cents=2500
    )
    haul_id = int(str(haul["id"]))
    with pytest.raises(StateError) as exc:
        transition_haul_out(yard, ACTOR, haul_id, "launched", launch_on="2027-03-10")
    assert exc.value.code == "invalid_haul_out_transition"
    in_yard = transition_haul_out(yard, ACTOR, haul_id, "in_yard")
    assert in_yard["status"] == "in_yard"
    with pytest.raises(StateError) as exc:
        transition_haul_out(yard, ACTOR, haul_id, "launched")
    assert exc.value.code == "launch_date_required"
    with pytest.raises(StateError) as exc:
        transition_haul_out(yard, ACTOR, haul_id, "launched", launch_on="2027-03-01")
    assert exc.value.code == "invalid_haul_out_interval"
    launched = transition_haul_out(yard, ACTOR, haul_id, "launched", launch_on="2027-03-15")
    assert launched["status"] == "launched"
    assert launched["launch_on"] == "2027-03-15"
    with pytest.raises(StateError):
        transition_haul_out(yard, ACTOR, haul_id, "cancelled")


def test_invoice_exact_days_to_vessel_customer(yard: sqlite3.Connection) -> None:
    make_space(yard)
    haul = schedule_haul_out(
        yard,
        ACTOR,
        vessel_id=1,
        space_id=1,
        lift_on="2027-03-01",
        launch_on="2027-03-15",
        daily_cents=2500,
    )
    haul_id = int(str(haul["id"]))
    with pytest.raises(StateError) as exc:
        invoice_haul_out(yard, ACTOR, haul_id=haul_id, due_date="2027-04-01")
    assert exc.value.code == "haul_out_not_launched"
    transition_haul_out(yard, ACTOR, haul_id, "in_yard")
    transition_haul_out(yard, ACTOR, haul_id, "launched")
    invoice = invoice_haul_out(yard, ACTOR, haul_id=haul_id, due_date="2027-04-01")
    # 14 days ashore at 2500 cents/day.
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 35000
    assert invoice["status"] == "draft"
    assert get_haul_out(yard, haul_id)["status"] == "launched"


def test_yard_report_occupancy_and_days_ashore(yard: sqlite3.Connection) -> None:
    make_space(yard)
    make_space(yard, code="Y2")
    create_space(yard, ACTOR, code="Y3", length_cm=1200, beam_cm=450)
    set_space_status(yard, ACTOR, 3, "maintenance")
    haul = schedule_haul_out(
        yard, ACTOR, vessel_id=1, space_id=1, lift_on="2027-03-01", daily_cents=2500
    )
    transition_haul_out(yard, ACTOR, int(str(haul["id"])), "in_yard")
    report = yard_report(yard, date(2027, 3, 11))
    assert report["spaces_total"] == 3
    assert report["spaces_occupied"] == 1
    assert report["spaces_free"] == 1
    in_yard = report["in_yard"]
    assert isinstance(in_yard, list)
    assert len(in_yard) == 1
    assert in_yard[0]["vessel_name"] == "Analytical"
    assert in_yard[0]["space_code"] == "Y1"
    assert in_yard[0]["days_ashore"] == 10
