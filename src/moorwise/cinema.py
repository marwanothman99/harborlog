"""Marina cinema: screening rooms, film screenings and seat bookings.

A screening room has a fixed seat capacity (a subset of it step-free
accessible seating), a projection format and a ticket price per seat
in integer USD cents. A screening is one film showing in one room; it
snapshots the room's capacity, accessible seats, format and ticket
price, so refitting or repricing the room never rewrites a showing
already on sale. A booking holds seats for a named guest, optionally
tied to a customer; walk-ups pay at the door and cannot be invoiced.

Capacity is counted over bookings still holding seats (``booked`` and
``admitted``), accessible seats separately against the accessible
subset; a booking that does not fit whole is refused whole. A room
cannot show two films at once: screenings occupy the half-open
window from the start for the runtime, touching screenings are
allowed, and cancelling one cancels its held bookings. Admission
closes when the screening starts.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import booking_common, store, validate, window_common
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError

ROOM_STATUSES = ("available", "maintenance", "closed")
ROOM_FORMATS = ("standard", "3d", "imax")
SCREENING_STATUSES = ("scheduled", "started", "completed", "cancelled")
BOOKING_STATUSES = ("booked", "admitted", "cancelled")
_DATETIME_FORMAT = booking_common.DATETIME_FORMAT
_MAX_RUNTIME_MINUTES = 360


def add_room(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    ticket_cents: int,
    format: str = "standard",
    accessible_seats: int = 0,
) -> dict[str, object]:
    """Add one screening room; codes are unique case-insensitively."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(ticket_cents, "ticket_cents")
    validate.require_choice(format, "format", ROOM_FORMATS)
    validate.require_non_negative(accessible_seats, "accessible_seats")
    if accessible_seats > capacity:
        raise ValidationError(
            "accessible_seats_exceed_capacity",
            f"accessible_seats {accessible_seats} exceeds capacity {capacity}",
        )
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn, "SELECT id FROM cinema_rooms WHERE code = ? COLLATE NOCASE", (clean_code,)
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_cinema_room_code", f"cinema room code {clean_code!r} already exists"
            )
        room_id = store.insert_row(
            conn,
            "INSERT INTO cinema_rooms (code, name, capacity, accessible_seats, "
            "format, ticket_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_name,
                capacity,
                accessible_seats,
                format,
                ticket_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "add", "cinema_room", room_id, clean_code)
    return get_room(conn, room_id)


def get_room(conn: sqlite3.Connection, room_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM cinema_rooms WHERE id = ?", room_id, "room_id", "cinema_room"
    )


def list_rooms(
    conn: sqlite3.Connection, *, status: str = "", format: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (status, "status", ROOM_STATUSES), (format, "format", ROOM_FORMATS)
    )
    return window_common.list_filtered(
        conn,
        "SELECT * FROM cinema_rooms",
        [("status", status), ("format", format)],
        "code, id",
        limit,
    )


def set_room_status(
    conn: sqlite3.Connection,
    actor: str,
    room_id: int,
    status: str,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """Set a room's status; out of service is refused under live screenings."""
    validate.require_choice(status, "status", ROOM_STATUSES)
    moment = (now or datetime.now()).strftime(_DATETIME_FORMAT)
    with store.write_transaction(conn):
        room = get_room(conn, room_id)
        if status != "available" and room["status"] == "available":
            live = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM cinema_screenings WHERE room_id = ? "
                "AND status = 'scheduled' AND starts_at >= ?",
                (room_id, moment),
            )
            if live:
                raise StateError(
                    "cinema_room_has_screenings",
                    f"cinema room {room_id} has {live} upcoming screening(s); "
                    "cancel them before taking it out of service",
                )
        conn.execute("UPDATE cinema_rooms SET status = ? WHERE id = ?", (status, room_id))
        store.audit(conn, actor, "status", "cinema_room", room_id, status)
    return get_room(conn, room_id)


def reprice_room(
    conn: sqlite3.Connection, actor: str, room_id: int, ticket_cents: int
) -> dict[str, object]:
    """Change the ticket price for future screenings; sold ones keep theirs."""
    validate.require_non_negative(ticket_cents, "ticket_cents")
    with store.write_transaction(conn):
        get_room(conn, room_id)
        conn.execute(
            "UPDATE cinema_rooms SET ticket_cents = ? WHERE id = ?", (ticket_cents, room_id)
        )
        store.audit(conn, actor, "reprice", "cinema_room", room_id, f"ticket {ticket_cents}")
    return get_room(conn, room_id)


def schedule_screening(
    conn: sqlite3.Connection,
    actor: str,
    *,
    room_id: int,
    film_title: str,
    starts_at: str,
    runtime_minutes: int,
) -> dict[str, object]:
    """Schedule one showing, snapshotting capacity and ticket price.

    The room must be available and free for the half-open window.
    """
    clean_title = validate.require_text(film_title, "film_title")
    starts = parse_datetime(starts_at, "starts_at")
    validate.require_positive(runtime_minutes, "runtime_minutes")
    if runtime_minutes > _MAX_RUNTIME_MINUTES:
        raise ValidationError(
            "cinema_film_too_long",
            f"runtime_minutes must be at most {_MAX_RUNTIME_MINUTES}",
        )
    ends = starts + timedelta(minutes=runtime_minutes)
    with store.write_transaction(conn):
        room = get_room(conn, room_id)
        store.require_state(room, "available", "cinema_room_not_available", "cinema room", room_id)
        clash = store.fetch_first(
            conn,
            "SELECT id FROM cinema_screenings WHERE room_id = ? AND status != 'cancelled' "
            "AND starts_at < ? AND ends_at > ?",
            (room_id, ends.strftime(_DATETIME_FORMAT), starts.strftime(_DATETIME_FORMAT)),
        )
        if clash is not None:
            raise ConflictError(
                "cinema_room_busy",
                f"cinema room {room_id} already has screening {clash[0]} in that window",
            )
        screening_id = store.insert_row(
            conn,
            "INSERT INTO cinema_screenings (room_id, film_title, starts_at, ends_at, "
            "runtime_minutes, capacity, accessible_seats, format, ticket_cents, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?)",
            (
                room_id,
                clean_title,
                starts.strftime(_DATETIME_FORMAT),
                ends.strftime(_DATETIME_FORMAT),
                runtime_minutes,
                store.as_int(room["capacity"]),
                store.as_int(room["accessible_seats"]),
                room["format"],
                store.as_int(room["ticket_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "schedule", "cinema_screening", screening_id, clean_title)
    return get_screening(conn, screening_id)


_SCREENING_SELECT = (
    "SELECT s.*, r.code AS room_code, r.name AS room_name, "
    "(SELECT COALESCE(SUM(seats), 0) FROM cinema_bookings "
    "WHERE screening_id = s.id AND status IN ('booked', 'admitted')) AS seats_booked, "
    "(SELECT COALESCE(SUM(accessible_seats), 0) FROM cinema_bookings "
    "WHERE screening_id = s.id AND status IN ('booked', 'admitted')) AS accessible_booked, "
    "(SELECT COALESCE(SUM(seats), 0) FROM cinema_bookings "
    "WHERE screening_id = s.id AND status = 'admitted') AS seats_admitted, "
    "(SELECT COALESCE(SUM(fare_cents), 0) FROM cinema_bookings "
    "WHERE screening_id = s.id AND status IN ('booked', 'admitted')) AS revenue_cents "
    "FROM cinema_screenings s JOIN cinema_rooms r ON r.id = s.room_id"
)


def _with_availability(screening: dict[str, object]) -> dict[str, object]:
    capacity = store.as_int(screening["capacity"])
    held = store.as_int(screening["seats_booked"])
    screening["seats_available"] = capacity - held
    screening["accessible_available"] = store.as_int(screening["accessible_seats"]) - store.as_int(
        screening["accessible_booked"]
    )
    screening["occupancy_basis_points"] = booking_common.occupancy_basis_points(held, capacity)
    return screening


def get_screening(conn: sqlite3.Connection, screening_id: int) -> dict[str, object]:
    screening = store.fetch_by_id(
        conn,
        _SCREENING_SELECT + " WHERE s.id = ?",
        screening_id,
        "screening_id",
        "cinema_screening",
    )
    return _with_availability(screening)


def list_screenings(
    conn: sqlite3.Connection,
    *,
    room_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SCREENING_STATUSES))
    screenings = window_common.list_filtered(
        conn,
        _SCREENING_SELECT,
        [("s.room_id", room_id), ("s.status", status)],
        "s.starts_at, s.id",
        limit,
    )
    return [_with_availability(screening) for screening in screenings]


def book_seats(
    conn: sqlite3.Connection,
    actor: str,
    *,
    screening_id: int,
    guest_name: str,
    seats: int = 1,
    accessible_seats: int = 0,
    customer_id: int = 0,
) -> dict[str, object]:
    """Book seats at the screening's snapshotted ticket price.

    ``customer_id`` 0 is a walk-up guest. ``accessible_seats`` is the
    step-free subset of ``seats``, counted against both capacities.
    """
    clean_name = validate.require_text(guest_name, "guest_name")
    validate.require_positive(seats, "seats")
    validate.require_non_negative(accessible_seats, "accessible_seats")
    if accessible_seats > seats:
        raise ValidationError(
            "accessible_seats_exceed_seats",
            f"accessible_seats {accessible_seats} exceeds seats {seats}",
        )
    with store.write_transaction(conn):
        screening = get_screening(conn, screening_id)
        store.require_state(
            screening,
            "scheduled",
            "cinema_screening_not_bookable",
            "cinema screening",
            screening_id,
        )
        booking_common.require_active_customer(conn, customer_id)
        held = store.fetch_all(
            conn,
            "SELECT COALESCE(SUM(seats), 0) AS seats, "
            "COALESCE(SUM(accessible_seats), 0) AS accessible "
            "FROM cinema_bookings WHERE screening_id = ? AND status IN ('booked', 'admitted')",
            (screening_id,),
        )[0]
        capacity = store.as_int(screening["capacity"])
        if store.as_int(held["seats"]) + seats > capacity:
            raise ConflictError(
                "cinema_screening_full",
                f"screening {screening_id} has {capacity - store.as_int(held['seats'])} "
                f"seat(s) left, cannot book {seats}",
            )
        accessible_capacity = store.as_int(screening["accessible_seats"])
        if store.as_int(held["accessible"]) + accessible_seats > accessible_capacity:
            raise ConflictError(
                "cinema_accessible_seats_full",
                f"screening {screening_id} has "
                f"{accessible_capacity - store.as_int(held['accessible'])} accessible "
                f"seat(s) left, cannot book {accessible_seats}",
            )
        fare = seats * store.as_int(screening["ticket_cents"])
        booking_id = store.insert_row(
            conn,
            "INSERT INTO cinema_bookings (screening_id, customer_id, guest_name, "
            "seats, accessible_seats, fare_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?)",
            (
                screening_id,
                customer_id or None,
                clean_name,
                seats,
                accessible_seats,
                fare,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "cinema_booking",
            booking_id,
            f"screening {screening_id} seats {seats}",
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT bk.*, s.film_title AS film_title, s.starts_at AS starts_at, "
    "s.status AS screening_status, s.ticket_cents AS ticket_cents, "
    "bk.invoice_id AS invoiced_invoice_id, c.name AS customer_name "
    "FROM cinema_bookings bk "
    "JOIN cinema_screenings s ON s.id = bk.screening_id "
    "LEFT JOIN customers c ON c.id = bk.customer_id"
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _BOOKING_SELECT + " WHERE bk.id = ?", booking_id, "booking_id", "cinema_booking"
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    screening_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return window_common.list_filtered(
        conn,
        _BOOKING_SELECT,
        [("bk.screening_id", screening_id), ("bk.customer_id", customer_id), ("bk.status", status)],
        "s.starts_at, bk.id",
        limit,
    )


def _set_booking_status(
    conn: sqlite3.Connection, actor: str, booking_id: int, status: str, action: str
) -> None:
    conn.execute("UPDATE cinema_bookings SET status = ? WHERE id = ?", (status, booking_id))
    store.audit(conn, actor, action, "cinema_booking", booking_id, status)


def admit_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Admit a booked guest; admission closes when the screening starts."""
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "booked",
            "invalid_cinema_booking_transition",
            "cinema booking",
            booking_id,
            "admitted",
        )
        if booking["screening_status"] != "scheduled":
            raise StateError(
                "cinema_not_admitting",
                f"screening {booking['screening_id']} is {booking['screening_status']}; "
                "admission is closed",
            )
        _set_booking_status(conn, actor, booking_id, "admitted", "admit")
    return get_booking(conn, booking_id)


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booked booking, freeing its seats for resale."""
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "booked",
            "invalid_cinema_booking_transition",
            "cinema booking",
            booking_id,
            "cancelled",
        )
        _set_booking_status(conn, actor, booking_id, "cancelled", "cancel")
    return get_booking(conn, booking_id)


def _transition_screening(
    conn: sqlite3.Connection,
    actor: str,
    screening_id: int,
    allowed: str,
    target: str,
    action: str,
) -> dict[str, object]:
    with store.write_transaction(conn):
        screening = get_screening(conn, screening_id)
        store.require_state(
            screening,
            allowed,
            "invalid_cinema_screening_transition",
            "cinema screening",
            screening_id,
            target,
        )
        conn.execute("UPDATE cinema_screenings SET status = ? WHERE id = ?", (target, screening_id))
        store.audit(conn, actor, action, "cinema_screening", screening_id, target)
    return get_screening(conn, screening_id)


def start_screening(conn: sqlite3.Connection, actor: str, screening_id: int) -> dict[str, object]:
    return _transition_screening(conn, actor, screening_id, "scheduled", "started", "start")


def complete_screening(
    conn: sqlite3.Connection, actor: str, screening_id: int
) -> dict[str, object]:
    return _transition_screening(conn, actor, screening_id, "started", "completed", "complete")


def cancel_screening(conn: sqlite3.Connection, actor: str, screening_id: int) -> dict[str, object]:
    """Cancel a scheduled screening and every booking holding seats.

    Held bookings are audited one by one before the screening itself.
    """
    with store.write_transaction(conn):
        screening = get_screening(conn, screening_id)
        store.require_state(
            screening,
            "scheduled",
            "invalid_cinema_screening_transition",
            "cinema screening",
            screening_id,
            "cancelled",
        )
        held = store.fetch_all(
            conn,
            "SELECT id FROM cinema_bookings WHERE screening_id = ? "
            "AND status IN ('booked', 'admitted') ORDER BY id",
            (screening_id,),
        )
        conn.execute(
            "UPDATE cinema_bookings SET status = 'cancelled' "
            "WHERE screening_id = ? AND status IN ('booked', 'admitted')",
            (screening_id,),
        )
        for booking in held:
            store.audit(
                conn,
                actor,
                "cancel",
                "cinema_booking",
                store.as_int(booking["id"]),
                "screening cancelled",
            )
        conn.execute(
            "UPDATE cinema_screenings SET status = 'cancelled' WHERE id = ?", (screening_id,)
        )
        store.audit(conn, actor, "cancel", "cinema_screening", screening_id, "cancelled")
    return get_screening(conn, screening_id)
