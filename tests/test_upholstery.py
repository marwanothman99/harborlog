import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel, set_customer_status
from moorwise.store import connect
from moorwise.upholstery import (
    SCHEMA_SQL,
    cancel_job,
    collect_job,
    complete_job,
    create_job,
    get_job,
    invoice_job,
    list_jobs,
    overdue_jobs,
    start_job,
    upholstery_report,
)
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


def _job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "customer_id": 1,
        "vessel_id": 1,
        "item": "  cockpit cushions  ",
        "fabric": "  navy canvas  ",
        "received_on": "2027-03-01",
        "promised_on": "2027-03-10",
        "quote_cents": 38000,
    }
    kwargs.update(overrides)
    return create_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_create_defaults_and_validation(conn: sqlite3.Connection) -> None:
    job = _job(conn)
    assert job["status"] == "received"
    assert job["item"] == "cockpit cushions"
    assert job["fabric"] == "navy canvas"
    assert job["customer_name"] == "Ada Lovelace"
    assert job["vessel_name"] == "Analytical"
    assert job["final_cents"] is None
    assert job["invoice_id"] is None
    assert get_job(conn, 1)["quote_cents"] == 38000

    bare = _job(conn, vessel_id=0, promised_on="", item="berth mattress")
    assert bare["vessel_id"] is None
    assert bare["vessel_name"] is None
    assert bare["promised_on"] is None

    same_day = _job(conn, promised_on="2027-03-01")
    assert same_day["promised_on"] == "2027-03-01"

    with pytest.raises(ValidationError) as exc:
        _job(conn, item="   ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        _job(conn, fabric="")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        _job(conn, promised_on="2027-02-28")
    assert exc.value.code == "promised_before_received"
    with pytest.raises(ValidationError) as exc:
        _job(conn, received_on="01/03/2027")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        _job(conn, quote_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        _job(conn, quote_cents=True)
    assert exc.value.code == "invalid_integer"
    with pytest.raises(NotFoundError) as exc:
        _job(conn, customer_id=99)
    assert exc.value.code == "customer_not_found"
    with pytest.raises(StateError) as exc:
        _job(conn, customer_id=2)  # vessel 1 belongs to customer 1
    assert exc.value.code == "vessel_not_owned_by_customer"
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        _job(conn, customer_id=2, vessel_id=0)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        get_job(conn, 99)
    assert exc.value.code == "upholstery_job_not_found"


def test_transitions_and_final_price(conn: sqlite3.Connection) -> None:
    _job(conn)
    with pytest.raises(StateError) as exc:
        complete_job(conn, ACTOR, 1, final_cents=39500)
    assert exc.value.code == "invalid_upholstery_job_transition"
    with pytest.raises(StateError):
        collect_job(conn, ACTOR, 1)

    assert start_job(conn, ACTOR, 1)["status"] == "in_progress"
    with pytest.raises(StateError):
        start_job(conn, ACTOR, 1)
    with pytest.raises(ValidationError) as exc:
        complete_job(conn, ACTOR, 1, final_cents=-5)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        complete_job(conn, ACTOR, 1, final_cents=True)
    assert exc.value.code == "invalid_integer"

    ready = complete_job(conn, ACTOR, 1, final_cents=39500)
    assert ready["status"] == "ready"
    assert ready["final_cents"] == 39500
    assert ready["quote_cents"] == 38000  # quote preserved, not overwritten
    with pytest.raises(StateError):
        cancel_job(conn, ACTOR, 1)  # ready work must be collected

    assert collect_job(conn, ACTOR, 1)["status"] == "collected"
    with pytest.raises(StateError):
        collect_job(conn, ACTOR, 1)
    with pytest.raises(StateError):
        cancel_job(conn, ACTOR, 1)


def test_cancel_from_bench(conn: sqlite3.Connection) -> None:
    _job(conn)
    _job(conn, item="sprayhood")
    assert cancel_job(conn, ACTOR, 1)["status"] == "cancelled"
    start_job(conn, ACTOR, 2)
    assert cancel_job(conn, ACTOR, 2)["status"] == "cancelled"
    with pytest.raises(StateError):
        start_job(conn, ACTOR, 1)


def test_invoice_once_at_final_price(conn: sqlite3.Connection) -> None:
    _job(conn)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-04-01")
    assert exc.value.code == "upholstery_job_not_ready"
    start_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 1, final_cents=39500)

    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-04-01")
    assert invoiced["invoice_id"] == 1
    line = conn.execute(
        "SELECT description, quantity, unit_cents FROM invoice_lines WHERE invoice_id = 1"
    ).fetchone()
    assert tuple(line) == (
        "Upholstery cockpit cushions in navy canvas Analytical received 2027-03-01",
        1,
        39500,
    )
    invoice = conn.execute(
        "SELECT customer_id, status, due_date FROM invoices WHERE id = 1"
    ).fetchone()
    assert tuple(invoice) == (1, "draft", "2027-04-01")

    collect_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-04-02")
    assert exc.value.code == "upholstery_job_already_invoiced"


def test_invoice_collected_and_zero_final_refused(conn: sqlite3.Connection) -> None:
    _job(conn, item="bimini top", fabric="sand acrylic")
    start_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 1, final_cents=21000)
    collect_job(conn, ACTOR, 1)
    assert invoice_job(conn, ACTOR, job_id=1, due_date="2027-04-01")["invoice_id"] == 1

    _job(conn, item="throw pillows", quote_cents=0)
    start_job(conn, ACTOR, 2)
    complete_job(conn, ACTOR, 2, final_cents=0)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=2, due_date="2027-04-01")
    assert exc.value.code == "no_upholstery_fee"


def test_overdue_bench_jobs(conn: sqlite3.Connection) -> None:
    _job(conn, promised_on="2027-03-05")  # received, overdue
    _job(conn, item="sprayhood", promised_on="2027-03-08")
    start_job(conn, ACTOR, 2)  # in progress, overdue
    _job(conn, item="berth mattress", promised_on="2027-03-10")  # due today
    _job(conn, item="saloon settee", promised_on="2027-03-01")
    start_job(conn, ACTOR, 4)
    complete_job(conn, ACTOR, 4, final_cents=15000)  # ready: not workshop's delay
    _job(conn, item="curtains", promised_on="")  # no promise

    overdue = overdue_jobs(conn, date(2027, 3, 10))
    assert [(row["id"], row["days_overdue"]) for row in overdue] == [(1, 5), (2, 2)]
    assert overdue[0]["customer_name"] == "Ada Lovelace"
    with pytest.raises(ValidationError) as exc:
        overdue_jobs(conn, datetime(2027, 3, 10, 9, 0))
    assert exc.value.code == "invalid_date"


def test_list_filters(conn: sqlite3.Connection) -> None:
    _job(conn)
    _job(conn, customer_id=2, vessel_id=0, item="sprayhood")
    start_job(conn, ACTOR, 2)
    assert [row["id"] for row in list_jobs(conn)] == [1, 2]
    assert [row["id"] for row in list_jobs(conn, customer_id=2)] == [2]
    assert [row["id"] for row in list_jobs(conn, status="received")] == [1]
    with pytest.raises(ValidationError) as exc:
        list_jobs(conn, status="done")
    assert exc.value.code == "invalid_choice"


def test_report_exact(conn: sqlite3.Connection) -> None:
    assert upholstery_report(conn, date(2027, 3, 10)) == {
        "jobs_by_status": {
            "received": 0,
            "in_progress": 0,
            "ready": 0,
            "collected": 0,
            "cancelled": 0,
        },
        "overdue_jobs": 0,
        "open_quote_cents": 0,
        "uninvoiced_ready_jobs": 0,
        "uninvoiced_ready_cents": 0,
        "quote_to_final_variance_cents": 0,
        "invoiced_jobs": 0,
        "invoiced_revenue_cents": 0,
    }
    _job(conn, promised_on="2027-03-05", quote_cents=38000)  # overdue bench
    _job(conn, item="sprayhood", quote_cents=26000)
    start_job(conn, ACTOR, 2)
    complete_job(conn, ACTOR, 2, final_cents=24500)  # ready, uninvoiced, under quote
    _job(conn, item="berth mattress", quote_cents=18000)
    start_job(conn, ACTOR, 3)
    complete_job(conn, ACTOR, 3, final_cents=19500)
    collect_job(conn, ACTOR, 3)
    invoice_job(conn, ACTOR, job_id=3, due_date="2027-04-01")
    _job(conn, item="curtains", quote_cents=6000)
    cancel_job(conn, ACTOR, 4)

    assert upholstery_report(conn, date(2027, 3, 10)) == {
        "jobs_by_status": {
            "received": 1,
            "in_progress": 0,
            "ready": 1,
            "collected": 1,
            "cancelled": 1,
        },
        "overdue_jobs": 1,
        "open_quote_cents": 38000,
        "uninvoiced_ready_jobs": 1,
        "uninvoiced_ready_cents": 24500,
        # (24500 - 26000) + (19500 - 18000) = 0: drift cancels out exactly.
        "quote_to_final_variance_cents": 0,
        "invoiced_jobs": 1,
        "invoiced_revenue_cents": 19500,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _job(conn)
    start_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 1, final_cents=39500)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-04-01")
    collect_job(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, detail FROM audit_log WHERE entity = 'upholstery_job' ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (
            "create",
            "cockpit cushions in navy canvas received 2027-03-01 quote 38000 cents",
        ),
        ("start", ""),
        ("ready", "final 39500 cents (quote 38000 cents)"),
        ("invoice", "invoice 1"),
        ("collect", ""),
    ]
