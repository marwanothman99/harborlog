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

from moorwise import booking_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError

RUN_STATUSES = booking_common.DEPARTURE_STATUSES
BOOKING_STATUSES = booking_common.TICKET_STATUSES
_DATETIME_FORMAT = booking_common.DATETIME_FORMAT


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
    "SELECT r.*, " + booking_common.seat_subqueries("shuttle_bookings", "r") + "FROM shuttle_runs r"
)


def get_run(conn: sqlite3.Connection, run_id: int) -> dict[str, object]:
    run = store.fetch_by_id(conn, _RUN_SELECT + " WHERE r.id = ?", run_id, "run_id", "shuttle_run")
    return booking_common.with_seats_available(run, "seats_booked", occupancy=True)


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
    return [
        booking_common.with_seats_available(run, "seats_booked", occupancy=True) for run in runs
    ]


def depart_run(conn: sqlite3.Connection, actor: str, run_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_run,
        table="shuttle_runs",
        record_id=run_id,
        allowed="scheduled",
        target="departed",
        action="depart",
        code="invalid_shuttle_run_transition",
        label="shuttle run",
    )


def complete_run(conn: sqlite3.Connection, actor: str, run_id: int) -> dict[str, object]:
    return booking_common.transition_departure(
        conn,
        actor,
        get=get_run,
        table="shuttle_runs",
        record_id=run_id,
        allowed="departed",
        target="completed",
        action="complete",
        code="invalid_shuttle_run_transition",
        label="shuttle run",
    )


def cancel_run(conn: sqlite3.Connection, actor: str, run_id: int) -> dict[str, object]:
    """Cancel a scheduled run and every booking still holding seats."""
    return booking_common.cancel_departure(
        conn,
        actor,
        get=get_run,
        table="shuttle_runs",
        booking_table="shuttle_bookings",
        record_id=run_id,
        code="invalid_shuttle_run_transition",
        label="shuttle run",
        booking_detail="run cancelled",
    )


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
        booking_common.check_bookable(
            conn,
            run,
            booking_table="shuttle_bookings",
            parent_id=run_id,
            seats=seats,
            customer_id=customer_id,
            not_bookable_code="shuttle_run_not_bookable",
            label="shuttle run",
            full_code="shuttle_run_full",
            full_message=f"run {run_id} has {{remaining}} seat(s) left, cannot book {{seats}}",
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


def board_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Board a booked passenger; boarding closes once the run departs."""
    return booking_common.board_booking(
        conn,
        actor,
        get=get_booking,
        table="shuttle_bookings",
        booking_id=booking_id,
        code="invalid_shuttle_booking_transition",
        label="shuttle booking",
        parent_status_key="run_status",
        parent_id_key="run_id",
        not_boarding_code="shuttle_not_boarding",
        not_boarding_message="run {parent_id} is {parent_status}; boarding is closed",
    )


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booked booking, freeing its seats for resale.

    A boarded passenger is already on the shuttle and cannot cancel.
    """
    return booking_common.cancel_booking(
        conn,
        actor,
        get=get_booking,
        table="shuttle_bookings",
        booking_id=booking_id,
        code="invalid_shuttle_booking_transition",
        label="shuttle booking",
    )


def shuttle_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Run and booking counts with seat occupancy.

    Occupancy is held seats over the capacity of runs that were not
    cancelled: a cancelled run offered no seats, so it counts in
    neither the numerator nor the denominator. ``None`` when no run
    has offered capacity yet, never a fabricated zero percent.
    """
    runs_by_status = booking_common.status_counts(conn, "shuttle_runs", RUN_STATUSES)
    bookings_by_status = booking_common.status_counts(conn, "shuttle_bookings", BOOKING_STATUSES)
    seats_booked = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(b.seats), 0) FROM shuttle_bookings b "
        "JOIN shuttle_runs r ON r.id = b.run_id "
        "WHERE b.status IN ('booked', 'boarded') AND r.status != 'cancelled'",
    )
    seats_boarded = booking_common.boarded_seats(conn, "shuttle_bookings")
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
        row["occupancy_basis_points"] = booking_common.occupancy_basis_points(
            store.as_int(row["seats_booked"]), offered
        )
    return {
        "runs_by_status": runs_by_status,
        "bookings_by_status": bookings_by_status,
        "seats_booked": seats_booked,
        "seats_boarded": seats_boarded,
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": booking_common.occupancy_basis_points(
            seats_booked, capacity_offered
        ),
        "by_route": by_route,
    }
