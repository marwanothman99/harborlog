"""Outboard servicing: registry, bench lifecycle, invoicing, dues."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from harborlog.billing import get_invoice
from harborlog.errors import ConflictError, NotFoundError, StateError, ValidationError
from harborlog.outboard_motors import (
    get_motor,
    list_motors,
    register_motor,
    set_motor_status,
)
from harborlog.outboard_reports import next_service_due, outboard_report, service_due_report
from harborlog.outboards import (
    cancel_job,
    collect_job,
    get_job,
    invoice_job,
    list_jobs,
    overdue_jobs,
    ready_job,
    receive_job,
    schedule_job,
    start_job,
)
from harborlog.registry import create_customer, set_customer_status
from harborlog.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def make_motor(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "customer_id": 1,
        "serial_number": "ym-123 456",
        "make": "Yamaha",
        "model": "F40",
        "model_year": 2024,
        "horsepower_x10": 400,
        "shaft_length_cm": 51,
        "fuel_type": "petrol_four_stroke",
    }
    kwargs.update(overrides)
    return register_motor(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "motor_id": 1,
        "customer_id": 1,
        "kind": "annual_service",
        "scheduled_on": "2027-03-01",
        "promised_on": "2027-03-05",
        "engine_hours": 320,
        "labour_cents": 15000,
        "parts_cents": 9200,
        "consumables_cents": 3100,
        "disposal_cents": 700,
    }
    kwargs.update(overrides)
    return schedule_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def finish_job(conn: sqlite3.Connection, job_id: int = 1) -> dict[str, object]:
    receive_job(conn, ACTOR, job_id, "2027-03-01")
    start_job(conn, ACTOR, job_id, "2027-03-02")
    return ready_job(conn, ACTOR, job_id, "2027-03-04")


def test_register_motor_normalises_serial_and_filters(conn: sqlite3.Connection) -> None:
    motor = make_motor(conn)
    assert motor["id"] == 1
    assert motor["serial_number"] == "YM123456"
    assert motor["customer_name"] == "Ada Lovelace"
    assert motor["open_jobs"] == 0
    assert [m["id"] for m in list_motors(conn, customer_id=1)] == [1]
    assert list_motors(conn, customer_id=2) == []
    assert [m["id"] for m in list_motors(conn, fuel_type="petrol_four_stroke")] == [1]
    assert list_motors(conn, status="retired") == []

    with pytest.raises(ConflictError) as exc:
        make_motor(conn, serial_number="YM 123-456")
    assert exc.value.code == "outboard_serial_exists"
    for overrides in (
        {"serial_number": "ab!"},
        {"serial_number": "abc"},
        {"make": " "},
        {"model_year": 1949},
        {"model_year": True},
        {"horsepower_x10": 0},
        {"horsepower_x10": 5001},
        {"shaft_length_cm": 24},
        {"shaft_length_cm": 101},
        {"fuel_type": "steam"},
    ):
        with pytest.raises(ValidationError):
            make_motor(conn, **{"serial_number": "ZZ9999", **overrides})
    with pytest.raises(NotFoundError):
        get_motor(conn, 99)
    with pytest.raises(ValidationError):
        list_motors(conn, fuel_type="steam")
    with pytest.raises(ValidationError):
        list_motors(conn, customer_id=-1)


def test_motor_status_guard(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    with pytest.raises(StateError) as exc:
        set_motor_status(conn, ACTOR, 1, "active")
    assert exc.value.code == "outboard_motor_status_unchanged"
    make_job(conn)
    assert get_motor(conn, 1)["open_jobs"] == 1
    with pytest.raises(StateError) as exc:
        set_motor_status(conn, ACTOR, 1, "retired")
    assert exc.value.code == "outboard_motor_has_open_job"
    cancel_job(conn, ACTOR, 1)
    assert set_motor_status(conn, ACTOR, 1, "retired")["status"] == "retired"
    with pytest.raises(StateError) as exc:
        make_job(conn, scheduled_on="2027-04-01", promised_on="2027-04-03")
    assert exc.value.code == "outboard_motor_not_active"
    assert set_motor_status(conn, ACTOR, 1, "active")["status"] == "active"
    with pytest.raises(ValidationError):
        set_motor_status(conn, ACTOR, 1, "stored")


def test_schedule_guards(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    job = make_job(conn)
    assert job["status"] == "scheduled"
    assert job["total_cents"] == 28000
    assert job["serial_number"] == "YM123456"
    assert [j["id"] for j in list_jobs(conn, kind="annual_service", motor_id=1)] == [1]
    assert list_jobs(conn, status="ready") == []
    assert list_jobs(conn, customer_id=2) == []

    with pytest.raises(ConflictError) as exc:
        make_job(conn, kind="repair")
    assert exc.value.code == "outboard_job_already_open"
    cancel_job(conn, ACTOR, 1)
    with pytest.raises(ConflictError) as exc:
        make_job(conn, customer_id=2)
    assert exc.value.code == "outboard_motor_customer_mismatch"
    for overrides in (
        {"kind": "tuneup"},
        {"scheduled_on": "01/03/2027"},
        {"promised_on": "2027-02-28"},
        {"engine_hours": -1},
        {"engine_hours": True},
        {"labour_cents": -1},
        {"parts_cents": True},
        {"consumables_cents": -5},
        {"disposal_cents": -5},
    ):
        with pytest.raises(ValidationError):
            make_job(conn, **overrides)
    with pytest.raises(NotFoundError):
        get_job(conn, 99)
    with pytest.raises(ValidationError):
        list_jobs(conn, kind="tuneup")
    with pytest.raises(ValidationError):
        list_jobs(conn, motor_id=-1)

    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError):
        make_job(conn)


def test_lifecycle_dates_and_invoice(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    make_job(conn)
    with pytest.raises(StateError) as exc:
        start_job(conn, ACTOR, 1, "2027-03-01")
    assert exc.value.code == "invalid_outboard_job_transition"
    with pytest.raises(ValidationError):
        receive_job(conn, ACTOR, 1, "2027-02-28")
    assert receive_job(conn, ACTOR, 1, "2027-03-01")["status"] == "received"
    with pytest.raises(ValidationError):
        start_job(conn, ACTOR, 1, "2027-02-27")
    assert start_job(conn, ACTOR, 1, "2027-03-02")["status"] == "in_progress"
    with pytest.raises(StateError):
        cancel_job(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "outboard_job_not_ready"

    ready = ready_job(conn, ACTOR, 1, "2027-03-04")
    assert ready["status"] == "ready"
    assert ready["next_service_due_hours"] == 420
    assert ready["next_service_due_on"] == "2028-03-04"

    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert invoiced["invoice_id"] == 1
    invoice = get_invoice(conn, 1)
    assert invoice["total_cents"] == 28000
    lines = invoice["lines"]
    assert isinstance(lines, list)
    assert [line["unit_cents"] for line in lines] == [15000, 9200, 3100, 700]
    assert "annual service" in str(lines[0]["description"])
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-16")
    assert exc.value.code == "outboard_job_already_invoiced"

    with pytest.raises(ValidationError):
        collect_job(conn, ACTOR, 1, "2027-03-03")
    assert collect_job(conn, ACTOR, 1, "2027-03-06")["status"] == "collected"
    assert get_motor(conn, 1)["open_jobs"] == 0

    actions = [
        row[0]
        for row in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'outboard_job' ORDER BY rowid"
        )
    ]
    assert actions == ["schedule", "receive", "start", "ready", "invoice", "collect"]


def test_zero_charge_and_component_lines(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    make_job(
        conn,
        kind="diagnostic",
        labour_cents=0,
        parts_cents=0,
        consumables_cents=0,
        disposal_cents=0,
    )
    ready = finish_job(conn)
    assert ready["next_service_due_hours"] is None
    assert ready["next_service_due_on"] is None
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_outboard_charge"
    collect_job(conn, ACTOR, 1, "2027-03-05")

    make_job(
        conn,
        kind="impeller",
        scheduled_on="2027-04-01",
        promised_on="2027-04-02",
        labour_cents=8000,
        parts_cents=4500,
        consumables_cents=0,
        disposal_cents=0,
    )
    receive_job(conn, ACTOR, 2, "2027-04-01")
    start_job(conn, ACTOR, 2, "2027-04-01")
    ready_job(conn, ACTOR, 2, "2027-04-02")
    invoice_job(conn, ACTOR, job_id=2, due_date="2027-04-15")
    lines = get_invoice(conn, 1)["lines"]
    assert isinstance(lines, list)
    assert [line["unit_cents"] for line in lines] == [8000, 4500]


def test_cancel_received_frees_motor(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    make_job(conn)
    receive_job(conn, ACTOR, 1, "2027-03-01")
    cancelled = cancel_job(conn, ACTOR, 1)
    assert cancelled["status"] == "cancelled"
    assert cancelled["received_on"] == "2027-03-01"
    assert make_job(conn, kind="repair")["id"] == 2


def test_overdue_and_service_due(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    assert next_service_due(conn, 1, date(2027, 3, 1)) is None
    assert service_due_report(conn, date(2027, 3, 1)) == []
    make_job(conn)
    assert overdue_jobs(conn, date(2027, 3, 5)) == []
    overdue = overdue_jobs(conn, date(2027, 3, 8))
    assert [job["id"] for job in overdue] == [1]
    assert overdue[0]["days_overdue"] == 3
    finish_job(conn)
    assert overdue_jobs(conn, date(2027, 3, 8)) == []

    due = next_service_due(conn, 1, date(2028, 3, 4))
    assert due is not None
    assert due["next_service_due_hours"] == 420
    assert due["next_service_due_on"] == "2028-03-04"
    assert due["days_until_due"] == 0
    assert due["due_status"] == "due_today"
    assert next_service_due(conn, 1, date(2028, 3, 6))["due_status"] == "overdue"  # type: ignore[index]
    assert service_due_report(conn, date(2027, 6, 1))[0]["due_status"] == "upcoming"
    with pytest.raises(ValidationError):
        overdue_jobs(conn, datetime(2027, 3, 8, 12, 0))  # type: ignore[arg-type]
    with pytest.raises(NotFoundError):
        next_service_due(conn, 99)


def test_report(conn: sqlite3.Connection) -> None:
    make_motor(conn)
    make_motor(
        conn,
        customer_id=2,
        serial_number="EV1000",
        make="Torqeedo",
        model="Travel 1103",
        horsepower_x10=30,
        shaft_length_cm=62,
        fuel_type="electric",
    )
    make_job(conn)
    finish_job(conn)
    invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    collect_job(conn, ACTOR, 1, "2027-03-06")
    make_job(
        conn,
        motor_id=2,
        customer_id=2,
        kind="repair",
        scheduled_on="2027-03-02",
        promised_on="2027-03-03",
        labour_cents=5000,
        parts_cents=0,
        consumables_cents=0,
        disposal_cents=0,
    )
    receive_job(conn, ACTOR, 2, "2027-03-02")
    start_job(conn, ACTOR, 2, "2027-03-02")
    ready_job(conn, ACTOR, 2, "2027-03-03")

    report = outboard_report(conn, date(2028, 3, 5))
    assert report["motors"] == 2
    assert report["motors_by_status"] == {"active": 2, "retired": 0}
    assert report["motors_by_fuel"]["electric"] == 1  # type: ignore[index]
    assert report["jobs_by_status"]["collected"] == 1  # type: ignore[index]
    assert report["jobs_by_status"]["ready"] == 1  # type: ignore[index]
    assert report["jobs_by_kind"]["annual_service"] == 1  # type: ignore[index]
    assert report["open_jobs"] == 1
    assert report["overdue_jobs"] == 0
    assert report["invoiced_jobs"] == 1
    assert report["invoiced_revenue_cents"] == 28000
    assert report["uninvoiced_finished_jobs"] == 1
    assert report["uninvoiced_finished_cents"] == 5000
    assert report["service_overdue"] == 1
    by_kind = report["by_kind"]
    assert isinstance(by_kind, dict)
    assert by_kind["annual_service"]["finished_jobs"] == 1
    assert by_kind["diagnostic"]["jobs"] == 0
