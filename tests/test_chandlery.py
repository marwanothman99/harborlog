import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.chandlery import (
    SCHEMA_SQL,
    create_product,
    get_product,
    get_sale,
    list_products,
    list_sales,
    low_stock,
    refund_sale,
    restock,
    sales_report,
    sell,
    set_price,
    set_product_status,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def stock_shop(conn: sqlite3.Connection) -> None:
    create_product(
        conn,
        ACTOR,
        sku="rope-10",
        name="Mooring rope 10m",
        price_cents=2500,
        stock=10,
        reorder_level=3,
    )
    create_product(
        conn,
        ACTOR,
        sku="FEND-1",
        name="Fender",
        price_cents=1800,
        stock=4,
        reorder_level=4,
    )
    create_product(
        conn,
        ACTOR,
        sku="OIL-5W",
        name="Engine oil 1L",
        price_cents=1200,
        stock=20,
        reorder_level=5,
    )


def test_create_and_get_product(conn: sqlite3.Connection) -> None:
    product = create_product(
        conn,
        ACTOR,
        sku="rope-10",
        name="  Mooring rope 10m ",
        price_cents=2500,
        stock=10,
        reorder_level=3,
    )
    assert product["id"] == 1
    assert product["sku"] == "ROPE-10"
    assert product["name"] == "Mooring rope 10m"
    assert product["status"] == "active"
    assert product["low_stock"] is False
    assert get_product(conn, 1) == product
    with pytest.raises(ConflictError) as exc:
        create_product(conn, ACTOR, sku="ROPE-10", name="Copy", price_cents=1)
    assert exc.value.code == "duplicate_product_sku"
    with pytest.raises(NotFoundError) as exc:
        get_product(conn, 99)
    assert exc.value.code == "product_not_found"


def test_create_product_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        create_product(conn, ACTOR, sku="bad sku!", name="X", price_cents=1)
    assert exc.value.code == "invalid_code"
    with pytest.raises(ValidationError) as exc:
        create_product(conn, ACTOR, sku="OK-1", name=" ", price_cents=1)
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        create_product(conn, ACTOR, sku="OK-1", name="X", price_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(ValidationError) as exc:
        create_product(conn, ACTOR, sku="OK-1", name="X", price_cents=1, stock=True)
    assert exc.value.code == "invalid_integer"
    # A free product with no opening stock is legitimate.
    free = create_product(conn, ACTOR, sku="STICKER", name="Sticker", price_cents=0)
    assert free["stock"] == 0
    assert free["low_stock"] is True


def test_restock_price_and_status(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    assert restock(conn, ACTOR, 2, 6)["stock"] == 10
    with pytest.raises(ValidationError) as exc:
        restock(conn, ACTOR, 2, 0)
    assert exc.value.code == "not_positive"
    assert set_price(conn, ACTOR, 2, 2000)["price_cents"] == 2000
    with pytest.raises(StateError) as exc:
        set_product_status(conn, ACTOR, 2, "active")
    assert exc.value.code == "product_status_unchanged"
    assert set_product_status(conn, ACTOR, 2, "discontinued")["status"] == "discontinued"
    with pytest.raises(StateError) as exc:
        restock(conn, ACTOR, 2, 1)
    assert exc.value.code == "product_discontinued"
    assert [p["sku"] for p in list_products(conn, status="active")] == ["OIL-5W", "ROPE-10"]
    assert [p["sku"] for p in list_products(conn)] == ["FEND-1", "OIL-5W", "ROPE-10"]


def test_sell_basket_exact(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    create_customer(conn, ACTOR, name="Ada Lovelace", email="ada@example.com")
    sale = sell(conn, ACTOR, lines=[(1, 2), (2, 1)], customer_id=1, sold_on="2027-03-01")
    assert sale["id"] == 1
    assert sale["total_cents"] == 2 * 2500 + 1800
    assert sale["units"] == 3
    assert sale["customer_name"] == "Ada Lovelace"
    lines = sale["lines"]
    assert isinstance(lines, list)
    assert [(line["sku"], line["quantity"], line["unit_cents"]) for line in lines] == [
        ("ROPE-10", 2, 2500),
        ("FEND-1", 1, 1800),
    ]
    assert get_product(conn, 1)["stock"] == 8
    assert get_product(conn, 2)["stock"] == 3
    # Repricing never rewrites the snapshotted line.
    set_price(conn, ACTOR, 1, 3000)
    assert get_sale(conn, 1)["total_cents"] == 6800
    walk_in = sell(conn, ACTOR, lines=[(3, 5)], sold_on="2027-03-02")
    assert walk_in["customer_id"] is None
    assert walk_in["customer_name"] is None
    assert walk_in["total_cents"] == 6000
    assert [s["id"] for s in list_sales(conn)] == [2, 1]
    assert [s["id"] for s in list_sales(conn, customer_id=1)] == [1]


def test_sell_refusals_leave_no_trace(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    with pytest.raises(ValidationError) as exc:
        sell(conn, ACTOR, lines=[])
    assert exc.value.code == "no_sale_lines"
    with pytest.raises(ValidationError) as exc:
        sell(conn, ACTOR, lines=[(1, 1), (1, 2)])
    assert exc.value.code == "duplicate_sale_line"
    with pytest.raises(NotFoundError) as exc:
        sell(conn, ACTOR, lines=[(99, 1)])
    assert exc.value.code == "product_not_found"
    # One short line refuses the whole basket: no sale, no decrement.
    with pytest.raises(ConflictError) as exc:
        sell(conn, ACTOR, lines=[(1, 2), (2, 5)])
    assert exc.value.code == "insufficient_stock"
    assert list_sales(conn) == []
    assert get_product(conn, 1)["stock"] == 10
    assert get_product(conn, 2)["stock"] == 4
    # Selling the exact remaining stock is allowed.
    assert sell(conn, ACTOR, lines=[(2, 4)])["total_cents"] == 7200
    assert get_product(conn, 2)["stock"] == 0
    set_product_status(conn, ACTOR, 3, "discontinued")
    with pytest.raises(StateError) as exc:
        sell(conn, ACTOR, lines=[(3, 1)])
    assert exc.value.code == "product_discontinued"


def test_sell_customer_must_be_active(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    create_customer(conn, ACTOR, name="Ada Lovelace", email="ada@example.com")
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        sell(conn, ACTOR, lines=[(1, 1)], customer_id=1)
    assert exc.value.code == "customer_not_active"
    with pytest.raises(NotFoundError) as exc:
        sell(conn, ACTOR, lines=[(1, 1)], customer_id=99)
    assert exc.value.code == "customer_not_found"


def test_refund_restores_stock_once(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    sale = sell(conn, ACTOR, lines=[(1, 3), (3, 2)], sold_on="2027-03-01")
    assert get_product(conn, 1)["stock"] == 7
    # Even a since-discontinued product takes its returned stock back.
    set_product_status(conn, ACTOR, 3, "discontinued")
    refunded = refund_sale(conn, ACTOR, int(sale["id"]))  # type: ignore[arg-type]
    assert refunded["status"] == "refunded"
    assert get_product(conn, 1)["stock"] == 10
    assert get_product(conn, 3)["stock"] == 20
    with pytest.raises(StateError) as exc:
        refund_sale(conn, ACTOR, 1)
    assert exc.value.code == "sale_already_refunded"
    assert get_product(conn, 1)["stock"] == 10
    with pytest.raises(NotFoundError) as exc:
        refund_sale(conn, ACTOR, 99)
    assert exc.value.code == "sale_not_found"


def test_low_stock_boundary(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    # Fender stock 4 equals its reorder level 4: that is reorder time.
    assert [p["sku"] for p in low_stock(conn)] == ["FEND-1"]
    sell(conn, ACTOR, lines=[(1, 7)])
    assert [p["sku"] for p in low_stock(conn)] == ["ROPE-10", "FEND-1"]
    restock(conn, ACTOR, 1, 1)
    assert [p["sku"] for p in low_stock(conn)] == ["FEND-1"]
    set_product_status(conn, ACTOR, 2, "discontinued")
    assert low_stock(conn) == []


def test_sales_report_exact(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    sell(conn, ACTOR, lines=[(1, 2), (2, 1)], sold_on="2027-03-01")
    sell(conn, ACTOR, lines=[(1, 1), (3, 5)], sold_on="2027-03-02")
    refunded = sell(conn, ACTOR, lines=[(3, 2)], sold_on="2027-03-02")
    refund_sale(conn, ACTOR, int(refunded["id"]))  # type: ignore[arg-type]
    report = sales_report(conn)
    assert report["total_sales"] == 3
    assert report["completed_sales"] == 2
    assert report["refunded_sales"] == 1
    assert report["revenue_cents"] == 6800 + 8500
    assert report["refunded_cents"] == 2400
    assert report["units_sold"] == 3 + 6
    by_day = report["by_day"]
    assert isinstance(by_day, list)
    assert [(d["sold_on"], d["sales"], d["revenue_cents"]) for d in by_day] == [
        ("2027-03-01", 1, 6800),
        ("2027-03-02", 1, 8500),
    ]
    by_product = report["by_product"]
    assert isinstance(by_product, list)
    assert [(p["sku"], p["units"], p["revenue_cents"]) for p in by_product] == [
        ("ROPE-10", 3, 7500),
        ("OIL-5W", 5, 6000),
        ("FEND-1", 1, 1800),
    ]
    assert report["products_by_status"] == {"active": 3, "discontinued": 0}
    assert report["low_stock_count"] == 1
    # Stock left: rope 7x2500 + fender 3x1800 + oil 15x1200.
    assert report["stock_value_cents"] == 17500 + 5400 + 18000


def test_empty_report(conn: sqlite3.Connection) -> None:
    report = sales_report(conn)
    assert report["total_sales"] == 0
    assert report["revenue_cents"] == 0
    assert report["refunded_cents"] == 0
    assert report["units_sold"] == 0
    assert report["by_day"] == []
    assert report["by_product"] == []
    assert report["stock_value_cents"] == 0


def test_audit_trail(conn: sqlite3.Connection) -> None:
    stock_shop(conn)
    restock(conn, ACTOR, 2, 6)
    set_price(conn, ACTOR, 2, 2000)
    sale = sell(conn, ACTOR, lines=[(1, 1)], sold_on="2027-03-01")
    refund_sale(conn, ACTOR, int(sale["id"]))  # type: ignore[arg-type]
    set_product_status(conn, ACTOR, 3, "discontinued")
    rows = conn.execute(
        "SELECT action, entity, entity_id, actor FROM audit_log "
        "WHERE entity IN ('product', 'sale') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("create", "product", 1, ACTOR),
        ("create", "product", 2, ACTOR),
        ("create", "product", 3, ACTOR),
        ("restock", "product", 2, ACTOR),
        ("price", "product", 2, ACTOR),
        ("sell", "sale", 1, ACTOR),
        ("refund", "sale", 1, ACTOR),
        ("status", "product", 3, ACTOR),
    ]
