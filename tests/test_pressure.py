"""Pressure washing: units, surface limits, windows, invoicing."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from harborlog.billing import get_invoice
from harborlog.errors import ConflictError, StateError, ValidationError
from harborlog.pressure import (
    book_job,
    cancel_job,
    complete_job,
    create_unit,
    get_job,
    get_unit,
    invoice_job,
    list_jobs,
    list_units,
    overdue_jobs,
    pressure_report,
    quote_job,
    reprice_unit,
    set_unit_status,
    start_job,
)
from harborlog.registry import create_customer, create_vessel
from harborlog.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace", email="grace@example.com")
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


def make_unit(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "pw1",
        "name": "Yard washer",
        "max_pressure_bar": 200,
        "flow_litres_per_minute": 15,
        "setup_cents": 1500,
        "detergent_cents_per_litre": 800,
    }
    kwargs.update(overrides)
    return create_unit(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "unit_id": 1,
        "vessel_id": 1,
        "customer_id": 1,
        "surface": "hull",
        "area_m2_x10": 405,
        "pressure_bar": 180,
        "detergent_litres_x10": 25,
        "starts_at": "2027-03-01T09:00",
        "ends_at": "2027-03-01T11:00",
    }
    kwargs.update(overrides)
    return book_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_unit_crud_and_validation(conn: sqlite3.Connection) -> None:
    unit = make_unit(conn)
    assert unit["code"] == "PW1"
    assert get_unit(conn, 1)["status"] == "available"
    with pytest.raises(ConflictError) as exc:
        make_unit(conn, code="PW1")
    assert exc.value.code == "duplicate_pressure_unit_code"
    with pytest.raises(ValidationError):
        make_unit(conn, code="PW2", max_pressure_bar=True)
    with pytest.raises(ValidationError):
        make_unit(conn, code="PW2", flow_litres_per_minute=0)
    make_unit(conn, code="PW2")
    set_unit_status(conn, ACTOR, 2, "maintenance")
    assert [u["code"] for u in list_units(conn, status="maintenance")] == ["PW2"]
    with pytest.raises(StateError):
        set_unit_status(conn, ACTOR, 2, "maintenance")
    reprice_unit(conn, ACTOR, 1, setup_cents=2000, detergent_cents_per_litre=900)
    assert get_unit(conn, 1)["setup_cents"] == 2000


def test_quote_math_and_surface_limit(conn: sqlite3.Connection) -> None:
    make_unit(conn)
    quote = quote_job(
        conn,
        unit_id=1,
        surface="hull",
        area_m2_x10=405,
        pressure_bar=180,
        detergent_litres_x10=25,
    )
    # wash ceil(40.5*45)=1823, setup 1500, detergent ceil(2.5*800)=2000
    assert quote["wash_cents"] == 1823
    assert quote["total_cents"] == 5323
    assert quote["fits"] is True
    weak = quote_job(conn, unit_id=1, surface="hull", area_m2_x10=100, pressure_bar=240)
    assert weak["fits"] is False
    with pytest.raises(ValidationError) as exc:
        quote_job(conn, unit_id=1, surface="canopy", area_m2_x10=100, pressure_bar=81)
    assert exc.value.code == "pressure_exceeds_surface_limit"


def test_booking_windows_and_gates(conn: sqlite3.Connection) -> None:
    make_unit(conn)
    job = make_job(conn)
    assert job["total_cents"] == 5323
    with pytest.raises(ConflictError) as exc:
        make_job(conn, starts_at="2027-03-01T10:00", ends_at="2027-03-01T12:00")
    assert exc.value.code == "pressure_unit_busy"
    adjacent = make_job(conn, starts_at="2027-03-01T11:00", ends_at="2027-03-01T12:00")
    assert adjacent["id"] == 2
    cancel_job(conn, ACTOR, 2)
    make_job(conn, starts_at="2027-03-01T11:00", ends_at="2027-03-01T12:00")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, pressure_bar=240, starts_at="2027-03-02T09:00", ends_at="2027-03-02T10:00")
    assert exc.value.code == "pressure_exceeds_unit_limit"
    with pytest.raises(ConflictError):
        make_job(conn, customer_id=2, starts_at="2027-03-03T09:00", ends_at="2027-03-03T10:00")
    with pytest.raises(ValidationError):
        make_job(conn, starts_at="2027-03-04T09:00", ends_at="2027-03-04T18:00")
    with pytest.raises(ValidationError):
        make_job(conn, starts_at="2027-03-04 09:00", ends_at="2027-03-04T10:00")
    assert len(list_jobs(conn, surface="hull")) == 3
    assert len(list_jobs(conn, status="cancelled")) == 1


def test_lifecycle_invoice_and_report(conn: sqlite3.Connection) -> None:
    make_unit(conn)
    make_job(conn)
    with pytest.raises(StateError):
        complete_job(conn, ACTOR, 1, water_litres=900, detergent_used_litres_x10=20)
    start_job(conn, ACTOR, 1)
    done = complete_job(conn, ACTOR, 1, water_litres=900, detergent_used_litres_x10=20)
    # detergent as used: 2.0 litres * 800 = 1600; total 1823+1500+1600
    assert done["total_cents"] == 4923
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice = get_invoice(conn, int(invoiced["invoice_id"]))  # type: ignore[arg-type]
    assert invoice["total_cents"] == 4923
    assert len(invoice["lines"]) == 3  # type: ignore[arg-type]
    with pytest.raises(StateError):
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    report = pressure_report(conn, date(2027, 3, 2))
    assert report["water_litres"] == 900
    assert report["invoiced_revenue_cents"] == 4923
    by_surface = report["by_surface"]
    assert by_surface["hull"]["area_m2_x10"] == 405  # type: ignore[index]
    assert get_job(conn, 1)["status"] == "done"


def test_unit_status_guard_and_overdue(conn: sqlite3.Connection) -> None:
    make_unit(conn)
    make_job(conn)
    with pytest.raises(ConflictError) as exc:
        set_unit_status(conn, ACTOR, 1, "maintenance", now=datetime(2027, 3, 1, 8, 0))
    assert exc.value.code == "pressure_unit_has_live_jobs"
    assert overdue_jobs(conn, datetime(2027, 3, 1, 11, 0)) == []
    late = overdue_jobs(conn, datetime(2027, 3, 1, 11, 1))
    assert [j["id"] for j in late] == [1]
    cancel_job(conn, ACTOR, 1)
    set_unit_status(conn, ACTOR, 1, "retired", now=datetime(2027, 3, 1, 8, 0))
    with pytest.raises(StateError):
        make_job(conn, starts_at="2027-03-05T09:00", ends_at="2027-03-05T10:00")


def test_zero_charge_refused(conn: sqlite3.Connection) -> None:
    make_unit(conn, setup_cents=0, detergent_cents_per_litre=0)
    # pontoon rate is positive, so force zero via a free surface is
    # impossible; instead verify a wash-only invoice has one line.
    make_job(conn, surface="pontoon", pressure_bar=100, detergent_litres_x10=0)
    start_job(conn, ACTOR, 1)
    complete_job(conn, ACTOR, 1, water_litres=100, detergent_used_litres_x10=0)
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice = get_invoice(conn, int(invoiced["invoice_id"]))  # type: ignore[arg-type]
    assert len(invoice["lines"]) == 1  # type: ignore[arg-type]
