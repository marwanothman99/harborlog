"""Chandlery shop: stocked products, basket sales, and refunds.

A sale is a basket of ``(product_id, quantity)`` lines rung up in one
transaction: every line is checked (product exists, still active, enough
stock) before anything is written, so an insufficient line refuses the
whole basket rather than selling part of it. The unit price is
snapshotted onto each line, so repricing a product never rewrites a past
sale. A refund restores every line's stock exactly once; a second refund
is refused, never double-restocked.

Discontinued products cannot be sold or restocked, but a refund of an
earlier sale still puts its stock back -- the goods physically returned.
Walk-in sales carry no customer; a named customer must be active.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

PRODUCT_STATUSES = ("active", "discontinued")
SALE_STATUSES = ("completed", "refunded")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'discontinued')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    sold_on TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    status TEXT NOT NULL DEFAULT 'completed'
        CHECK (status IN ('completed', 'refunded')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sale_lines (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS products_status_stock
    ON products (status, stock);
CREATE INDEX IF NOT EXISTS sales_sold_on
    ON sales (sold_on, status);
CREATE INDEX IF NOT EXISTS sale_lines_sale
    ON sale_lines (sale_id, id);
CREATE INDEX IF NOT EXISTS sale_lines_product
    ON sale_lines (product_id, sale_id);
"""


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _product(row: dict[str, object]) -> dict[str, object]:
    row["low_stock"] = store.as_int(row["stock"]) <= store.as_int(row["reorder_level"])
    return row


def create_product(
    conn: sqlite3.Connection,
    actor: str,
    *,
    sku: str,
    name: str,
    price_cents: int,
    stock: int = 0,
    reorder_level: int = 0,
) -> dict[str, object]:
    """Stock a new product; SKUs are stored upper-case and must be unique."""
    clean_sku = validate.require_code(sku, "sku").upper()
    clean_name = validate.require_text(name, "name")
    price = validate.require_non_negative(_require_int(price_cents, "price_cents"), "price_cents")
    opening = validate.require_non_negative(_require_int(stock, "stock"), "stock")
    reorder = validate.require_non_negative(
        _require_int(reorder_level, "reorder_level"), "reorder_level"
    )
    with store.write_transaction(conn):
        # store.require_unique's allowlist does not cover this table yet.
        clash = store.fetch_first(conn, "SELECT id FROM products WHERE sku = ?", (clean_sku,))
        if clash is not None:
            raise ConflictError(
                "duplicate_product_sku", f"sku {clean_sku} already exists in products"
            )
        product_id = store.insert_row(
            conn,
            "INSERT INTO products (sku, name, price_cents, stock, "
            "reorder_level, status, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (clean_sku, clean_name, price, opening, reorder, store.utc_now()),
        )
        store.audit(conn, actor, "create", "product", product_id, clean_sku)
    return get_product(conn, product_id)


def get_product(conn: sqlite3.Connection, product_id: int) -> dict[str, object]:
    """One product by id, with its low-stock flag computed."""
    return _product(
        store.fetch_by_id(
            conn, "SELECT * FROM products WHERE id = ?", product_id, "product_id", "product"
        )
    )


def list_products(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    """Products in SKU order, optionally filtered by status."""
    store.require_list_options(limit, (status, "status", PRODUCT_STATUSES))
    rows = store.fetch_all(
        conn,
        "SELECT * FROM products WHERE (? = '' OR status = ?) ORDER BY sku, id LIMIT ?",
        (status, status, limit),
    )
    return [_product(row) for row in rows]


def set_product_status(
    conn: sqlite3.Connection, actor: str, product_id: int, status: str
) -> dict[str, object]:
    """Discontinue a product, or return it to active sale."""
    validate.require_choice(status, "status", PRODUCT_STATUSES)
    with store.write_transaction(conn):
        product = get_product(conn, product_id)
        if product["status"] == status:
            raise StateError(
                "product_status_unchanged", f"product {product_id} is already {status}"
            )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE products SET status = ? WHERE id = ?", (status, product_id))
        store.audit(conn, actor, "status", "product", product_id, status)
    return get_product(conn, product_id)


def set_price(
    conn: sqlite3.Connection, actor: str, product_id: int, price_cents: int
) -> dict[str, object]:
    """Reprice a product; past sale lines keep their snapshot."""
    price = validate.require_non_negative(_require_int(price_cents, "price_cents"), "price_cents")
    with store.write_transaction(conn):
        get_product(conn, product_id)
        conn.execute("UPDATE products SET price_cents = ? WHERE id = ?", (price, product_id))
        store.audit(conn, actor, "price", "product", product_id, str(price))
    return get_product(conn, product_id)


def restock(
    conn: sqlite3.Connection, actor: str, product_id: int, quantity: int
) -> dict[str, object]:
    """Add stock to an active product."""
    amount = validate.require_positive(_require_int(quantity, "quantity"), "quantity")
    with store.write_transaction(conn):
        product = get_product(conn, product_id)
        store.require_state(product, "active", "product_discontinued", "product", product_id)
        conn.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (amount, product_id))
        new_stock = store.as_int(product["stock"]) + amount
        store.audit(conn, actor, "restock", "product", product_id, f"+{amount} -> {new_stock}")
    return get_product(conn, product_id)


def low_stock(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    """Active products at or below their reorder level, emptiest first."""
    store.require_list_options(limit)
    rows = store.fetch_all(
        conn,
        "SELECT * FROM products WHERE status = 'active' AND stock <= reorder_level "
        "ORDER BY stock, sku, id LIMIT ?",
        (limit,),
    )
    return [_product(row) for row in rows]


def sell(
    conn: sqlite3.Connection,
    actor: str,
    *,
    lines: list[tuple[int, int]],
    customer_id: int = 0,
    sold_on: str = "",
) -> dict[str, object]:
    """Ring up a basket atomically; any bad line refuses the whole sale.

    ``lines`` are ``(product_id, quantity)`` pairs, one per product.
    ``customer_id`` 0 is a walk-in sale with no customer recorded.
    """
    if not lines:
        raise ValidationError("no_sale_lines", "a sale needs at least one line")
    seen: set[int] = set()
    basket: list[tuple[int, int]] = []
    for product_id, quantity in lines:
        checked_id = validate.require_positive(_require_int(product_id, "product_id"), "product_id")
        amount = validate.require_positive(_require_int(quantity, "quantity"), "quantity")
        if checked_id in seen:
            raise ValidationError(
                "duplicate_sale_line", f"product {checked_id} appears twice in the basket"
            )
        seen.add(checked_id)
        basket.append((checked_id, amount))
    day = validate.parse_date(sold_on, "sold_on") if sold_on else date.today()
    with store.write_transaction(conn):
        if customer_id:
            customer = get_customer(conn, customer_id)
            store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        priced: list[tuple[int, int, int]] = []
        total = 0
        for product_id, amount in basket:
            product = get_product(conn, product_id)
            store.require_state(product, "active", "product_discontinued", "product", product_id)
            stock = store.as_int(product["stock"])
            if amount > stock:
                raise ConflictError(
                    "insufficient_stock",
                    f"product {product['sku']} has {stock} in stock, {amount} requested",
                )
            unit = store.as_int(product["price_cents"])
            priced.append((product_id, amount, unit))
            total += amount * unit
        sale_id = store.insert_row(
            conn,
            "INSERT INTO sales (customer_id, sold_on, total_cents, status, created_at) "
            "VALUES (?, ?, ?, 'completed', ?)",
            (customer_id or None, day.isoformat(), total, store.utc_now()),
        )
        for product_id, amount, unit in priced:
            store.insert_row(
                conn,
                "INSERT INTO sale_lines (sale_id, product_id, quantity, unit_cents, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                (sale_id, product_id, amount, unit, store.utc_now()),
            )
            conn.execute("UPDATE products SET stock = stock - ? WHERE id = ?", (amount, product_id))
        store.audit(conn, actor, "sell", "sale", sale_id, str(total))
    return get_sale(conn, sale_id)


def get_sale(conn: sqlite3.Connection, sale_id: int) -> dict[str, object]:
    """One sale with its lines and snapshotted prices embedded."""
    sale = store.fetch_by_id(
        conn,
        "SELECT s.*, c.name AS customer_name FROM sales s "
        "LEFT JOIN customers c ON c.id = s.customer_id WHERE s.id = ?",
        sale_id,
        "sale_id",
        "sale",
    )
    lines = store.fetch_all(
        conn,
        "SELECT l.*, p.sku AS sku, p.name AS product_name, "
        "l.quantity * l.unit_cents AS line_total_cents "
        "FROM sale_lines l JOIN products p ON p.id = l.product_id "
        "WHERE l.sale_id = ? ORDER BY l.id",
        (sale_id,),
    )
    sale["lines"] = lines
    sale["units"] = sum(store.as_int(line["quantity"]) for line in lines)
    return sale


def list_sales(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    customer_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    """Sales newest day first, optionally filtered."""
    store.require_list_options(limit, (status, "status", SALE_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT s.*, c.name AS customer_name, "
        "(SELECT COALESCE(SUM(quantity), 0) FROM sale_lines WHERE sale_id = s.id) AS units "
        "FROM sales s LEFT JOIN customers c ON c.id = s.customer_id "
        "WHERE (? = '' OR s.status = ?) AND (? = 0 OR s.customer_id = ?) "
        "ORDER BY s.sold_on DESC, s.id DESC LIMIT ?",
        (status, status, customer_id, customer_id, limit),
    )


def refund_sale(conn: sqlite3.Connection, actor: str, sale_id: int) -> dict[str, object]:
    """Refund a completed sale, restoring every line's stock once."""
    with store.write_transaction(conn):
        sale = get_sale(conn, sale_id)
        store.require_state(sale, "completed", "sale_already_refunded", "sale", sale_id)
        lines = store.fetch_all(
            conn, "SELECT * FROM sale_lines WHERE sale_id = ? ORDER BY id", (sale_id,)
        )
        for line in lines:
            conn.execute(
                "UPDATE products SET stock = stock + ? WHERE id = ?",
                (store.as_int(line["quantity"]), store.as_int(line["product_id"])),
            )
        # store.set_status's allowlist does not cover this table yet.
        conn.execute("UPDATE sales SET status = 'refunded' WHERE id = ?", (sale_id,))
        store.audit(conn, actor, "refund", "sale", sale_id, str(sale["total_cents"]))
    return get_sale(conn, sale_id)


def sales_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Revenue by day and product over completed sales, plus stock health.

    Refunded sales are excluded from revenue and units but reported
    separately, so the till reconciles: completed revenue is what the
    shop kept.
    """
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM sales GROUP BY status", SALE_STATUSES
    )
    totals = {
        str(row[0]): store.as_int(row[1])
        for row in conn.execute(
            "SELECT status, COALESCE(SUM(total_cents), 0) FROM sales GROUP BY status"
        ).fetchall()
    }
    by_day = store.fetch_all(
        conn,
        "SELECT sold_on, COUNT(*) AS sales, SUM(total_cents) AS revenue_cents "
        "FROM sales WHERE status = 'completed' GROUP BY sold_on ORDER BY sold_on",
    )
    by_product = store.fetch_all(
        conn,
        "SELECT p.id AS product_id, p.sku AS sku, p.name AS name, "
        "SUM(l.quantity) AS units, SUM(l.quantity * l.unit_cents) AS revenue_cents "
        "FROM sale_lines l "
        "JOIN sales s ON s.id = l.sale_id AND s.status = 'completed' "
        "JOIN products p ON p.id = l.product_id "
        "GROUP BY p.id ORDER BY revenue_cents DESC, p.sku",
    )
    return {
        "total_sales": sum(by_status.values()),
        "completed_sales": by_status["completed"],
        "refunded_sales": by_status["refunded"],
        "revenue_cents": totals.get("completed", 0),
        "refunded_cents": totals.get("refunded", 0),
        "units_sold": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(l.quantity), 0) FROM sale_lines l "
            "JOIN sales s ON s.id = l.sale_id WHERE s.status = 'completed'",
        ),
        "by_day": by_day,
        "by_product": by_product,
        "products_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM products GROUP BY status", PRODUCT_STATUSES
        ),
        "low_stock_count": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM products " "WHERE status = 'active' AND stock <= reorder_level",
        ),
        "stock_value_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(stock * price_cents), 0) FROM products " "WHERE status = 'active'",
        ),
    }
