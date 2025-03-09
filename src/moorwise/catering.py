"""Catering catalog and add-on lines for clubhouse bookings.

Catalog prices are snapshotted onto a booking line when the add-on is
ordered, so repricing or discontinuing an item never rewrites a booking
that is already made. Lines only change while the booking is still
``booked``, and one item's quantity never exceeds the guest count.
"""

from __future__ import annotations

import sqlite3

from moorwise import clubhouse, store, validate
from moorwise.errors import StateError, ValidationError

CATERING_STATUSES = clubhouse.CATERING_STATUSES


def create_catering_item(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    unit: str,
    unit_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    clean_unit = validate.require_text(unit, "unit", max_length=40)
    validate.require_non_negative(unit_cents, "unit_cents")
    with store.write_transaction(conn):
        store.require_unique(conn, "catering_items", "code", clean_code, "duplicate_catering_code")
        item_id = store.insert_row(
            conn,
            "INSERT INTO catering_items (code, name, unit, unit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, 'active', ?)",
            (clean_code, clean_name, clean_unit, unit_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "catering_item", item_id, clean_code)
    return get_catering_item(conn, item_id)


def get_catering_item(conn: sqlite3.Connection, item_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM catering_items WHERE id = ?", item_id, "item_id", "catering_item"
    )


def list_catering_items(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CATERING_STATUSES))
    query = "SELECT * FROM catering_items WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?"
    return store.fetch_all(conn, query, (status, status, limit))


def set_catering_status(
    conn: sqlite3.Connection, actor: str, item_id: int, status: str
) -> dict[str, object]:
    validate.require_choice(status, "status", CATERING_STATUSES)
    with store.write_transaction(conn):
        get_catering_item(conn, item_id)
        store.set_status(conn, actor, "catering_items", item_id, status)
    return get_catering_item(conn, item_id)


def reprice_catering_item(
    conn: sqlite3.Connection, actor: str, item_id: int, unit_cents: int
) -> dict[str, object]:
    """Change the catalog price; existing booking lines keep their snapshot."""
    validate.require_non_negative(unit_cents, "unit_cents")
    with store.write_transaction(conn):
        item = get_catering_item(conn, item_id)
        conn.execute("UPDATE catering_items SET unit_cents = ? WHERE id = ?", (unit_cents, item_id))
        store.audit(
            conn,
            actor,
            "reprice",
            "catering_item",
            item_id,
            f"{store.as_int(item['unit_cents'])}->{unit_cents}",
        )
    return get_catering_item(conn, item_id)


def add_catering(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    item_id: int,
    quantity: int,
) -> dict[str, object]:
    """Add a catering add-on to a booked hire, snapshotting its price.

    Adding the same item again grows the existing line rather than
    duplicating it, and the total quantity for one item never exceeds
    the guest count: catering is ordered per guest, and ordering more
    covers than guests is a mistake, not a clamp.
    """
    validate.require_positive(quantity, "quantity")
    with store.write_transaction(conn):
        booking = clubhouse.get_booking(conn, booking_id)
        store.require_state(
            booking, "booked", "clubhouse_booking_not_booked", "clubhouse booking", booking_id
        )
        item = get_catering_item(conn, item_id)
        store.require_state(
            item, "active", "catering_item_not_active", "catering item", item["code"]
        )
        existing = store.fetch_first(
            conn,
            "SELECT * FROM clubhouse_catering_lines WHERE booking_id = ? AND item_id = ?",
            (booking_id, item_id),
        )
        already = store.as_int(existing["quantity"]) if existing else 0
        guests = store.as_int(booking["guests"])
        if already + quantity > guests:
            raise ValidationError(
                "catering_exceeds_guests",
                f"{already + quantity} x {item['code']} exceeds {guests} guests",
            )
        if existing:
            conn.execute(
                "UPDATE clubhouse_catering_lines SET quantity = ? WHERE id = ?",
                (already + quantity, store.as_int(existing["id"])),
            )
            line_id = store.as_int(existing["id"])
        else:
            line_id = store.insert_row(
                conn,
                "INSERT INTO clubhouse_catering_lines (booking_id, item_id, quantity, "
                "unit_cents, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    booking_id,
                    item_id,
                    quantity,
                    store.as_int(item["unit_cents"]),
                    store.utc_now(),
                ),
            )
        store.audit(
            conn,
            actor,
            "add_catering",
            "clubhouse_booking",
            booking_id,
            f"{item['code']}x{quantity}",
        )
        lines = clubhouse.list_catering_lines(conn, booking_id=booking_id)
        line = next(row for row in lines if store.as_int(row["id"]) == line_id)
    return line


def remove_catering(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, item_id: int
) -> dict[str, object]:
    with store.write_transaction(conn):
        booking = clubhouse.get_booking(conn, booking_id)
        store.require_state(
            booking, "booked", "clubhouse_booking_not_booked", "clubhouse booking", booking_id
        )
        existing = store.fetch_first(
            conn,
            "SELECT l.*, i.code AS item_code FROM clubhouse_catering_lines l "
            "JOIN catering_items i ON i.id = l.item_id "
            "WHERE l.booking_id = ? AND l.item_id = ?",
            (booking_id, item_id),
        )
        if existing is None:
            raise StateError(
                "catering_line_not_found",
                f"booking {booking_id} has no catering item {item_id}",
            )
        conn.execute(
            "DELETE FROM clubhouse_catering_lines WHERE id = ?", (store.as_int(existing["id"]),)
        )
        store.audit(
            conn,
            actor,
            "remove_catering",
            "clubhouse_booking",
            booking_id,
            str(existing["item_code"]),
        )
    return clubhouse.get_booking(conn, booking_id)
