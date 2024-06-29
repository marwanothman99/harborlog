"""Boat cleaning: plan generation, one-off jobs, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.billing import get_invoice
from moorwise.cleaning import (
    SCHEMA_SQL,
    cancel_job,
    cancel_plan,
    cleaning_report,
    complete_job,
    create_one_off_job,
    create_plan,
    generate_jobs,
    get_job,
    get_plan,
    invoice_job,
    list_jobs,
    list_plans,
    overdue_jobs,
    pause_plan,
    resume_plan,
    skip_job,
)
from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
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
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def make_plan(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "frequency_days": 14,
        "price_cents": 12000,
        "starts_on": "2027-01-01",
    }
    kwargs.update(overrides)
    return create_plan(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_plan_and_validation(conn: sqlite3.Connection) -> None:
    plan = make_plan(conn)
    assert plan["id"] == 1
    assert plan["status"] == "active"
    assert plan["vessel_name"] == "Analytical"
    assert plan["customer_id"] == 1
    assert [p["id"] for p in list_plans(conn, status="active")] == [1]
    assert list_plans(conn, status="paused") == []
    with pytest.raises(ValidationError):
        make_plan(conn, frequency_days=0)
    with pytest.raises(ValidationError):
        make_plan(conn, frequency_days=True)
    with pytest.raises(ValidationError):
        make_plan(conn, price_cents=-1)
    with pytest.raises(ValidationError):
        make_plan(conn, starts_on="2027-02-30")
    with pytest.raises(NotFoundError) as exc:
        make_plan(conn, vessel_id=99)
    assert exc.value.code == "vessel_not_found"
    with pytest.raises(NotFoundError) as exc:
        get_plan(conn, 99)
    assert exc.value.code == "cleaning_plan_not_found"


def test_generate_jobs_schedule_and_idempotence(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    created = generate_jobs(conn, ACTOR, "2027-02-12")
    # First job on starts_on, then every 14 days; 2027-02-12 is a
    # schedule date and is included.
    assert [j["scheduled_on"] for j in created] == [
        "2027-01-01",
        "2027-01-15",
        "2027-01-29",
        "2027-02-12",
    ]
    assert all(j["status"] == "scheduled" for j in created)
    assert all(j["price_cents"] == 12000 for j in created)
    assert all(j["plan_id"] == 1 for j in created)
    # Same and earlier horizons create nothing new.
    assert generate_jobs(conn, ACTOR, "2027-02-12") == []
    assert generate_jobs(conn, ACTOR, "2027-01-20") == []
    assert len(list_jobs(conn, plan_id=1)) == 4
    # A later horizon adds exactly the next schedule dates.
    more = generate_jobs(conn, ACTOR, "2027-03-01")
    assert [j["scheduled_on"] for j in more] == ["2027-02-26"]


def test_generate_before_start_and_skipped_not_resurrected(
    conn: sqlite3.Connection,
) -> None:
    make_plan(conn)
    assert generate_jobs(conn, ACTOR, "2026-12-31") == []
    generate_jobs(conn, ACTOR, "2027-01-15")
    skip_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    # Regeneration over the same dates leaves both terminal jobs alone.
    assert generate_jobs(conn, ACTOR, "2027-01-15") == []
    assert [(j["id"], j["status"]) for j in list_jobs(conn)] == [
        (1, "skipped"),
        (2, "cancelled"),
    ]


def test_paused_and_cancelled_plans_generate_nothing(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    make_plan(conn, frequency_days=30, price_cents=9000)
    pause_plan(conn, ACTOR, 1)
    created = generate_jobs(conn, ACTOR, "2027-01-31")
    assert {j["plan_id"] for j in created} == {2}
    assert [j["scheduled_on"] for j in created] == ["2027-01-01", "2027-01-31"]
    resume_plan(conn, ACTOR, 1)
    cancel_plan(conn, ACTOR, 2)
    # Resuming backfills plan 1's anchored schedule; plan 2 stays silent.
    created = generate_jobs(conn, ACTOR, "2027-01-31")
    assert [(j["plan_id"], j["scheduled_on"]) for j in created] == [
        (1, "2027-01-01"),
        (1, "2027-01-15"),
        (1, "2027-01-29"),
    ]


def test_plan_transitions(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    with pytest.raises(StateError) as exc:
        resume_plan(conn, ACTOR, 1)
    assert exc.value.code == "invalid_cleaning_plan_transition"
    assert pause_plan(conn, ACTOR, 1)["status"] == "paused"
    with pytest.raises(StateError):
        pause_plan(conn, ACTOR, 1)
    assert resume_plan(conn, ACTOR, 1)["status"] == "active"
    assert cancel_plan(conn, ACTOR, 1)["status"] == "cancelled"
    with pytest.raises(StateError):
        cancel_plan(conn, ACTOR, 1)
    with pytest.raises(StateError):
        pause_plan(conn, ACTOR, 1)


def test_generate_refuses_huge_horizon(conn: sqlite3.Connection) -> None:
    make_plan(conn, frequency_days=1)
    with pytest.raises(ValidationError) as exc:
        generate_jobs(conn, ACTOR, "2030-01-01")
    assert exc.value.code == "horizon_too_far"
    assert list_jobs(conn) == []


def test_one_off_job(conn: sqlite3.Connection) -> None:
    job = create_one_off_job(conn, ACTOR, vessel_id=1, scheduled_on="2027-05-10", price_cents=15000)
    assert job["plan_id"] is None
    assert job["status"] == "scheduled"
    assert job["price_cents"] == 15000
    assert job["vessel_name"] == "Analytical"
    with pytest.raises(ValidationError):
        create_one_off_job(conn, ACTOR, vessel_id=1, scheduled_on="2027-05-10", price_cents=-5)
    with pytest.raises(NotFoundError):
        create_one_off_job(conn, ACTOR, vessel_id=99, scheduled_on="2027-05-10", price_cents=100)


def test_complete_skip_cancel_and_invoice(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    generate_jobs(conn, ACTOR, "2027-01-29")
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-01-15")
    assert exc.value.code == "cleaning_job_not_done"

    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "done"
    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_cleaning_job_transition"
    with pytest.raises(StateError):
        skip_job(conn, ACTOR, 1)

    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-01-15")
    assert invoiced["invoiced_invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 12000
    assert invoice["lines"][0]["description"] == "Boat cleaning Analytical 2027-01-01"  # type: ignore[index]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-01-16")
    assert exc.value.code == "cleaning_job_already_invoiced"

    assert skip_job(conn, ACTOR, 2)["status"] == "skipped"
    with pytest.raises(StateError):
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-02-01")
    assert cancel_job(conn, ACTOR, 3)["status"] == "cancelled"
    with pytest.raises(StateError):
        complete_job(conn, ACTOR, 3)
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "cleaning_job_not_found"


def test_invoice_zero_price_job_refused(conn: sqlite3.Connection) -> None:
    job = create_one_off_job(conn, ACTOR, vessel_id=1, scheduled_on="2027-05-10", price_cents=0)
    complete_job(conn, ACTOR, int(job["id"]))  # type: ignore[arg-type]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=int(job["id"]), due_date="2027-05-20")  # type: ignore[arg-type]
    assert exc.value.code == "no_cleaning_fee"


def test_overdue_jobs_and_report(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    make_plan(conn, frequency_days=30, price_cents=9000)
    generate_jobs(conn, ACTOR, "2027-01-31")
    create_one_off_job(conn, ACTOR, vessel_id=1, scheduled_on="2027-01-10", price_cents=15000)
    # Plan 1: 01-01, 01-15, 01-29. Plan 2: 01-01, 01-31. One-off: 01-10.
    overdue = overdue_jobs(conn, date(2027, 1, 15))
    assert [(j["scheduled_on"], j["days_overdue"]) for j in overdue] == [
        ("2027-01-01", 14),
        ("2027-01-01", 14),
        ("2027-01-10", 5),
    ]
    # A job due today is not overdue.
    assert all(j["scheduled_on"] != "2027-01-15" for j in overdue)

    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-01-20")
    complete_job(conn, ACTOR, 2)

    report = cleaning_report(conn, date(2027, 1, 15))
    assert report == {
        "plans_by_status": {"active": 2, "paused": 0, "cancelled": 0},
        "active_plans": 2,
        "jobs_by_status": {"scheduled": 4, "done": 2, "skipped": 0, "cancelled": 0},
        "overdue_jobs": 2,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 12000,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 12000,
    }
    assert cleaning_report(conn, date(2027, 1, 30))["overdue_jobs"] == 3


def test_empty_report(conn: sqlite3.Connection) -> None:
    assert cleaning_report(conn, date(2027, 1, 1)) == {
        "plans_by_status": {"active": 0, "paused": 0, "cancelled": 0},
        "active_plans": 0,
        "jobs_by_status": {"scheduled": 0, "done": 0, "skipped": 0, "cancelled": 0},
        "overdue_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }
    assert overdue_jobs(conn, date(2027, 1, 1)) == []


def test_audit_trail(conn: sqlite3.Connection) -> None:
    make_plan(conn)
    generate_jobs(conn, ACTOR, "2027-01-01")
    create_one_off_job(conn, ACTOR, vessel_id=1, scheduled_on="2027-02-01", price_cents=5000)
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-01-15")
    pause_plan(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity IN ('cleaning_plan', 'cleaning_job') ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("create", "cleaning_plan", 1),
        ("generate", "cleaning_plan", 1),
        ("create", "cleaning_job", 2),
        ("done", "cleaning_job", 1),
        ("invoice", "cleaning_job", 1),
        ("paused", "cleaning_plan", 1),
    ]
