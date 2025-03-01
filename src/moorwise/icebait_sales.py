"""Ice and bait sales: FIFO baskets, refunds, invoicing, and reports.

Split from :mod:`moorwise.icebait` (items and batches) to keep each
module under the size cap; the sale mechanics are documented there.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.icebait import BATCH_STATUSES, ITEM_STATUSES, _require_int, get_item
from moorwise.registry import get_customer

SALE_STATUSES = ("completed", "refunded")


def sell(
    conn: sqlite3.Connection,
    actor: str,
    *,
    lines: list[tuple[int, int]],
    customer_id: int = 0,
    sold_on: str = "",
) -> dict[str, object]:
    """Ring up a basket atomically, drawing stock FIFO by expiry.

    ``lines`` are ``(item_id, quantity)`` pairs, one per item.
    ``customer_id`` 0 is a walk-in sale with no customer recorded.
    Only batches unexpired on the sale date can sell.
    """
    if not lines:
        raise ValidationError("no_sale_lines", "a sale needs at least one line")
    seen: set[int] = set()
    basket: list[tuple[int, int]] = []
    for item_id, quantity in lines:
        checked_id = validate.require_positive(_require_int(item_id, "item_id"), "item_id")
        amount = validate.require_positive(_require_int(quantity, "quantity"), "quantity")
        if checked_id in seen:
            raise ValidationError(
                "duplicate_sale_line", f"bait item {checked_id} appears twice in the basket"
            )
        seen.add(checked_id)
        basket.append((checked_id, amount))
    day = validate.parse_date(sold_on, "sold_on") if sold_on else date.today()
    with store.write_transaction(conn):
        if customer_id:
            customer = get_customer(conn, customer_id)
            store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        allocations: list[tuple[int, int, int, int]] = []
        total = 0
        for item_id, amount in basket:
            item = get_item(conn, item_id, as_of=day)
            store.require_state(item, "active", "bait_item_discontinued", "bait item", item_id)
            batches = store.fetch_all(
                conn,
                "SELECT id, quantity_remaining FROM bait_batches "
                "WHERE item_id = ? AND status = 'active' AND expires_on >= ? "
                "AND quantity_remaining > 0 "
                "ORDER BY expires_on, received_on, id",
                (item_id, day.isoformat()),
            )
            available = sum(store.as_int(batch["quantity_remaining"]) for batch in batches)
            if amount > available:
                raise ConflictError(
                    "insufficient_stock",
                    f"bait item {item['code']} has {available} unexpired in stock, "
                    f"{amount} requested",
                )
            unit = store.as_int(item["price_cents"])
            left = amount
            for batch in batches:
                if not left:
                    break
                take = min(left, store.as_int(batch["quantity_remaining"]))
                allocations.append((item_id, store.as_int(batch["id"]), take, unit))
                left -= take
            total += amount * unit
        sale_id = store.insert_row(
            conn,
            "INSERT INTO bait_sales (customer_id, sold_on, total_cents, status, "
            "invoice_id, created_at) VALUES (?, ?, ?, 'completed', NULL, ?)",
            (customer_id or None, day.isoformat(), total, store.utc_now()),
        )
        for item_id, batch_id, amount, unit in allocations:
            store.insert_row(
                conn,
                "INSERT INTO bait_sale_lines (sale_id, item_id, batch_id, quantity, "
                "unit_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (sale_id, item_id, batch_id, amount, unit, store.utc_now()),
            )
            conn.execute(
                "UPDATE bait_batches SET quantity_remaining = quantity_remaining - ? "
                "WHERE id = ?",
                (amount, batch_id),
            )
        store.audit(conn, actor, "sell", "bait_sale", sale_id, str(total))
    return get_sale(conn, sale_id)


def get_sale(conn: sqlite3.Connection, sale_id: int) -> dict[str, object]:
    """One sale with its per-batch allocation lines embedded."""
    sale = store.fetch_by_id(
        conn,
        "SELECT s.*, c.name AS customer_name FROM bait_sales s "
        "LEFT JOIN customers c ON c.id = s.customer_id WHERE s.id = ?",
        sale_id,
        "sale_id",
        "bait_sale",
    )
    lines = store.fetch_all(
        conn,
        "SELECT l.*, i.code AS item_code, i.name AS item_name, i.kind AS kind, "
        "b.batch_code AS batch_code, b.expires_on AS batch_expires_on, "
        "l.quantity * l.unit_cents AS line_total_cents "
        "FROM bait_sale_lines l "
        "JOIN bait_items i ON i.id = l.item_id "
        "JOIN bait_batches b ON b.id = l.batch_id "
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
        "(SELECT COALESCE(SUM(quantity), 0) FROM bait_sale_lines "
        "WHERE sale_id = s.id) AS units "
        "FROM bait_sales s LEFT JOIN customers c ON c.id = s.customer_id "
        "WHERE (? = '' OR s.status = ?) AND (? = 0 OR s.customer_id = ?) "
        "ORDER BY s.sold_on DESC, s.id DESC LIMIT ?",
        (status, status, customer_id, customer_id, limit),
    )


def refund_sale(conn: sqlite3.Connection, actor: str, sale_id: int) -> dict[str, object]:
    """Refund a completed sale, returning units to their batches once.

    An invoiced sale cannot refund here: the invoice must be dealt
    with first, so the till and the ledger never disagree.
    """
    with store.write_transaction(conn):
        sale = get_sale(conn, sale_id)
        store.require_state(sale, "completed", "sale_already_refunded", "bait sale", sale_id)
        if sale["invoice_id"] is not None:
            raise StateError(
                "sale_already_invoiced",
                f"bait sale {sale_id} is on invoice {sale['invoice_id']}; "
                "void or credit the invoice before refunding",
            )
        lines = store.fetch_all(
            conn, "SELECT * FROM bait_sale_lines WHERE sale_id = ? ORDER BY id", (sale_id,)
        )
        for line in lines:
            conn.execute(
                "UPDATE bait_batches SET quantity_remaining = quantity_remaining + ? "
                "WHERE id = ?",
                (store.as_int(line["quantity"]), store.as_int(line["batch_id"])),
            )
        conn.execute("UPDATE bait_sales SET status = 'refunded' WHERE id = ?", (sale_id,))
        store.audit(conn, actor, "refund", "bait_sale", sale_id, str(sale["total_cents"]))
    return get_sale(conn, sale_id)


def invoice_sale(
    conn: sqlite3.Connection, actor: str, sale_id: int, *, due_date: str
) -> dict[str, object]:
    """Invoice a named customer's completed sale exactly once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        sale = get_sale(conn, sale_id)
        store.require_state(sale, "completed", "sale_not_completed", "bait sale", sale_id)
        if sale["customer_id"] is None:
            raise StateError(
                "sale_has_no_customer",
                f"bait sale {sale_id} was a walk-in sale and cannot be invoiced",
            )
        if sale["invoice_id"] is not None:
            raise StateError(
                "sale_already_invoiced",
                f"bait sale {sale_id} is already on invoice {sale['invoice_id']}",
            )
        if store.as_int(sale["total_cents"]) <= 0:
            raise StateError(
                "sale_total_not_positive", f"bait sale {sale_id} has nothing to invoice"
            )
        lines = store.fetch_all(
            conn,
            "SELECT l.*, i.name AS item_name, b.batch_code AS batch_code "
            "FROM bait_sale_lines l "
            "JOIN bait_items i ON i.id = l.item_id "
            "JOIN bait_batches b ON b.id = l.batch_id "
            "WHERE l.sale_id = ? ORDER BY l.id",
            (sale_id,),
        )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(sale["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{line['item_name']} ({line['batch_code']})",
                    store.as_int(line["quantity"]),
                    store.as_int(line["unit_cents"]),
                )
                for line in lines
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE bait_sales SET invoice_id = ? WHERE id = ?", (invoice_id, sale_id))
        store.audit(conn, actor, "invoice", "bait_sale", sale_id, str(invoice_id))
    return get_sale(conn, sale_id)


def bait_report(conn: sqlite3.Connection, *, as_of: date | None = None) -> dict[str, object]:
    """Stock, spoilage, and revenue over completed sales.

    Refunded sales are excluded from revenue but reported separately,
    so the till reconciles. Expiring-soon counts sellable units whose
    batch expires within seven days of ``as_of``, inclusive.
    """
    day = as_of or date.today()
    soon = (day + timedelta(days=7)).isoformat()
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM bait_sales GROUP BY status", SALE_STATUSES
    )
    totals = {
        str(row[0]): store.as_int(row[1])
        for row in conn.execute(
            "SELECT status, COALESCE(SUM(total_cents), 0) FROM bait_sales GROUP BY status"
        ).fetchall()
    }
    by_kind = store.fetch_all(
        conn,
        "SELECT i.kind AS kind, SUM(l.quantity) AS units, "
        "SUM(l.quantity * l.unit_cents) AS revenue_cents "
        "FROM bait_sale_lines l "
        "JOIN bait_sales s ON s.id = l.sale_id AND s.status = 'completed' "
        "JOIN bait_items i ON i.id = l.item_id "
        "GROUP BY i.kind ORDER BY i.kind",
    )
    stock_rows = store.fetch_all(
        conn,
        "SELECT "
        "COALESCE(SUM(CASE WHEN status = 'active' AND expires_on >= ? "
        "THEN quantity_remaining ELSE 0 END), 0) AS on_hand, "
        "COALESCE(SUM(CASE WHEN status = 'active' AND expires_on >= ? "
        "THEN quantity_remaining * cost_cents ELSE 0 END), 0) AS stock_cost_cents, "
        "COALESCE(SUM(CASE WHEN status = 'active' AND expires_on BETWEEN ? AND ? "
        "THEN quantity_remaining ELSE 0 END), 0) AS expiring_soon_units, "
        "COALESCE(SUM(CASE WHEN status != 'discarded' AND expires_on < ? "
        "THEN quantity_remaining ELSE 0 END), 0) AS expired_units, "
        "COALESCE(SUM(CASE WHEN status != 'discarded' AND expires_on < ? "
        "THEN quantity_remaining * cost_cents ELSE 0 END), 0) AS expired_cost_cents "
        "FROM bait_batches",
        (day.isoformat(), day.isoformat(), day.isoformat(), soon, day.isoformat(), day.isoformat()),
    )
    stock = stock_rows[0]
    return {
        "as_of": day.isoformat(),
        "total_sales": sum(by_status.values()),
        "completed_sales": by_status["completed"],
        "refunded_sales": by_status["refunded"],
        "revenue_cents": totals.get("completed", 0),
        "refunded_cents": totals.get("refunded", 0),
        "units_sold": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(l.quantity), 0) FROM bait_sale_lines l "
            "JOIN bait_sales s ON s.id = l.sale_id WHERE s.status = 'completed'",
        ),
        "by_kind": by_kind,
        "items_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM bait_items GROUP BY status", ITEM_STATUSES
        ),
        "batches_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM bait_batches GROUP BY status", BATCH_STATUSES
        ),
        "on_hand_units": store.as_int(stock["on_hand"]),
        "stock_cost_cents": store.as_int(stock["stock_cost_cents"]),
        "expiring_soon_units": store.as_int(stock["expiring_soon_units"]),
        "expired_units": store.as_int(stock["expired_units"]),
        "expired_cost_cents": store.as_int(stock["expired_cost_cents"]),
        "low_stock_count": store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM bait_items i WHERE i.status = 'active' AND "
            "(SELECT COALESCE(SUM(quantity_remaining), 0) FROM bait_batches b "
            "WHERE b.item_id = i.id AND b.status = 'active' AND b.expires_on >= ?) "
            "<= i.reorder_level",
            (day.isoformat(),),
        ),
    }
