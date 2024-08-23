"""Diving services: scheduling guards, completion, invoicing, reporting."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.diving import (
    SCHEMA_SQL,
    cancel_job,
    complete_job,
    diving_report,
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
        "kind": "hull_clean",
        "scheduled_on": "2027-03-01",
        "price_cents": 15000,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_schedule_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["kind"] == "hull_clean"
    assert job["price_cents"] == 15000
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [1]
    assert list_jobs(conn, status="done") == []
    assert [j["id"] for j in list_jobs(conn, kind="hull_clean", vessel_id=1)] == [1]
    assert list_jobs(conn, kind="anode") == []
    assert list_jobs(conn, customer_id=2) == []

    with pytest.raises(ValidationError) as exc:
        make_job(conn, kind="polish", scheduled_on="2027-03-02")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        make_job(conn, price_cents=-1, scheduled_on="2027-03-02")
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError):
        make_job(conn, price_cents=True, scheduled_on="2027-03-02")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, scheduled_on="2027-02-30")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="running")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "dive_job_not_found"
    with pytest.raises(NotFoundError):
        make_job(conn, vessel_id=99, scheduled_on="2027-03-02")
    with pytest.raises(NotFoundError):
        make_job(conn, customer_id=99, scheduled_on="2027-03-02")
    # None of the refused bookings wrote anything.
    assert [j["id"] for j in list_jobs(conn)] == [1]


def test_schedule_requires_owner_and_active_parties(conn: sqlite3.Connection) -> None:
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


def test_duplicate_scheduled_job_refused_but_slot_frees(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(ConflictError) as exc:
        make_job(conn, price_cents=16000)
    assert exc.value.code == "duplicate_dive_job"
    # A different kind or a different day is a different booking.
    make_job(conn, kind="anode", price_cents=8000)
    make_job(conn, scheduled_on="2027-03-02")
    # Cancelling frees the original slot for a replacement.
    cancel_job(conn, ACTOR, 1)
    replacement = make_job(conn, price_cents=17000)
    assert replacement["id"] == 4
    assert replacement["price_cents"] == 17000
    # Completing also frees it: a second clean later the same day is
    # a new booking once the first is done, not a double booking.
    complete_job(conn, ACTOR, 4)
    again = make_job(conn, price_cents=18000)
    assert again["id"] == 5


def test_complete_and_cancel_transitions(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, kind="propeller", scheduled_on="2027-03-03", price_cents=22000)
    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "done"
    cancelled = cancel_job(conn, ACTOR, 2)
    assert cancelled["status"] == "cancelled"

    for action in (complete_job, cancel_job):
        for job_id in (1, 2):
            with pytest.raises(StateError) as exc:
                action(conn, ACTOR, job_id)
            assert exc.value.code == "invalid_dive_job_transition"
    with pytest.raises(NotFoundError):
        complete_job(conn, ACTOR, 99)


def test_invoice_done_job_once_as_draft(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "dive_job_not_done"

    complete_job(conn, ACTOR, 1)
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 15000
    assert invoice["balance_cents"] == 15000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Diving hull clean Analytical 2027-03-01", 1, 15000)
    ]

    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "dive_job_already_invoiced"
    # The refused second invoicing raised no second invoice.
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1


def test_invoice_refuses_cancelled_and_zero_price(conn: sqlite3.Connection) -> None:
    make_job(conn, kind="inspection", price_cents=0)
    make_job(conn, kind="anode", scheduled_on="2027-03-02", price_cents=8000)
    cancel_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "dive_job_not_done"

    complete_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_dive_fee"
    assert get_job(conn, 1)["invoice_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    with pytest.raises(ValidationError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="15/03/2027")
    assert exc.value.code == "invalid_date"


def test_overdue_jobs_strictly_before_today(conn: sqlite3.Connection) -> None:
    make_job(conn, scheduled_on="2027-02-25")
    make_job(conn, kind="anode", scheduled_on="2027-03-01", price_cents=8000)
    make_job(conn, kind="propeller", scheduled_on="2027-02-20", price_cents=22000)
    complete_job(conn, ACTOR, 3)
    overdue = overdue_jobs(conn, date(2027, 3, 1))
    # Due today is not overdue; the completed job never appears.
    assert [(j["id"], j["days_overdue"]) for j in overdue] == [(1, 4)]
    assert overdue_jobs(conn, date(2027, 2, 25)) == []
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))  # type: ignore[arg-type]
    assert exc.value.code == "invalid_date"


def test_diving_report_by_kind(conn: sqlite3.Connection) -> None:
    make_job(conn)  # hull_clean 15000, invoiced below
    make_job(conn, scheduled_on="2027-03-05")  # hull_clean 15000, done uninvoiced
    make_job(conn, kind="anode", scheduled_on="2027-02-20", price_cents=8000)  # overdue
    make_job(conn, kind="inspection", scheduled_on="2027-03-02", price_cents=0)  # cancelled
    make_job(conn, kind="propeller", scheduled_on="2027-03-03", price_cents=22000)  # invoiced
    complete_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 2)
    cancel_job(conn, ACTOR, 4)
    complete_job(conn, ACTOR, 5)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice_job(conn, ACTOR, job_id=5, due_date="2027-03-15")

    report = diving_report(conn, date(2027, 3, 1))
    assert report == {
        "jobs_by_status": {"scheduled": 1, "done": 3, "cancelled": 1},
        "jobs_by_kind": {
            "hull_clean": 2,
            "propeller": 1,
            "anode": 1,
            "inspection": 1,
        },
        "by_kind": {
            "hull_clean": {
                "jobs": 2,
                "done_jobs": 2,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 15000,
                "uninvoiced_done_jobs": 1,
                "uninvoiced_done_cents": 15000,
            },
            "propeller": {
                "jobs": 1,
                "done_jobs": 1,
                "invoiced_jobs": 1,
                "invoiced_revenue_cents": 22000,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            "anode": {
                "jobs": 1,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
            "inspection": {
                "jobs": 1,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            },
        },
        "overdue_jobs": 1,
        "invoiced_jobs": 2,
        "invoiced_revenue_cents": 37000,
        "uninvoiced_done_jobs": 1,
        "uninvoiced_done_cents": 15000,
    }


def test_diving_report_empty(conn: sqlite3.Connection) -> None:
    empty_kind = {
        "jobs": 0,
        "done_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }
    assert diving_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "jobs_by_kind": {"hull_clean": 0, "propeller": 0, "anode": 0, "inspection": 0},
        "by_kind": {
            "hull_clean": empty_kind,
            "propeller": empty_kind,
            "anode": empty_kind,
            "inspection": empty_kind,
        },
        "overdue_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, kind="anode", scheduled_on="2027-03-02", price_cents=8000)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'dive_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "dive_job", 1, "hull_clean Analytical 2027-03-01"),
        ("schedule", "dive_job", 2, "anode Analytical 2027-03-02"),
        ("complete", "dive_job", 1, ""),
        ("cancel", "dive_job", 2, ""),
        ("invoice", "dive_job", 1, "invoice 1"),
    ]
