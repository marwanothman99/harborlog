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

from moorwise import booking_common, memberships, store, validate, venue_common, window_common
from moorwise.errors import ConflictError, StateError, ValidationError

ROOM_STATUSES = venue_common.VENUE_STATUSES
EQUIPMENT_STATUSES = ("available", "maintenance", "retired")
BOOKING_STATUSES = venue_common.BOOKING_STATUSES
MAX_BOOKING = timedelta(hours=4)

_SPEC = venue_common.VenueSpec(
    venue_table="gym_rooms",
    booking_table="gym_bookings",
    parent_key="room_id",
    venue_entity="gym_room",
    booking_entity="gym_booking",
    id_field="room_id",
    code_alias="room_code",
    label="gym room",
    booking_label="gym booking",
    duplicate_code="duplicate_gym_room_code",
    not_available_code="gym_room_not_available",
    occupied_code="gym_room_full",
    has_future_code="gym_room_has_future_bookings",
    invalid_transition_code="invalid_gym_transition",
    interval_code="invalid_gym_interval",
    too_long_code="gym_booking_too_long",
    max_booking=MAX_BOOKING,
    invoice_label="Gym room",
    not_completed_code="gym_booking_not_completed",
    already_invoiced_code="gym_booking_already_invoiced",
)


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
    return venue_common.create_venue(
        conn,
        actor,
        _SPEC,
        code=code,
        name=name,
        capacity=capacity,
        hourly_cents=hourly_cents,
        extra=(("members_only", int(members_only), "flag"),),
    )


def get_room(conn: sqlite3.Connection, room_id: int) -> dict[str, object]:
    return venue_common.get_venue(conn, _SPEC, room_id)


def list_rooms(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return window_common.list_by_status(
        conn, "gym_rooms", ROOM_STATUSES, status=status, limit=limit
    )


def set_room_status(
    conn: sqlite3.Connection,
    actor: str,
    room_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    return venue_common.set_venue_status(conn, actor, _SPEC, room_id, status, now)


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
    return window_common.get_record(
        conn,
        "SELECT e.*, r.code AS room_code FROM gym_equipment e "
        "JOIN gym_rooms r ON r.id = e.room_id",
        equipment_id,
        "equipment_id",
        "gym_equipment",
        alias="e",
    )


def list_equipment(
    conn: sqlite3.Connection, *, room_id: int = 0, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", EQUIPMENT_STATUSES))
    validate.require_non_negative(room_id, "room_id")
    return window_common.list_filtered(
        conn,
        "SELECT e.*, r.code AS room_code FROM gym_equipment e "
        "JOIN gym_rooms r ON r.id = e.room_id",
        [("e.room_id", room_id), ("e.status", status)],
        "r.code, e.code",
        limit,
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
    venue_common.parse_booking_window(_SPEC, starts_at, ends_at)
    requests = _parse_equipment_requests(equipment)
    with store.write_transaction(conn):
        room = venue_common.fetch_bookable(conn, _SPEC, room_id, customer_id)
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
    booking = venue_common.get_booking_row(conn, _SPEC, booking_id)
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
    return venue_common.list_booking_rows(conn, _SPEC, status=status, limit=limit)


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    return venue_common.transition_booking(conn, actor, _SPEC, booking_id, target, get_booking)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once."""
    return venue_common.invoice_hourly(conn, actor, _SPEC, booking_id, due_date, get_booking)


def gym_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = venue_common.booking_counts(conn, _SPEC)
    equipment = store.fetch_first(
        conn,
        "SELECT COUNT(*) AS items, COALESCE(SUM(quantity), 0) AS units, "
        "COALESCE(SUM(CASE WHEN status = 'available' THEN quantity END), 0) "
        "AS available_units FROM gym_equipment",
    )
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
        "revenue_by_month": venue_common.revenue_by_month(conn, _SPEC),
    }
