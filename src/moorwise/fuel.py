"""Fuel dock: tanks, supplier deliveries, and sales to vessels.

Levels are whole litres and money is integer USD cents. A delivery that
would exceed tank capacity and a sale beyond the current level are both
refused with a conflict, never clamped: the recorded level is the physical
level, and quietly adjusting it would hide a real discrepancy.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_vessel

FUEL_TYPES = ("diesel", "petrol")


def create_tank(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    fuel_type: str,
    capacity_litres: int,
    reorder_litres: int = 0,
    initial_litres: int = 0,
) -> dict[str, object]:
    code = validate.require_code(code, "code")
    validate.require_choice(fuel_type, "fuel_type", FUEL_TYPES)
    validate.require_positive(capacity_litres, "capacity_litres")
    validate.require_non_negative(reorder_litres, "reorder_litres")
    validate.require_non_negative(initial_litres, "initial_litres")
    if initial_litres > capacity_litres:
        raise ConflictError(
            "tank_capacity_exceeded",
            f"initial level {initial_litres} litres exceeds capacity " f"{capacity_litres} litres",
        )
    with store.write_transaction(conn):
        store.require_unique(conn, "fuel_tanks", "code", code, "duplicate_tank_code")
        tank_id = store.insert_row(
            conn,
            "INSERT INTO fuel_tanks (code, fuel_type, capacity_litres, "
            "level_litres, reorder_litres, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                code,
                fuel_type,
                capacity_litres,
                initial_litres,
                reorder_litres,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "fuel_tank", tank_id)
    return get_tank(conn, tank_id)


def get_tank(conn: sqlite3.Connection, tank_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM fuel_tanks WHERE id = ?", tank_id, "tank_id", "fuel_tank"
    )


def list_tanks(conn: sqlite3.Connection, *, limit: int = 500) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(conn, "SELECT * FROM fuel_tanks ORDER BY code, id LIMIT ?", (limit,))


def record_delivery(
    conn: sqlite3.Connection,
    actor: str,
    *,
    tank_id: int,
    litres: int,
    unit_cost_cents: int,
    supplier: str,
    delivered_on: str,
) -> dict[str, object]:
    validate.require_positive(litres, "litres")
    validate.require_non_negative(unit_cost_cents, "unit_cost_cents")
    supplier = validate.require_text(supplier, "supplier")
    validate.parse_date(delivered_on, "delivered_on")
    with store.write_transaction(conn):
        # Re-read the level inside the lock so two deliveries cannot both
        # pass the capacity check against the same stale level.
        tank = get_tank(conn, tank_id)
        level = store.as_int(tank["level_litres"])
        capacity = store.as_int(tank["capacity_litres"])
        if level + litres > capacity:
            raise ConflictError(
                "tank_capacity_exceeded",
                f"delivery of {litres} litres would take tank {tank['code']} "
                f"to {level + litres} litres, over its {capacity} litre capacity",
            )
        delivery_id = store.insert_row(
            conn,
            "INSERT INTO fuel_deliveries (tank_id, litres, unit_cost_cents, "
            "supplier, delivered_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (tank_id, litres, unit_cost_cents, supplier, delivered_on, store.utc_now()),
        )
        conn.execute(
            "UPDATE fuel_tanks SET level_litres = level_litres + ? WHERE id = ?",
            (litres, tank_id),
        )
        store.audit(conn, actor, "deliver", "fuel_tank", tank_id, f"delivery {delivery_id}")
    return {
        "id": delivery_id,
        "tank_id": tank_id,
        "litres": litres,
        "unit_cost_cents": unit_cost_cents,
        "total_cost_cents": litres * unit_cost_cents,
        "supplier": supplier,
        "delivered_on": delivered_on,
        "level_litres": level + litres,
    }


def record_sale(
    conn: sqlite3.Connection,
    actor: str,
    *,
    tank_id: int,
    vessel_id: int = 0,
    litres: int,
    unit_cents: int,
    sold_on: str,
) -> dict[str, object]:
    validate.require_positive(litres, "litres")
    validate.require_non_negative(unit_cents, "unit_cents")
    validate.parse_date(sold_on, "sold_on")
    total_cents = litres * unit_cents
    with store.write_transaction(conn):
        tank = get_tank(conn, tank_id)
        if vessel_id:
            get_vessel(conn, vessel_id)
        level = store.as_int(tank["level_litres"])
        if litres > level:
            raise ConflictError(
                "insufficient_fuel",
                f"sale of {litres} litres exceeds tank {tank['code']} " f"level of {level} litres",
            )
        sale_id = store.insert_row(
            conn,
            "INSERT INTO fuel_sales (tank_id, vessel_id, litres, unit_cents, "
            "total_cents, sold_on, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                tank_id,
                vessel_id or None,
                litres,
                unit_cents,
                total_cents,
                sold_on,
                store.utc_now(),
            ),
        )
        conn.execute(
            "UPDATE fuel_tanks SET level_litres = level_litres - ? WHERE id = ?",
            (litres, tank_id),
        )
        store.audit(conn, actor, "sell", "fuel_tank", tank_id, f"sale {sale_id}")
    return {
        "id": sale_id,
        "tank_id": tank_id,
        "vessel_id": vessel_id or None,
        "litres": litres,
        "unit_cents": unit_cents,
        "total_cents": total_cents,
        "sold_on": sold_on,
        "level_litres": level - litres,
    }


def invoice_sale(
    conn: sqlite3.Connection,
    actor: str,
    *,
    sale_id: int,
    due_date: str,
) -> dict[str, object]:
    """Draft invoice to the vessel's customer for one fuel sale."""
    validate.require_positive(sale_id, "sale_id")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        sale = store.fetch_one(
            conn,
            "SELECT s.*, t.code AS tank_code, t.fuel_type AS fuel_type "
            "FROM fuel_sales s JOIN fuel_tanks t ON t.id = s.tank_id "
            "WHERE s.id = ?",
            sale_id,
            "fuel_sale",
        )
        store.require_not_invoiced(sale, "sale_already_invoiced", "fuel sale", sale_id)
        if sale["vessel_id"] is None:
            raise StateError(
                "sale_not_invoicable",
                f"fuel sale {sale_id} has no vessel to invoice",
            )
        vessel = get_vessel(conn, store.as_int(sale["vessel_id"]))
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(vessel["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"{sale['fuel_type']} from tank {sale['tank_code']} " f"on {sale['sold_on']}",
                    store.as_int(sale["litres"]),
                    store.as_int(sale["unit_cents"]),
                )
            ],
        )
        store.mark_invoiced(conn, actor, "fuel_sales", sale_id, store.as_int(invoice["id"]))
    return invoice


def fuel_status(conn: sqlite3.Connection) -> list[dict[str, object]]:
    status: list[dict[str, object]] = []
    for tank in list_tanks(conn):
        level = store.as_int(tank["level_litres"])
        capacity = store.as_int(tank["capacity_litres"])
        tank["level_percent_basis_points"] = level * 10000 // capacity
        tank["low_stock"] = level <= store.as_int(tank["reorder_litres"])
        status.append(tank)
    return status


def sales_report(conn: sqlite3.Connection) -> dict[str, object]:
    by_type = store.fetch_all(
        conn,
        "SELECT t.fuel_type AS fuel_type, SUM(s.litres) AS litres, "
        "SUM(s.total_cents) AS total_cents, COUNT(*) AS sales "
        "FROM fuel_sales s JOIN fuel_tanks t ON t.id = s.tank_id "
        "GROUP BY t.fuel_type ORDER BY t.fuel_type",
    )
    by_month = store.fetch_all(
        conn,
        "SELECT substr(s.sold_on, 1, 7) AS month, SUM(s.litres) AS litres, "
        "SUM(s.total_cents) AS total_cents, COUNT(*) AS sales "
        "FROM fuel_sales s GROUP BY month ORDER BY month",
    )
    return {
        "by_fuel_type": by_type,
        "by_month": by_month,
        "total_litres": sum(store.as_int(row["litres"]) for row in by_type),
        "total_cents": sum(store.as_int(row["total_cents"]) for row in by_type),
    }
