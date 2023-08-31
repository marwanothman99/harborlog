import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, StateError
from moorwise.fuel import (
    SCHEMA_SQL,
    create_tank,
    fuel_status,
    invoice_sale,
    record_delivery,
    record_sale,
    sales_report,
)
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect

ACTOR = "test-operator"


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
    )
    create_tank(
        connection,
        ACTOR,
        code="D1",
        fuel_type="diesel",
        capacity_litres=2000,
        reorder_litres=400,
        initial_litres=1200,
    )
    yield connection
    connection.close()


def test_duplicate_tank_code_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError) as exc:
        create_tank(conn, ACTOR, code="D1", fuel_type="petrol", capacity_litres=500)
    assert exc.value.code == "duplicate_tank_code"


def test_delivery_over_capacity_refused(conn: sqlite3.Connection) -> None:
    delivery = record_delivery(
        conn,
        ACTOR,
        tank_id=1,
        litres=800,
        unit_cost_cents=140,
        supplier="Harbour Fuels",
        delivered_on="2027-01-05",
    )
    assert delivery["level_litres"] == 2000
    assert delivery["total_cost_cents"] == 112000
    with pytest.raises(ConflictError) as exc:
        record_delivery(
            conn,
            ACTOR,
            tank_id=1,
            litres=1,
            unit_cost_cents=140,
            supplier="Harbour Fuels",
            delivered_on="2027-01-06",
        )
    assert exc.value.code == "tank_capacity_exceeded"


def test_sale_beyond_level_refused_and_exact_total(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(ConflictError) as exc:
        record_sale(
            conn,
            ACTOR,
            tank_id=1,
            vessel_id=1,
            litres=1201,
            unit_cents=189,
            sold_on="2027-01-10",
        )
    assert exc.value.code == "insufficient_fuel"
    sale = record_sale(
        conn,
        ACTOR,
        tank_id=1,
        vessel_id=1,
        litres=250,
        unit_cents=189,
        sold_on="2027-01-10",
    )
    assert sale["total_cents"] == 47250
    assert sale["level_litres"] == 950


def test_invoice_from_sale(conn: sqlite3.Connection) -> None:
    sale = record_sale(
        conn,
        ACTOR,
        tank_id=1,
        vessel_id=1,
        litres=100,
        unit_cents=200,
        sold_on="2027-01-10",
    )
    invoice = invoice_sale(conn, ACTOR, sale_id=int(str(sale["id"])), due_date="2027-02-01")
    assert invoice["customer_id"] == 1
    assert invoice["total_cents"] == 20000
    assert invoice["status"] == "draft"


def test_walk_up_sale_not_invoicable(conn: sqlite3.Connection) -> None:
    sale = record_sale(conn, ACTOR, tank_id=1, litres=50, unit_cents=200, sold_on="2027-01-10")
    with pytest.raises(StateError) as exc:
        invoice_sale(conn, ACTOR, sale_id=int(str(sale["id"])), due_date="2027-02-01")
    assert exc.value.code == "sale_not_invoicable"


def test_low_stock_and_level_percent(conn: sqlite3.Connection) -> None:
    status = fuel_status(conn)
    assert status[0]["level_percent_basis_points"] == 6000
    assert status[0]["low_stock"] is False
    record_sale(
        conn,
        ACTOR,
        tank_id=1,
        vessel_id=1,
        litres=800,
        unit_cents=189,
        sold_on="2027-01-10",
    )
    status = fuel_status(conn)
    assert status[0]["level_litres"] == 400
    assert status[0]["level_percent_basis_points"] == 2000
    assert status[0]["low_stock"] is True


def test_sales_report_aggregation(conn: sqlite3.Connection) -> None:
    create_tank(
        conn,
        ACTOR,
        code="P1",
        fuel_type="petrol",
        capacity_litres=1000,
        initial_litres=500,
    )
    record_sale(
        conn, ACTOR, tank_id=1, vessel_id=1, litres=100, unit_cents=200, sold_on="2027-01-10"
    )
    record_sale(
        conn, ACTOR, tank_id=1, vessel_id=1, litres=50, unit_cents=200, sold_on="2027-02-03"
    )
    record_sale(
        conn, ACTOR, tank_id=2, vessel_id=1, litres=40, unit_cents=250, sold_on="2027-01-20"
    )
    report = sales_report(conn)
    assert report["total_litres"] == 190
    assert report["total_cents"] == 40000
    by_type = {row["fuel_type"]: row for row in report["by_fuel_type"]}  # type: ignore[union-attr]
    assert by_type["diesel"]["litres"] == 150
    assert by_type["diesel"]["total_cents"] == 30000
    assert by_type["petrol"]["total_cents"] == 10000
    by_month = {row["month"]: row for row in report["by_month"]}  # type: ignore[union-attr]
    assert by_month["2027-01"]["total_cents"] == 30000
    assert by_month["2027-02"]["total_cents"] == 10000
