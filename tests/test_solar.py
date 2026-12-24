"""Solar panel cleaning: arrays, methods, output gain, invoicing."""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from harborlog.billing import get_invoice
from harborlog.errors import ConflictError, StateError, ValidationError
from harborlog.registry import create_customer, create_vessel
from harborlog.solar import (
    book_job,
    cancel_job,
    complete_job,
    create_array,
    get_array,
    get_job,
    invoice_job,
    list_arrays,
    list_jobs,
    overdue_jobs,
    quote_job,
    reprice_array,
    set_array_status,
    solar_report,
    start_job,
)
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


def make_array(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "code": "sol1",
        "customer_id": 1,
        "vessel_id": 1,
        "name": "Cabin roof array",
        "location": "Analytical cabin roof",
        "mounting": "vessel",
        "panel_count": 20,
        "capacity_watts": 8000,
        "tilt_degrees": 30,
        "clean_cents_per_panel": 450,
        "setup_cents": 1200,
    }
    kwargs.update(overrides)
    return create_array(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def make_job(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "array_id": 1,
        "customer_id": 1,
        "method": "wet",
        "panels": 20,
        "starts_at": "2027-03-01T09:00",
        "ends_at": "2027-03-01T11:00",
    }
    kwargs.update(overrides)
    return book_job(conn, ACTOR, **kwargs)  # type: ignore[arg-type]


def test_array_crud_and_validation(conn: sqlite3.Connection) -> None:
    array = make_array(conn)
    assert array["code"] == "SOL1"
    assert get_array(conn, 1)["vessel_name"] == "Analytical"
    with pytest.raises(ConflictError) as exc:
        make_array(conn, code="SOL1")
    assert exc.value.code == "duplicate_solar_array_code"
    with pytest.raises(ValidationError):
        make_array(conn, code="SOL2", panel_count=True)
    with pytest.raises(ValidationError):
        make_array(conn, code="SOL2", tilt_degrees=91)
    with pytest.raises(ValidationError) as exc:
        make_array(conn, code="SOL2", vessel_id=0)
    assert exc.value.code == "solar_vessel_required"
    with pytest.raises(ValidationError) as exc:
        make_array(conn, code="SOL2", mounting="roof")
    assert exc.value.code == "solar_vessel_not_allowed"
    with pytest.raises(StateError):
        make_array(conn, code="SOL2", customer_id=2)
    roof = make_array(conn, code="SOL2", vessel_id=0, mounting="roof", name="Clubhouse roof")
    assert roof["vessel_id"] is None
    set_array_status(conn, ACTOR, 2, "maintenance")
    assert [a["code"] for a in list_arrays(conn, status="maintenance")] == ["SOL2"]
    assert [a["code"] for a in list_arrays(conn, mounting="vessel")] == ["SOL1"]
    with pytest.raises(StateError):
        set_array_status(conn, ACTOR, 2, "maintenance")
    reprice_array(conn, ACTOR, 1, clean_cents_per_panel=500, setup_cents=1000)
    assert get_array(conn, 1)["clean_cents_per_panel"] == 500


def test_quote_method_multipliers(conn: sqlite3.Connection) -> None:
    make_array(conn)
    # wet: ceil(20 * 450 * 1.25) = 11250, plus 1200 setup
    quote = quote_job(conn, array_id=1, panels=20, method="wet")
    assert quote["cleaning_cents"] == 11250
    assert quote["total_cents"] == 12450
    assert quote["fits"] is True
    dry = quote_job(conn, array_id=1, panels=21, method="dry")
    assert dry["cleaning_cents"] == 9450
    assert dry["fits"] is False
    deionised = quote_job(conn, array_id=1, panels=10, method="deionised")
    assert deionised["cleaning_cents"] == 6750


def test_booking_windows_and_gates(conn: sqlite3.Connection) -> None:
    make_array(conn)
    job = make_job(conn)
    assert job["total_cents"] == 12450
    with pytest.raises(ConflictError) as exc:
        make_job(conn, starts_at="2027-03-01T10:00", ends_at="2027-03-01T12:00")
    assert exc.value.code == "solar_array_busy"
    adjacent = make_job(conn, starts_at="2027-03-01T11:00", ends_at="2027-03-01T12:00")
    assert adjacent["id"] == 2
    cancel_job(conn, ACTOR, 2)
    make_job(conn, starts_at="2027-03-01T11:00", ends_at="2027-03-01T12:00")
    with pytest.raises(ValidationError) as exc:
        make_job(conn, panels=21, starts_at="2027-03-02T09:00", ends_at="2027-03-02T10:00")
    assert exc.value.code == "solar_panels_exceed_array"
    with pytest.raises(ConflictError):
        make_job(conn, customer_id=2, starts_at="2027-03-03T09:00", ends_at="2027-03-03T10:00")
    with pytest.raises(ValidationError):
        make_job(conn, starts_at="2027-03-04T09:00", ends_at="2027-03-04T18:00")
    assert len(list_jobs(conn, method="wet")) == 3
    assert len(list_jobs(conn, status="cancelled")) == 1


def test_lifecycle_invoice_and_report(conn: sqlite3.Connection) -> None:
    make_array(conn)
    make_job(conn)
    with pytest.raises(StateError):
        complete_job(
            conn,
            ACTOR,
            1,
            panels_cleaned=20,
            water_litres=300,
            output_before_watts=5200,
            output_after_watts=7100,
        )
    start_job(conn, ACTOR, 1)
    with pytest.raises(ValidationError) as exc:
        complete_job(
            conn,
            ACTOR,
            1,
            panels_cleaned=20,
            water_litres=0,
            output_before_watts=5200,
            output_after_watts=7100,
        )
    assert exc.value.code == "solar_wet_clean_needs_water"
    with pytest.raises(ValidationError) as exc:
        complete_job(
            conn,
            ACTOR,
            1,
            panels_cleaned=20,
            water_litres=300,
            output_before_watts=5200,
            output_after_watts=8001,
        )
    assert exc.value.code == "solar_output_exceeds_capacity"
    done = complete_job(
        conn,
        ACTOR,
        1,
        panels_cleaned=20,
        water_litres=300,
        output_before_watts=5200,
        output_after_watts=7100,
    )
    assert done["output_gain_watts"] == 1900
    # 1900 / 5200 floored in basis points
    assert done["output_gain_basis_points"] == 3653
    invoiced = invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    invoice = get_invoice(conn, int(invoiced["invoice_id"]))  # type: ignore[arg-type]
    assert invoice["total_cents"] == 12450
    assert len(invoice["lines"]) == 2  # type: ignore[arg-type]
    with pytest.raises(StateError):
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    report = solar_report(conn, date(2027, 3, 2))
    assert report["panels_cleaned"] == 20
    assert report["output_gain_watts"] == 1900
    assert report["invoiced_revenue_cents"] == 12450
    by_method = report["by_method"]
    assert by_method["wet"]["water_litres"] == 300  # type: ignore[index]
    assert get_job(conn, 1)["status"] == "done"


def test_dry_clean_and_status_guard_and_overdue(conn: sqlite3.Connection) -> None:
    make_array(conn)
    make_job(conn, method="dry", panels=10)
    with pytest.raises(ConflictError) as exc:
        set_array_status(conn, ACTOR, 1, "maintenance", now=datetime(2027, 3, 1, 8, 0))
    assert exc.value.code == "solar_array_has_live_jobs"
    assert overdue_jobs(conn, datetime(2027, 3, 1, 11, 0)) == []
    late = overdue_jobs(conn, datetime(2027, 3, 1, 11, 1))
    assert [j["id"] for j in late] == [1]
    start_job(conn, ACTOR, 1)
    with pytest.raises(ValidationError) as exc:
        complete_job(
            conn,
            ACTOR,
            1,
            panels_cleaned=10,
            water_litres=5,
            output_before_watts=0,
            output_after_watts=100,
        )
    assert exc.value.code == "solar_dry_clean_uses_no_water"
    done = complete_job(
        conn,
        ACTOR,
        1,
        panels_cleaned=9,
        water_litres=0,
        output_before_watts=0,
        output_after_watts=100,
    )
    assert done["output_gain_basis_points"] is None
    set_array_status(conn, ACTOR, 1, "retired", now=datetime(2027, 3, 1, 8, 0))
    with pytest.raises(StateError):
        make_job(conn, starts_at="2027-03-05T09:00", ends_at="2027-03-05T10:00")


def test_zero_charge_refused(conn: sqlite3.Connection) -> None:
    make_array(conn, clean_cents_per_panel=0, setup_cents=0)
    make_job(conn)
    start_job(conn, ACTOR, 1)
    complete_job(
        conn,
        ACTOR,
        1,
        panels_cleaned=20,
        water_litres=100,
        output_before_watts=100,
        output_after_watts=100,
    )
    with pytest.raises(StateError) as exc:
        invoice_job(conn, ACTOR, job_id=1, due_date="2027-03-15")
    assert exc.value.code == "no_solar_cleaning_charge"
