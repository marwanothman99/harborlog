"""Pilotage: booking guards, pilot overlap, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.billing import get_invoice
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.pilotage import (
    SCHEMA_SQL,
    book_job,
    cancel_job,
    complete_job,
    get_job,
    invoice_job,
    list_jobs,
    pilotage_report,
)
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "customer_id": 1,
        "pilot_name": "Sam Pilot",
        "from_location": "North Dock",
        "to_location": "Channel",
        "scheduled_at": "2027-03-01T09:00",
        "fee_cents": 25000,
    }
    kwargs.update(overrides)
    return book_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_book_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn, pilot_name="  Sam   Pilot ")
    assert job["id"] == 1
    assert job["status"] == "booked"
    assert job["pilot_name"] == "Sam Pilot"
    assert job["from_location"] == "North Dock"
    assert job["to_location"] == "Channel"
    assert job["scheduled_at"] == "2027-03-01T09:00"
    assert job["fee_cents"] == 25000
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    assert [j["id"] for j in list_jobs(conn, status="booked")] == [1]
    assert list_jobs(conn, status="completed") == []
    assert [j["id"] for j in list_jobs(conn, pilot_name="sam pilot", vessel_id=1)] == [1]
    assert list_jobs(conn, pilot_name="Jo Pilot") == []
    assert list_jobs(conn, customer_id=2) == []

    with pytest.raises(ValidationError) as exc:
        make_job(conn, pilot_name="  ", scheduled_at="2027-03-02T09:00")
    assert exc.value.code == "blank_field"
    with pytest.raises(ConflictError) as exc:
        make_job(conn, to_location="north dock", scheduled_at="2027-03-02T09:00")
    assert exc.value.code == "same_from_to_location"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, fee_cents=-1, scheduled_at="2027-03-02T09:00")
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError):
        make_job(conn, fee_cents=True, scheduled_at="2027-03-02T09:00")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_at="2027-03-02 09:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_at="2027-02-30T09:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="running")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "pilot_job_not_found"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99, scheduled_at="2027-03-02T09:00")
    with pytest.raises(NotFoundError):
        make_job(conn, customer_id=99, scheduled_at="2027-03-02T09:00")
    # None of the refused bookings wrote anything.
    assert [j["id"] for j in list_jobs(conn)] == [1]


def test_book_requires_owner_and_active_parties(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2)
    assert exc.value.code == "vessel_customer_mismatch"

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "customer_not_active"
    set_customer_status(conn, ACTOR, 1, "active")

    conn.execute("UPDATE vessels SET status = 'removed' WHERE id = 1")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "vessel_not_active"
    assert list_jobs(conn) == []


def test_pilot_overlap_window(conn: sqlite3.Connection) -> None:
    make_job(conn)  # Sam Pilot, 09:00-11:00
    # Same pilot inside the window, however the name is spelled.
    for start in ("2027-03-01T07:01", "2027-03-01T09:00", "2027-03-01T10:59"):
        with pytest.raises(ConflictError) as exc:
            make_job(conn, pilot_name="SAM  pilot", scheduled_at=start)
        assert exc.value.code == "pilot_overlap"
    # Touching windows either side are allowed, as is another pilot.
    make_job(conn, scheduled_at="2027-03-01T07:00")
    make_job(conn, scheduled_at="2027-03-01T11:00")
    make_job(conn, pilot_name="Jo Pilot", scheduled_at="2027-03-01T09:30")
    assert [j["id"] for j in list_jobs(conn)] == [2, 1, 4, 3]

    # Cancelling frees the pilot's window for a replacement.
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn, scheduled_at="2027-03-01T09:00", fee_cents=26000)
    assert replacement["id"] == 5
    # Completing also frees it.
    complete_job(conn, ACTOR, 5)
    again = make_job(conn, scheduled_at="2027-03-01T09:00", fee_cents=27000)
    assert again["id"] == 6


def test_complete_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, pilot_name="Jo Pilot", scheduled_at="2027-03-01T09:00")
    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "completed"
    cancelled = cancel_job(conn, ACTOR, 2)
    assert cancelled["status"] == "cancelled"

    for action in (complete_job, cancel_job):
        for job_id in (1, 2):
            with pytest.raises(StateError) as exc:
                action(conn, ACTOR, job_id)
            assert exc.value.code == "invalid_pilot_job_transition"
    with pytest.raises(NotFoundError):
        complete_job(conn, ACTOR, 99)


def test_invoice_completed_job_once_as_draft(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "pilot_job_not_completed"

    complete_job(conn, ACTOR, 1)
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 25000
    assert invoice["balance_cents"] == 25000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Pilotage Analytical North Dock to Channel 2027-03-01T09:00", 1, 25000)
    ]

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "pilot_job_already_invoiced"
    # The refused second invoicing raised no second invoice.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_refuses_cancelled_and_zero_fee(conn: sqlite3.Connection) -> None:
    make_job(conn, fee_cents=0)
    make_job(conn, pilot_name="Jo Pilot", fee_cents=18000)
    cancel_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "pilot_job_not_completed"

    complete_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_pilotage_fee"
    assert get_job(conn, 1)["invoice_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    with pytest.raises(ValidationError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="15/03/2027")
    assert exc.value.code == "invalid_date"


def test_pilotage_report_by_pilot(conn: sqlite3.Connection) -> None:
    make_job(conn)  # Sam 25000, invoiced below
    make_job(conn, scheduled_at="2027-03-02T09:00")  # Sam 25000, completed uninvoiced
    make_job(conn, scheduled_at="2027-03-03T09:00", fee_cents=30000)  # Sam booked
    make_job(conn, pilot_name="Jo Pilot", fee_cents=18000)  # Jo invoiced below
    make_job(  # Jo cancelled
        conn,
        pilot_name="jo pilot",
        scheduled_at="2027-03-04T09:00",
        fee_cents=18000,
    )
    complete_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 2)
    complete_job(conn, ACTOR, 4)
    cancel_job(conn, ACTOR, 5)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice_job(conn, ACTOR, job_id=4, due_date="2027-03-15")

    assert pilotage_report(conn) == {
        "jobs_by_status": {"booked": 1, "completed": 3, "cancelled": 1},
        "by_pilot": {
            "Jo Pilot": {
                "jobs": 2,
                "booked_jobs": 0,
                "booked_fee_cents": 0,
                "completed_jobs": 1,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 18000,
                "uninvoiced_completed_jobs": 0,
                "uninvoiced_completed_cents": 0,
            },
            "Sam Pilot": {
                "jobs": 3,
                "booked_jobs": 1,
                "booked_fee_cents": 30000,
                "completed_jobs": 2,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 25000,
                "uninvoiced_completed_jobs": 1,
                "uninvoiced_completed_cents": 25000,
            },
        },
        "booked_jobs": 1,
        "booked_fee_cents": 30000,
        "invoiced_jobs": 2,
        "invoiced_revenue_cents": 43000,
        "uninvoiced_completed_jobs": 1,
        "uninvoiced_completed_cents": 25000,
    }


def test_pilotage_report_empty(conn: sqlite3.Connection) -> None:
    assert pilotage_report(conn) == {
        "jobs_by_status": {"booked": 0, "completed": 0, "cancelled": 0},
        "by_pilot": {},
        "booked_jobs": 0,
        "booked_fee_cents": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_completed_jobs": 0,
        "uninvoiced_completed_cents": 0,
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, pilot_name="Jo Pilot", fee_cents=18000)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'pilot_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (
            "book",
            "pilot_job",
            1,
            "Sam Pilot Analytical North Dock to Channel 2027-03-01T09:00",
        ),
        (
            "book",
            "pilot_job",
            2,
            "Jo Pilot Analytical North Dock to Channel 2027-03-01T09:00",
        ),
        ("complete", "pilot_job", 1, ""),
        ("cancel", "pilot_job", 2, ""),
        ("invoice", "pilot_job", 1, "invoice 1"),
    ]
