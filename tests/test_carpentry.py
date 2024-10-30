"""Carpentry jobs: scheduling guards, completion, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.carpentry import (
    SCHEMA_SQL,
    cancel_job,
    carpentry_report,
    complete_job,
    get_job,
    invoice_job,
    list_jobs,
    overdue_jobs,
    schedule_job,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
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
        "description": "Replace cabin sole",
        "scheduled_on": "2027-03-01",
        "labour_cents": 40000,
        "materials_cents": 12500,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_schedule_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn, description="  Replace cabin sole  ")
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["description"] == "Replace cabin sole"
    assert job["labour_cents"] == 40000
    assert job["materials_cents"] == 12500
    assert job["total_cents"] == 52500
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [1]
    assert list_jobs(conn, status="done") == []
    assert [j["id"] for j in list_jobs(conn, vessel_id=1, customer_id=1)] == [1]
    assert list_jobs(conn, customer_id=2) == []

    with pytest.raises(ValidationError) as exc:
        make_job(conn, description="   ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, labour_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, materials_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError):
        make_job(conn, labour_cents=True)
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="2027-3-1")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="pending")
    assert exc.value.code == "invalid_choice"
    assert [j["id"] for j in list_jobs(conn)] == [1]


def test_ownership_and_active_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2)
    assert exc.value.code == "vessel_customer_mismatch"
    with pytest.raises(NotFoundError) as exc:
        make_job(conn, vessel_id=99)
    assert exc.value.code == "vessel_not_found"
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "customer_not_active"
    assert list_jobs(conn) == []


def test_transitions(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, description="Repair hatch", scheduled_on="2027-03-02")
    assert complete_job(conn, ACTOR, 1)["status"] == "done"
    assert cancel_job(conn, ACTOR, 2)["status"] == "cancelled"
    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_carpentry_job_transition"
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_carpentry_job_transition"
    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 2)
    assert exc.value.code == "invalid_carpentry_job_transition"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "carpentry_job_not_found"


def test_invoice_labour_and_materials_lines(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "carpentry_job_not_done"
    complete_job(conn, ACTOR, 1)
    job = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert job["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["customer_id"] == 1
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 52500
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Carpentry labour Analytical 2027-03-01", 1, 40000),
        ("Carpentry materials Analytical 2027-03-01", 1, 12500),
    ]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "carpentry_job_already_invoiced"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_zero_component_gets_no_line(conn: sqlite3.Connection) -> None:
    make_job(conn, labour_cents=0, materials_cents=9000)
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    lines = get_invoice(conn, 1)["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["unit_cents"]) for line in lines] == [
        ("Carpentry materials Analytical 2027-03-01", 9000)
    ]

    make_job(conn, description="Goodwill repair", labour_cents=0, materials_cents=0)
    complete_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "no_carpentry_charge"
    assert get_job(conn, 2)["invoice_id"] is None


def test_overdue_jobs(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, description="Due today", scheduled_on="2027-03-01")
    make_job(conn, description="Finished late", scheduled_on="2027-02-20")
    complete_job(conn, ACTOR, 3)
    overdue = overdue_jobs(conn, date(2027, 3, 1))
    assert [(j["id"], j["days_overdue"], j["total_cents"]) for j in overdue] == [(1, 4, 52500)]
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_report(conn: sqlite3.Connection) -> None:
    assert carpentry_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "overdue_jobs": 0,
        "pipeline_cents": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_labour_cents": 0,
        "uninvoiced_materials_cents": 0,
        "uninvoiced_done_cents": 0,
    }
    make_job(conn, scheduled_on="2027-02-25")
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    make_job(
        conn,
        description="Repair hatch",
        scheduled_on="2027-02-26",
        labour_cents=10000,
        materials_cents=2500,
    )
    complete_job(conn, ACTOR, 2)
    make_job(
        conn,
        description="Build locker",
        scheduled_on="2027-02-27",
        labour_cents=20000,
        materials_cents=5000,
    )
    make_job(conn, description="Cancelled job", scheduled_on="2027-02-28")
    cancel_job(conn, ACTOR, 4)
    assert carpentry_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 1, "done": 2, "cancelled": 1},
        "overdue_jobs": 1,
        "pipeline_cents": 25000,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 52500,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_labour_cents": 10000,
        "uninvoiced_materials_cents": 2500,
        "uninvoiced_done_cents": 12500,
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, description="Repair hatch", scheduled_on="2027-03-02")
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'carpentry_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "carpentry_job", 1, "Analytical 2027-03-01 Replace cabin sole"),
        ("schedule", "carpentry_job", 2, "Analytical 2027-03-02 Repair hatch"),
        ("complete", "carpentry_job", 1, ""),
        ("cancel", "carpentry_job", 2, ""),
        ("invoice", "carpentry_job", 1, "invoice 1"),
    ]
