"""Marina gym and fitness room bookings.

A room is shared rather than exclusive: overlapping bookings may run
side by side while their people still fit the room capacity, counted
over the half-open window ``[starts_at, ends_at)``. Equipment units
are reserved the same way, so two bookings cannot promise the same
rower twice. A members-only room refuses anyone without an active
club membership covering the booking's start date; the hourly rate is
snapshotted at booking time and invoiced per started hour once the
booking completes.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise import booking_common, memberships, store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

ROOM_STATUSES = ("available", "maintenance", "closed")
EQUIPMENT_STATUSES = ("available", "maintenance", "retired")
BOOKING_STATUSES = ("booked", "cancelled", "completed")
MAX_BOOKING = timedelta(hours=4)


def create_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    hourly_cents: int,
    members_only: bool = False,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    with store.write_transaction(conn):
        store.require_unique(conn, "gym_rooms", "code", clean_code, "duplicate_gym_room_code")
        room_id = store.insert_row(
            conn,
            "INSERT INTO gym_rooms (code, name, capacity, hourly_cents, members_only, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (clean_code, clean_name, capacity, hourly_cents, int(members_only), store.utc_now()),
        )
        store.audit(conn, actor, "create", "gym_room", room_id, clean_code)
    return get_room(conn, room_id)


def get_room(conn: sqlite3.Connection, room_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM gym_rooms WHERE id = ?", room_id, "room_id", "gym_room"
    )


def list_rooms(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ROOM_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM gym_rooms WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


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
                table="gym_bookings",
                parent_key="room_id",
                parent_id=room_id,
                now=now,
                code="gym_room_has_future_bookings",
                message=f"gym room {room_id} has {{count}} current/future booking(s)",
            )
        store.set_status(conn, actor, "gym_rooms", room_id, status)
    return get_room(conn, room_id)


def add_equipment(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    code: str,
    name: str,
    kind: str,
    quantity: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    clean_kind = validate.require_text(kind, "kind", max_length=64)
    validate.require_positive(quantity, "quantity")
    with store.write_transaction(conn):
        get_room(conn, room_id)
        store.require_unique(
            conn, "gym_equipment", "code", clean_code, "duplicate_gym_equipment_code"
        )
        equipment_id = store.insert_row(
            conn,
            "INSERT INTO gym_equipment (room_id, code, name, kind, quantity, status, "
            "created_at) VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (room_id, clean_code, clean_name, clean_kind, quantity, store.utc_now()),
        )
        store.audit(conn, actor, "create", "gym_equipment", equipment_id, clean_code)
    return get_equipment(conn, equipment_id)


def get_equipment(conn: sqlite3.Connection, equipment_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT e.*, r.code AS room_code FROM gym_equipment e "
        "JOIN gym_rooms r ON r.id = e.room_id WHERE e.id = ?",
        equipment_id,
        "equipment_id",
        "gym_equipment",
    )


def list_equipment(
    conn: sqlite3.Connection, *, room_id: int = 0, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", EQUIPMENT_STATUSES))
    validate.require_non_negative(room_id, "room_id")
    return store.fetch_all(
        conn,
        "SELECT e.*, r.code AS room_code FROM gym_equipment e "
        "JOIN gym_rooms r ON r.id = e.room_id "
        "WHERE (? = 0 OR e.room_id = ?) AND (? = '' OR e.status = ?) "
        "ORDER BY r.code, e.code LIMIT ?",
        (room_id, room_id, status, status, limit),
    )


def set_equipment_status(
    conn: sqlite3.Connection,
    actor: str,
    equipment_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", EQUIPMENT_STATUSES)
    with store.write_transaction(conn):
        get_equipment(conn, equipment_id)
        if status != "available":
            moment = (now or datetime.now()).strftime(booking_common.DATETIME_FORMAT)
            reserved = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM gym_booking_equipment be "
                "JOIN gym_bookings b ON b.id = be.booking_id "
                "WHERE be.equipment_id = ? AND b.status = 'booked' AND b.ends_at > ?",
                (equipment_id, moment),
            )
            if reserved:
                raise StateError(
                    "gym_equipment_has_future_bookings",
                    f"gym equipment {equipment_id} has {reserved} current/future booking(s)",
                )
        store.set_status(conn, actor, "gym_equipment", equipment_id, status)
    return get_equipment(conn, equipment_id)


def _parse_equipment_requests(
    requests: list[str] | tuple[str, ...],
) -> list[tuple[str, int]]:
    """``CODE:QTY`` reservation requests, duplicates refused whole."""
    parsed: list[tuple[str, int]] = []
    seen: set[str] = set()
    for request in requests:
        code, separator, quantity = request.partition(":")
        clean_code = validate.require_code(code.strip(), "equipment")
        if not separator or not quantity.strip().isdigit():
            raise ValidationError(
                "invalid_equipment_request",
                f"equipment request must be CODE:QUANTITY: {request!r}",
            )
        units = int(quantity)
        validate.require_positive(units, "equipment quantity")
        if clean_code in seen:
            raise ValidationError(
                "duplicate_equipment_request", f"equipment {clean_code} requested twice"
            )
        seen.add(clean_code)
        parsed.append((clean_code, units))
    return parsed


def book_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    people: int,
    equipment: list[str] | tuple[str, ...] = (),
) -> dict[str, object]:
    validate.require_positive(people, "people")
    booking_common.parse_window(
        starts_at,
        ends_at,
        maximum=MAX_BOOKING,
        interval_code="invalid_gym_interval",
        interval_message="ends_at must be after starts_at",
        too_long_code="gym_booking_too_long",
        too_long_message="gym bookings are at most 4 hours",
    )
    requests = _parse_equipment_requests(equipment)
    with store.write_transaction(conn):
        room = get_room(conn, room_id)
        customer = get_customer(conn, customer_id)
        store.require_state(room, "available", "gym_room_not_available", "gym room", room["code"])
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        if store.as_int(room["members_only"]):
            start_day = date.fromisoformat(starts_at[:10])
            if not memberships.has_active_membership(conn, customer_id, start_day):
                raise StateError(
                    "gym_membership_required",
                    f"gym room {room['code']} is members only and customer "
                    f"{customer_id} has no active membership on {start_day.isoformat()}",
                )
        capacity = store.as_int(room["capacity"])
        booked_people = store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(people), 0) FROM gym_bookings "
            "WHERE room_id = ? AND status = 'booked' "
            "AND starts_at < ? AND ? < ends_at",
            (room_id, ends_at, starts_at),
        )
        if booked_people + people > capacity:
            raise ConflictError(
                "gym_room_full",
                f"gym room {room['code']} has {capacity - booked_people} place(s) "
                f"left in that window; {people} requested",
            )
        reserved: list[tuple[int, int]] = []
        for code, units in requests:
            row = store.fetch_first(conn, "SELECT * FROM gym_equipment WHERE code = ?", (code,))
            if row is None:
                raise ValidationError("gym_equipment_not_found", f"no gym equipment {code}")
            item = dict(row)
            if store.as_int(item["room_id"]) != room_id:
                raise ValidationError(
                    "gym_equipment_wrong_room",
                    f"gym equipment {code} is not in gym room {room['code']}",
                )
            store.require_state(
                item, "available", "gym_equipment_not_available", "gym equipment", code
            )
            held = store.fetch_count(
                conn,
                "SELECT COALESCE(SUM(be.quantity), 0) FROM gym_booking_equipment be "
                "JOIN gym_bookings b ON b.id = be.booking_id "
                "WHERE be.equipment_id = ? AND b.status = 'booked' "
                "AND b.starts_at < ? AND ? < b.ends_at",
                (store.as_int(item["id"]), ends_at, starts_at),
            )
            available = store.as_int(item["quantity"]) - held
            if units > available:
                raise ConflictError(
                    "gym_equipment_unavailable",
                    f"gym equipment {code} has {available} unit(s) left "
                    f"in that window; {units} requested",
                )
            reserved.append((store.as_int(item["id"]), units))
        booking_id = store.insert_row(
            conn,
            "INSERT INTO gym_bookings (room_id, customer_id, starts_at, ends_at, "
            "people, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)",
            (
                room_id,
                customer_id,
                starts_at,
                ends_at,
                people,
                store.as_int(room["hourly_cents"]),
                store.utc_now(),
            ),
        )
        for equipment_id, units in reserved:
            store.insert_row(
                conn,
                "INSERT INTO gym_booking_equipment (booking_id, equipment_id, quantity, "
                "created_at) VALUES (?, ?, ?, ?)",
                (booking_id, equipment_id, units, store.utc_now()),
            )
        store.audit(conn, actor, "book", "gym_booking", booking_id, str(room["code"]))
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    booking = store.fetch_by_id(
        conn,
        "SELECT b.*, r.code AS room_code, c.name AS customer_name "
        "FROM gym_bookings b JOIN gym_rooms r ON r.id = b.room_id "
        "JOIN customers c ON c.id = b.customer_id WHERE b.id = ?",
        booking_id,
        "booking_id",
        "gym_booking",
    )
    booking["equipment"] = store.fetch_all(
        conn,
        "SELECT e.code AS code, e.name AS name, be.quantity AS quantity "
        "FROM gym_booking_equipment be JOIN gym_equipment e ON e.id = be.equipment_id "
        "WHERE be.booking_id = ? ORDER BY e.code",
        (booking_id,),
    )
    return booking


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT b.*, r.code AS room_code, c.name AS customer_name "
        "FROM gym_bookings b JOIN gym_rooms r ON r.id = b.room_id "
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
            current, "booked", "invalid_gym_transition", "gym booking", booking_id, target
        )
        store.set_status(conn, actor, "gym_bookings", booking_id, target, action=target, detail="")
    return get_booking(conn, booking_id)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "completed", "gym_booking_not_completed", "gym booking", booking_id
        )
        store.require_not_invoiced(
            booking, "gym_booking_already_invoiced", "gym booking", booking_id
        )
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        end = parse_datetime(str(booking["ends_at"]), "ends_at")
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Gym room {booking['room_code']} "
                    f"{booking['starts_at']}..{booking['ends_at']}",
                    booking_common.billable_hours(start, end),
                    store.as_int(booking["hourly_cents"]),
                )
            ],
        )
        store.mark_invoiced(conn, actor, "gym_bookings", booking_id, store.as_int(invoice["id"]))
    return invoice


def gym_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = booking_common.status_counts(conn, "gym_bookings", BOOKING_STATUSES)
    equipment = store.fetch_first(
        conn,
        "SELECT COUNT(*) AS items, COALESCE(SUM(quantity), 0) AS units, "
        "COALESCE(SUM(CASE WHEN status = 'available' THEN quantity END), 0) "
        "AS available_units FROM gym_equipment",
    )
    revenue_rows = booking_common.monthly_revenue(conn, "gym_bookings", coalesce=False)
    return {
        "rooms": store.fetch_count(conn, "SELECT COUNT(*) FROM gym_rooms"),
        "members_only_rooms": store.fetch_count(
            conn, "SELECT COUNT(*) FROM gym_rooms WHERE members_only = 1"
        ),
        "equipment_items": store.as_int(equipment["items"]) if equipment else 0,
        "equipment_units": store.as_int(equipment["units"]) if equipment else 0,
        "equipment_available_units": (
            store.as_int(equipment["available_units"]) if equipment else 0
        ),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "revenue_by_month": [
            {"month": str(row["month"]), "revenue_cents": store.as_int(row["revenue_cents"] or 0)}
            for row in revenue_rows
        ],
    }
