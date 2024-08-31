"""Engine service: scheduling guards, invoicing split, service dues."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.billing import get_invoice
from moorwise.engines import (
    SCHEMA_SQL,
    cancel_job,
    complete_job,
    engines_report,
    get_job,
    invoice_job,
    list_jobs,
    next_service_due,
    overdue_jobs,
    schedule_job,
    service_due_report,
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
    create_vessel(
        connection,
        ACTOR,
        customer_id=2,
        name="Compiler",
        registration="REG-2",
        length_cm=900,
        beam_cm=320,
        draft_cm=160,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "vessel_id": 1,
        "customer_id": 1,
        "kind": "service",
        "scheduled_on": "2027-03-01",
        "engine_hours": 1000,
        "labour_cents": 12000,
        "parts_cents": 8500,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_schedule_and_validation(conn: sqlite3.Connection) -> None:
    job = make_job(conn)
    assert job["id"] == 1
    assert job["status"] == "scheduled"
    assert job["kind"] == "service"
    assert job["engine_hours"] == 1000
    assert job["labour_cents"] == 12000
    assert job["parts_cents"] == 8500
    assert job["total_cents"] == 20500
    assert job["next_service_due_hours"] == 1250
    assert job["invoice_id"] is None
    assert job["vessel_name"] == "Analytical"
    assert job["customer_name"] == "Ada Lovelace"
    assert [j["id"] for j in list_jobs(conn, status="scheduled")] == [1]
    assert list_jobs(conn, status="done") == []
    assert [j["id"] for j in list_jobs(conn, kind="service", vessel_id=1)] == [1]
    assert list_jobs(conn, kind="repair") == []
    assert list_jobs(conn, customer_id=2) == []

    repair = make_job(conn, kind="repair", scheduled_on="2027-03-05", engine_hours=1010)
    assert repair["next_service_due_hours"] is None

    with pytest.raises(ValidationError) as exc:
        make_job(conn, kind="tuneup", scheduled_on="2027-03-02")
    assert exc.value.code == "invalid_choice"
    for field in ("engine_hours", "labour_cents", "parts_cents"):
        with pytest.raises(ValidationError) as exc:
            make_job(conn, scheduled_on="2027-03-02", **{field: -1})
        assert exc.value.code == "negative_value"
        with pytest.raises(ValidationError):
            make_job(conn, scheduled_on="2027-03-02", **{field: True})
    with pytest.raises(ValidationError):
        make_job(conn, scheduled_on="01/03/2027")
    with pytest.raises(NotFoundError):
        get_job(conn, 99)
    with pytest.raises(ValidationError):
        list_jobs(conn, kind="tuneup")
    assert [j["id"] for j in list_jobs(conn)] == [1, 2]


def test_ownership_and_active_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2)
    assert exc.value.code == "vessel_customer_mismatch"
    assert list_jobs(conn) == []

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        make_job(conn)
    assert exc.value.code == "customer_not_active"
    assert list_jobs(conn) == []


def test_complete_cancel_and_invoice_split(conn: sqlite3.Connection) -> None:
    make_job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "engine_job_not_done"

    done = complete_job(conn, ACTOR, 1)
    assert done["status"] == "done"
    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_engine_job_transition"
    with pytest.raises(StateError) as exc:
        cancel_job(conn, ACTOR, 1)
    assert exc.value.code == "invalid_engine_job_transition"

    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["status"] == "draft"
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 20500
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("Engine service Analytical 2027-03-01 labour", 1, 12000),
        ("Engine service Analytical 2027-03-01 parts", 1, 8500),
    ]
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "engine_job_already_invoiced"
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1

    make_job(conn, kind="inspection", scheduled_on="2027-03-03", labour_cents=0, parts_cents=0)
    complete_job(conn, ACTOR, 2)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-03-15")
    assert exc.value.code == "no_engine_charge"

    # A zero component raises no line rather than a zero line.
    make_job(conn, kind="repair", scheduled_on="2027-03-04", labour_cents=6000, parts_cents=0)
    complete_job(conn, ACTOR, 3)
    invoice_job(conn, ACTOR, job_id=3, due_date="2027-03-15")
    lines = get_invoice(conn, 2)["lines"]
    assert isinstance(lines, list)
    assert [(line["description"], line["unit_cents"]) for line in lines] == [
        ("Engine repair Analytical 2027-03-04 labour", 6000)
    ]

    make_job(conn, kind="overhaul", scheduled_on="2027-03-06")
    cancelled = cancel_job(conn, ACTOR, 4)
    assert cancelled["status"] == "cancelled"
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=4, due_date="2027-03-15")
    assert exc.value.code == "engine_job_not_done"


def test_next_service_due_clock(conn: sqlite3.Connection) -> None:
    assert next_service_due(conn, 1) is None
    assert service_due_report(conn) == []
    with pytest.raises(NotFoundError):
        next_service_due(conn, 99)

    # Scheduled and cancelled services never reset the clock.
    make_job(conn)
    assert next_service_due(conn, 1) is None
    complete_job(conn, ACTOR, 1)
    due = next_service_due(conn, 1)
    assert due == {
        "vessel_id": 1,
        "vessel_name": "Analytical",
        "last_job_id": 1,
        "last_kind": "service",
        "last_service_on": "2027-03-01",
        "last_engine_hours": 1000,
        "next_service_due_hours": 1250,
    }

    # A later repair or inspection does not move the due point.
    make_job(conn, kind="repair", scheduled_on="2027-05-01", engine_hours=1200)
    complete_job(conn, ACTOR, 2)
    make_job(conn, kind="inspection", scheduled_on="2027-06-01", engine_hours=1240)
    complete_job(conn, ACTOR, 3)
    due = next_service_due(conn, 1)
    assert due is not None
    assert due["next_service_due_hours"] == 1250
    assert due["last_job_id"] == 1

    # An overhaul resets it; a cancelled later service does not.
    make_job(conn, kind="overhaul", scheduled_on="2027-07-01", engine_hours=1300)
    complete_job(conn, ACTOR, 4)
    make_job(conn, scheduled_on="2027-08-01", engine_hours=1400)
    cancel_job(conn, ACTOR, 5)
    due = next_service_due(conn, 1)
    assert due is not None
    assert due["last_kind"] == "overhaul"
    assert due["next_service_due_hours"] == 1550

    # Second vessel appears in the report, most urgent due first.
    make_job(
        conn,
        vessel_id=2,
        customer_id=2,
        scheduled_on="2027-03-02",
        engine_hours=500,
    )
    complete_job(conn, ACTOR, 6)
    report = service_due_report(conn)
    assert [(row["vessel_id"], row["next_service_due_hours"]) for row in report] == [
        (2, 750),
        (1, 1550),
    ]


def test_overdue_and_report(conn: sqlite3.Connection) -> None:
    assert engines_report(conn, date(2027, 3, 1)) == {
        "jobs_by_status": {"scheduled": 0, "done": 0, "cancelled": 0},
        "jobs_by_kind": {"service": 0, "repair": 0, "overhaul": 0, "inspection": 0},
        "by_kind": {
            kind: {
                "jobs": 0,
                "done_jobs": 0,
                "invoiced_jobs": 0,
                "invoiced_revenue_cents": 0,
                "uninvoiced_done_jobs": 0,
                "uninvoiced_done_cents": 0,
            }
            for kind in ("service", "repair", "overhaul", "inspection")
        },
        "overdue_jobs": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
        "service_due": [],
    }

    make_job(conn)  # service, done and invoiced: 20500
    complete_job(conn, ACTOR, 1)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    make_job(
        conn,
        kind="repair",
        scheduled_on="2027-03-02",
        engine_hours=1010,
        labour_cents=6000,
        parts_cents=2500,
    )
    complete_job(conn, ACTOR, 2)  # done, uninvoiced: 8500
    make_job(conn, kind="inspection", scheduled_on="2027-02-25", engine_hours=990)
    make_job(conn, kind="overhaul", scheduled_on="2027-03-10", engine_hours=1100)
    cancel_job(conn, ACTOR, 4)

    overdue = overdue_jobs(conn, date(2027, 3, 1))
    assert [(row["id"], row["days_overdue"], row["total_cents"]) for row in overdue] == [
        (3, 4, 20500)
    ]
    assert overdue_jobs(conn, date(2027, 2, 25)) == []
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 1, 9, 0))
    assert exc.value.code == "invalid_date"

    report = engines_report(conn, date(2027, 3, 1))
    assert report["jobs_by_status"] == {"scheduled": 1, "done": 2, "cancelled": 1}
    assert report["jobs_by_kind"] == {
        "service": 1,
        "repair": 1,
        "overhaul": 1,
        "inspection": 1,
    }
    by_kind = report["by_kind"]
    assert isinstance(by_kind, dict)
    assert by_kind["service"] == {
        "jobs": 1,
        "done_jobs": 1,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 20500,
        "uninvoiced_done_jobs": 0,
        "uninvoiced_done_cents": 0,
    }
    assert by_kind["repair"]["uninvoiced_done_cents"] == 8500
    assert report["overdue_jobs"] == 1
    assert report["invoiced_jobs"] == 1
    assert report["invoiced_revenue_cents"] == 20500
    assert report["uninvoiced_done_jobs"] == 1
    assert report["uninvoiced_done_cents"] == 8500
    service_due = report["service_due"]
    assert isinstance(service_due, list)
    assert [(row["vessel_id"], row["next_service_due_hours"]) for row in service_due] == [(1, 1250)]


def test_audit_sequence(conn: sqlite3.Connection) -> None:
    make_job(conn)
    make_job(conn, kind="repair", scheduled_on="2027-03-02", engine_hours=1010)
    complete_job(conn, ACTOR, 1)
    cancel_job(conn, ACTOR, 2)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'engine_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("schedule", "engine_job", 1, "service Analytical 2027-03-01 at 1000h"),
        ("schedule", "engine_job", 2, "repair Analytical 2027-03-02 at 1010h"),
        ("complete", "engine_job", 1, ""),
        ("cancel", "engine_job", 2, ""),
        ("invoice", "engine_job", 1, "invoice 1"),
    ]
