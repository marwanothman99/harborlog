"""Marina shuttle: scheduled runs and passenger seat bookings.

A run is one departure of the courtesy shuttle on a named route (free
text such as ``"Marina - Town centre"``) with a fixed seat capacity. A
booking holds seats on one run for a named passenger, optionally tied
to a customer record; walk-up passengers book with no customer.

Capacity is counted over bookings still holding seats (``booked`` and
``boarded``); cancelling a booking frees its seats at once, and a
booking that does not fit whole is refused whole, never partly made.
Boarding closes when the run departs. Cancelling a run cancels every
booking still holding seats on it, since none of them can travel, and
frees the route and departure time for a replacement run.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_customer

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS shuttle_runs (
    id INTEGER PRIMARY KEY,
    route TEXT NOT NULL,
    departs_at TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shuttle_bookings (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES shuttle_runs(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS shuttle_runs_route_departure
    ON shuttle_runs (route, departs_at) WHERE status != 'cancelled';
CREATE INDEX IF NOT EXISTS shuttle_runs_status_departure
    ON shuttle_runs (status, departs_at);
CREATE INDEX IF NOT EXISTS shuttle_bookings_run_status
    ON shuttle_bookings (run_id, status);
CREATE INDEX IF NOT EXISTS shuttle_bookings_customer
    ON shuttle_bookings (customer_id, status);
"""

RUN_STATUSES = ("scheduled", "departed", "cancelled", "completed")
BOOKING_STATUSES = ("booked", "boarded", "cancelled")
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"
# Bookings in 'booked'/'boarded' still hold seats against run capacity;
# a cancelled booking holds nothing and frees its seats for resale.


def schedule_run(
    conn: sqlite3.Connection,
    actor: str,
    *,
    route: str,
    departs_at: str,
    capacity: int,
) -> dict[str, object]:
    """Schedule one shuttle departure on a route.

    The same route may not depart twice at the same minute; route
    names are compared case-insensitively so ``"Marina - Town"`` and
    ``"marina - town"`` cannot both run at 09:00. A cancelled run
    holds no slot, so its departure may be scheduled again.
    """
    clean_route = validate.require_text(route, "route")
    departs = parse_datetime(departs_at, "departs_at").strftime(_DATETIME_FORMAT)
    validate.require_positive(capacity, "capacity")
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn,
            "SELECT id FROM shuttle_runs WHERE route = ? COLLATE NOCASE "
            "AND departs_at = ? AND status != 'cancelled'",
            (clean_route, departs),
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_shuttle_run",
                f"route {clean_route!r} already has run {clash[0]} at {departs}",
            )
        run_id = store.insert_row(
            conn,
            "INSERT INTO shuttle_runs (route, departs_at, capacity, status, "
            "created_at) VALUES (?, ?, ?, 'scheduled', ?)",
            (clean_route, departs, capacity, store.utc_now()),
        )
        store.audit(conn, actor, "schedule", "shuttle_run", run_id, f"{clean_route} {departs}")
    return get_run(conn, run_id)


_RUN_SELECT = (
    "SELECT r.*, "
    "(SELECT COALESCE(SUM(seats), 0) FROM shuttle_bookings "
    "WHERE run_id = r.id AND status IN ('booked', 'boarded')) AS seats_booked, "
    "(SELECT COALESCE(SUM(seats), 0) FROM shuttle_bookings "
    "WHERE run_id = r.id AND status = 'boarded') AS seats_boarded "
    "FROM shuttle_runs r"
)


def _with_occupancy(run: dict[str, object]) -> dict[str, object]:
    capacity = store.as_int(run["capacity"])
    booked = store.as_int(run["seats_booked"])
    run["seats_available"] = capacity - booked
    # Floored, so a run one seat short of full never reads as 100%.
    run["occupancy_basis_points"] = booked * 10000 // capacity
    return run


def get_run(conn: sqlite3.Connection, run_id: int) -> dict[str, object]:
    run = store.fetch_by_id(conn, _RUN_SELECT + " WHERE r.id = ?", run_id, "run_id", "shuttle_run")
    return _with_occupancy(run)


def list_runs(
    conn: sqlite3.Connection,
    *,
    route: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", RUN_STATUSES))
    runs = store.fetch_all(
        conn,
        _RUN_SELECT + " WHERE (? = '' OR r.route = ? COLLATE NOCASE) "
        "AND (? = '' OR r.status = ?) ORDER BY r.departs_at, r.id LIMIT ?",
        (route, route, status, status, limit),
    )
    return [_with_occupancy(run) for run in runs]


def _set_run_status(
    conn: sqlite3.Connection, actor: str, run_id: int, status: str, action: str
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE shuttle_runs SET status = ? WHERE id = ?", (status, run_id))
    store.audit(conn, actor, action, "shuttle_run", run_id, status)


def depart_run(conn: sqlite3.Connection, actor: str, run_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        run = get_run(conn, run_id)
        store.require_state(
            run, "scheduled", "invalid_shuttle_run_transition", "shuttle run", run_id, "departed"
        )
        _set_run_status(conn, actor, run_id, "departed", "depart")
    return get_run(conn, run_id)


def complete_run(conn: sqlite3.Connection, actor: str, run_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        run = get_run(conn, run_id)
        store.require_state(
            run, "departed", "invalid_shuttle_run_transition", "shuttle run", run_id, "completed"
        )
        _set_run_status(conn, actor, run_id, "completed", "complete")
    return get_run(conn, run_id)


def cancel_run(conn: sqlite3.Connection, actor: str, run_id: int) -> dict[str, object]:
    """Cancel a scheduled run and every booking still holding seats."""
    with store.write_transaction(conn):
        run = get_run(conn, run_id)
        store.require_state(
            run, "scheduled", "invalid_shuttle_run_transition", "shuttle run", run_id, "cancelled"
        )
        held = store.fetch_all(
            conn,
            "SELECT id FROM shuttle_bookings WHERE run_id = ? AND status IN ('booked', 'boarded') "
            "ORDER BY id",
            (run_id,),
        )
        conn.execute(
            "UPDATE shuttle_bookings SET status = 'cancelled' "
            "WHERE run_id = ? AND status IN ('booked', 'boarded')",
            (run_id,),
        )
        for booking in held:
            store.audit(
                conn,
                actor,
                "cancel",
                "shuttle_booking",
                store.as_int(booking["id"]),
                "run cancelled",
            )
        _set_run_status(conn, actor, run_id, "cancelled", "cancel")
    return get_run(conn, run_id)


def book_seats(
    conn: sqlite3.Connection,
    actor: str,
    *,
    run_id: int,
    passenger_name: str,
    seats: int = 1,
    customer_id: int = 0,
) -> dict[str, object]:
    """Book seats on a scheduled run.

    ``customer_id`` 0 is a walk-up passenger with no customer record.
    The whole booking is refused when the remaining seats cannot hold
    it; a partial booking is never silently made instead.
    """
    clean_name = validate.require_text(passenger_name, "passenger_name")
    validate.require_positive(seats, "seats")
    with store.write_transaction(conn):
        run = get_run(conn, run_id)
        store.require_state(run, "scheduled", "shuttle_run_not_bookable", "shuttle run", run_id)
        if customer_id:
            customer = get_customer(conn, customer_id)
            store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        # Re-read the seat count inside the lock: it is the capacity
        # authority, not the figure get_run computed a moment ago.
        held = store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(seats), 0) FROM shuttle_bookings "
            "WHERE run_id = ? AND status IN ('booked', 'boarded')",
            (run_id,),
        )
        capacity = store.as_int(run["capacity"])
        if held + seats > capacity:
            raise ConflictError(
                "shuttle_run_full",
                f"run {run_id} has {capacity - held} seat(s) left, cannot book {seats}",
            )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO shuttle_bookings (run_id, customer_id, passenger_name, "
            "seats, status, created_at) VALUES (?, ?, ?, ?, 'booked', ?)",
            (run_id, customer_id or None, clean_name, seats, store.utc_now()),
        )
        store.audit(
            conn, actor, "book", "shuttle_booking", booking_id, f"run {run_id} seats {seats}"
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT b.*, r.route AS route, r.departs_at AS departs_at, "
    "r.status AS run_status, c.name AS customer_name "
    "FROM shuttle_bookings b "
    "JOIN shuttle_runs r ON r.id = b.run_id "
    "LEFT JOIN customers c ON c.id = b.customer_id"
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        _BOOKING_SELECT + " WHERE b.id = ?",
        booking_id,
        "booking_id",
        "shuttle_booking",
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    run_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        _BOOKING_SELECT + " WHERE (? = 0 OR b.run_id = ?) "
        "AND (? = 0 OR b.customer_id = ?) AND (? = '' OR b.status = ?) "
        "ORDER BY r.departs_at, b.id LIMIT ?",
        (run_id, run_id, customer_id, customer_id, status, status, limit),
    )


def _set_booking_status(
    conn: sqlite3.Connection, actor: str, booking_id: int, status: str, action: str
) -> None:
    # store.set_status's allowlist does not cover this table yet.
    conn.execute("UPDATE shuttle_bookings SET status = ? WHERE id = ?", (status, booking_id))
    store.audit(conn, actor, action, "shuttle_booking", booking_id, status)


def board_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the run departs."""
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "booked",
            "invalid_shuttle_booking_transition",
            "shuttle booking",
            booking_id,
            "boarded",
        )
        if booking["run_status"] != "scheduled":
            raise StateError(
                "shuttle_not_boarding",
                f"run {booking['run_id']} is {booking['run_status']}; boarding is closed",
            )
        _set_booking_status(conn, actor, booking_id, "boarded", "board")
    return get_booking(conn, booking_id)


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booked booking, freeing its seats for resale.

    A boarded passenger is already on the shuttle and cannot cancel.
    """
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "booked",
            "invalid_shuttle_booking_transition",
            "shuttle booking",
            booking_id,
            "cancelled",
        )
        _set_booking_status(conn, actor, booking_id, "cancelled", "cancel")
    return get_booking(conn, booking_id)


def shuttle_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Run and booking counts with seat occupancy.

    Occupancy is held seats over the capacity of runs that were not
    cancelled: a cancelled run offered no seats, so it counts in
    neither the numerator nor the denominator. ``None`` when no run
    has offered capacity yet, never a fabricated zero percent.
    """
    runs_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM shuttle_runs GROUP BY status", RUN_STATUSES
    )
    bookings_by_status = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM shuttle_bookings GROUP BY status",
        BOOKING_STATUSES,
    )
    seats_booked = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(b.seats), 0) FROM shuttle_bookings b "
        "JOIN shuttle_runs r ON r.id = b.run_id "
        "WHERE b.status IN ('booked', 'boarded') AND r.status != 'cancelled'",
    )
    seats_boarded = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(seats), 0) FROM shuttle_bookings WHERE status = 'boarded'",
    )
    capacity_offered = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(capacity), 0) FROM shuttle_runs WHERE status != 'cancelled'",
    )
    # Capacity and held seats are aggregated separately before joining:
    # summing capacity over a bookings join would count a run's seats
    # once per booking on it.
    by_route = store.fetch_all(
        conn,
        "WITH offered AS ("
        "SELECT route, COUNT(*) AS runs, SUM(capacity) AS capacity_offered "
        "FROM shuttle_runs WHERE status != 'cancelled' "
        "GROUP BY route COLLATE NOCASE"
        "), held AS ("
        "SELECT r.route AS route, SUM(b.seats) AS seats_booked "
        "FROM shuttle_bookings b JOIN shuttle_runs r ON r.id = b.run_id "
        "WHERE b.status IN ('booked', 'boarded') AND r.status != 'cancelled' "
        "GROUP BY r.route COLLATE NOCASE"
        ") SELECT o.route AS route, o.runs AS runs, "
        "o.capacity_offered AS capacity_offered, "
        "COALESCE(h.seats_booked, 0) AS seats_booked "
        "FROM offered o LEFT JOIN held h ON h.route = o.route COLLATE NOCASE "
        "ORDER BY o.route COLLATE NOCASE",
    )
    for row in by_route:
        offered = store.as_int(row["capacity_offered"])
        row["occupancy_basis_points"] = (
            store.as_int(row["seats_booked"]) * 10000 // offered if offered else None
        )
    return {
        "runs_by_status": runs_by_status,
        "bookings_by_status": bookings_by_status,
        "seats_booked": seats_booked,
        "seats_boarded": seats_boarded,
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": (
            seats_booked * 10000 // capacity_offered if capacity_offered else None
        ),
        "by_route": by_route,
    }
