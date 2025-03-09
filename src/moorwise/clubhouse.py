"""Clubhouse room hire with catering add-ons.

A room is hired for a half-open window ``[starts_at, ends_at)``, so a
party ending at 18:00 and another starting at 18:00 do not clash. The
hourly rate and the refundable deposit are snapshotted at booking time;
the deposit is held outside the invoice and settled explicitly, either
returned or forfeited, never silently netted against the bill.

Catering is ordered from a small catalog of add-ons (buffets, drinks
packages, equipment). Each add-on line snapshots the catalog price when
it is added, so repricing the catalog never rewrites a booking that is
already made. Lines can only change while the booking is still
``booked``; once it completes, the invoice is the room hire per started
hour plus one line per catering add-on, created exactly once.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import booking_common, store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.registry import get_customer

ROOM_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "cancelled", "completed")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")
CATERING_STATUSES = ("active", "discontinued")
MAX_BOOKING = timedelta(hours=12)


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    hourly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    with store.write_transaction(conn):
        store.require_unique(conn, "clubhouse_rooms", "code", clean_code, "duplicate_room_code")
        room_id = store.insert_row(
            conn,
            "INSERT INTO clubhouse_rooms (code, name, capacity, hourly_cents, "
            "deposit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_name,
                capacity,
                hourly_cents,
                deposit_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "clubhouse_room", room_id, clean_code)
    return get_room(conn, room_id)


def get_room(conn: sqlite3.Connection, room_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM clubhouse_rooms WHERE id = ?", room_id, "room_id", "clubhouse_room"
    )


def list_rooms(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ROOM_STATUSES))
    query = "SELECT * FROM clubhouse_rooms WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?"
    return store.fetch_all(conn, query, (status, status, limit))


def set_room_status(
    conn: sqlite3.Connection,
    actor: str,
    room_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", ROOM_STATUSES)
    with store.write_transaction(conn):
        get_room(conn, room_id)
        if status != "available":
            booking_common.require_no_future_bookings(
                conn,
                table="clubhouse_bookings",
                parent_key="room_id",
                parent_id=room_id,
                now=now,
                code="clubhouse_room_has_future_bookings",
                message=f"clubhouse room {room_id} has {{count}} current/future booking(s)",
            )
        store.set_status(conn, actor, "clubhouse_rooms", room_id, status)
    return get_room(conn, room_id)


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    guests: int,
) -> dict[str, object]:
    validate.require_positive(guests, "guests")
    booking_common.parse_window(
        starts_at,
        ends_at,
        maximum=MAX_BOOKING,
        interval_code="invalid_clubhouse_interval",
        interval_message="ends_at must be after starts_at",
        too_long_code="clubhouse_booking_too_long",
        too_long_message="clubhouse bookings are at most 12 hours",
    )
    with store.write_transaction(conn):
        room = get_room(conn, room_id)
        customer = get_customer(conn, customer_id)
        store.require_state(
            room, "available", "clubhouse_room_not_available", "clubhouse room", room["code"]
        )
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        booking_common.require_guests_fit(
            guests,
            room["capacity"],
            f"{guests} guests exceed clubhouse room capacity {room['capacity']}",
        )
        booking_common.require_window_free(
            conn,
            table="clubhouse_bookings",
            parent_key="room_id",
            parent_id=room_id,
            starts_at=starts_at,
            ends_at=ends_at,
            code="clubhouse_room_occupied",
            message=f"clubhouse room {room['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO clubhouse_bookings (room_id, customer_id, starts_at, ends_at, "
            "guests, hourly_cents, deposit_cents, deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                room_id,
                customer_id,
                starts_at,
                ends_at,
                guests,
                store.as_int(room["hourly_cents"]),
                store.as_int(room["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", "clubhouse_booking", booking_id, str(room["code"]))
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    booking = store.fetch_by_id(
        conn,
        "SELECT b.*, r.code AS room_code, c.name AS customer_name "
        "FROM clubhouse_bookings b JOIN clubhouse_rooms r ON r.id = b.room_id "
        "JOIN customers c ON c.id = b.customer_id WHERE b.id = ?",
        booking_id,
        "booking_id",
        "clubhouse_booking",
    )
    catering = list_catering_lines(conn, booking_id=booking_id)
    booking["catering"] = catering
    booking["catering_cents"] = sum(
        store.as_int(line["quantity"]) * store.as_int(line["unit_cents"]) for line in catering
    )
    return booking


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT b.*, r.code AS room_code, c.name AS customer_name, "
        "COALESCE((SELECT SUM(l.quantity * l.unit_cents) "
        "FROM clubhouse_catering_lines l WHERE l.booking_id = b.id), 0) AS catering_cents "
        "FROM clubhouse_bookings b JOIN clubhouse_rooms r ON r.id = b.room_id "
        "JOIN customers c ON c.id = b.customer_id "
        "WHERE (? = '' OR b.status = ?) ORDER BY b.starts_at, b.id LIMIT ?",
        (status, status, limit),
    )


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", ("cancelled", "completed"))
    with store.write_transaction(conn):
        current = get_booking(conn, booking_id)
        store.require_state(
            current,
            "booked",
            "invalid_clubhouse_transition",
            "clubhouse booking",
            booking_id,
            target,
        )
        store.set_status(
            conn, actor, "clubhouse_bookings", booking_id, target, action=target, detail=""
        )
    return get_booking(conn, booking_id)


def settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting is
    for damage or mess left by a party that actually used the room.
    """
    validate.require_choice(outcome, "deposit_status", ("returned", "forfeited"))
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            ("cancelled", "completed"),
            "clubhouse_booking_not_finished",
            "clubhouse booking",
            booking_id,
        )
        if booking["deposit_status"] != "held":
            store.require_state(
                {"status": booking["deposit_status"]},
                "held",
                "clubhouse_deposit_already_settled",
                "clubhouse deposit",
                booking_id,
            )
        if outcome == "forfeited" and booking["status"] == "cancelled":
            store.require_state(
                booking,
                "completed",
                "clubhouse_deposit_forfeit_needs_completed",
                "clubhouse booking",
                booking_id,
            )
        conn.execute(
            "UPDATE clubhouse_bookings SET deposit_status = ? WHERE id = ?",
            (outcome, booking_id),
        )
        store.audit(
            conn,
            actor,
            "deposit_" + outcome,
            "clubhouse_booking",
            booking_id,
            str(store.as_int(booking["deposit_cents"])),
        )
    return get_booking(conn, booking_id)


def list_catering_lines(
    conn: sqlite3.Connection, *, booking_id: int, limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return store.fetch_all(
        conn,
        "SELECT l.*, i.code AS item_code, i.name AS item_name, i.unit AS item_unit "
        "FROM clubhouse_catering_lines l JOIN catering_items i ON i.id = l.item_id "
        "WHERE l.booking_id = ? ORDER BY l.id LIMIT ?",
        (booking_id, limit),
    )


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice: room per started hour plus each catering line, once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "completed", "clubhouse_booking_not_completed", "clubhouse booking", booking_id
        )
        store.require_not_invoiced(
            booking, "clubhouse_booking_already_invoiced", "clubhouse booking", booking_id
        )
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        lines: list[tuple[str, int, int]] = [
            (
                f"Clubhouse room {booking['room_code']} "
                f"{booking['starts_at']}..{booking['ends_at']}",
                booking_common.billable_hours(start, end),
                store.as_int(booking["hourly_cents"]),
            )
        ]
        for line in list_catering_lines(conn, booking_id=booking_id):
            lines.append(
                (
                    f"Catering {line['item_name']} ({line['item_unit']})",
                    store.as_int(line["quantity"]),
                    store.as_int(line["unit_cents"]),
                )
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        store.mark_invoiced(
            conn, actor, "clubhouse_bookings", booking_id, store.as_int(invoice["id"])
        )
    return invoice


def clubhouse_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = booking_common.status_counts(conn, "clubhouse_bookings", BOOKING_STATUSES)
    deposits = store.fetch_first(
        conn,
        "SELECT COALESCE(SUM(CASE WHEN deposit_status = 'held' THEN deposit_cents END), 0) "
        "AS held, COALESCE(SUM(CASE WHEN deposit_status = 'forfeited' "
        "THEN deposit_cents END), 0) AS forfeited FROM clubhouse_bookings",
    )
    catering = store.fetch_first(
        conn,
        "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) AS ordered "
        "FROM clubhouse_catering_lines l "
        "JOIN clubhouse_bookings b ON b.id = l.booking_id WHERE b.status != 'cancelled'",
    )
    revenue_rows = booking_common.monthly_revenue(conn, "clubhouse_bookings", coalesce=False)
    return {
        "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM clubhouse_rooms"),
        "catering_items": store.fetch_count(
            conn, "SELECT COUNT(*) FROM catering_items WHERE status = 'active'"
        ),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "deposits_held_cents": store.as_int(deposits["held"]) if deposits else 0,
        "deposits_forfeited_cents": store.as_int(deposits["forfeited"]) if deposits else 0,
        "catering_ordered_cents": store.as_int(catering["ordered"]) if catering else 0,
        "revenue_by_month": [
            {"month": str(row["month"]), "revenue_cents": store.as_int(row["revenue_cents"] or 0)}
            for row in revenue_rows
        ],
    }
