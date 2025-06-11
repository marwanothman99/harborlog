"""Cinema invoicing and reporting: ticket revenue and occupancy."""

from __future__ import annotations

import sqlite3

from moorwise import billing, booking_common, store, validate
from moorwise.cinema import (
    BOOKING_STATUSES,
    ROOM_FORMATS,
    ROOM_STATUSES,
    SCREENING_STATUSES,
    get_booking,
)
from moorwise.errors import StateError


def invoice_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, *, due_date: str
) -> dict[str, object]:
    """Invoice one named booking once at its snapshotted ticket total."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] == "cancelled":
            raise StateError(
                "cinema_booking_cancelled", f"cinema booking {booking_id} is cancelled"
            )
        store.require_not_invoiced(
            booking, "cinema_booking_already_invoiced", "cinema booking", booking_id
        )
        if booking["customer_id"] is None:
            raise StateError(
                "cinema_booking_has_no_customer",
                f"cinema booking {booking_id} is a walk-up with no customer to invoice",
            )
        if store.as_int(booking["fare_cents"]) == 0:
            raise StateError("no_cinema_fare", f"cinema booking {booking_id} has a zero fare")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Cinema {booking['film_title']} {booking['starts_at']}",
                    store.as_int(booking["seats"]),
                    store.as_int(booking["ticket_cents"]),
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute(
            "UPDATE cinema_bookings SET invoice_id = ? WHERE id = ?", (invoice_id, booking_id)
        )
        store.audit(conn, actor, "invoice", "cinema_booking", booking_id, f"invoice {invoice_id}")
    return get_booking(conn, booking_id)


def cinema_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Room, screening and booking counts with occupancy and ticket revenue.

    Occupancy is held seats over the capacity of screenings that were
    not cancelled; ``None`` when no screening has offered capacity yet.
    """
    totals = store.fetch_all(
        conn,
        "SELECT COALESCE(SUM(seats), 0) AS seats_booked, "
        "COALESCE(SUM(accessible_seats), 0) AS accessible_booked, "
        "COALESCE(SUM(fare_cents), 0) AS revenue_cents "
        "FROM cinema_bookings WHERE status IN ('booked', 'admitted')",
    )[0]
    capacity_offered = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(capacity), 0) FROM cinema_screenings WHERE status != 'cancelled'",
    )
    return {
        "rooms_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM cinema_rooms GROUP BY status", ROOM_STATUSES
        ),
        "rooms_by_format": store.grouped_counts(
            conn, "SELECT format, COUNT(*) FROM cinema_rooms GROUP BY format", ROOM_FORMATS
        ),
        "screenings_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM cinema_screenings GROUP BY status",
            SCREENING_STATUSES,
        ),
        "bookings_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM cinema_bookings GROUP BY status", BOOKING_STATUSES
        ),
        "seats_booked": store.as_int(totals["seats_booked"]),
        "accessible_seats_booked": store.as_int(totals["accessible_booked"]),
        "seats_admitted": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(seats), 0) FROM cinema_bookings WHERE status = 'admitted'",
        ),
        "capacity_offered": capacity_offered,
        "occupancy_basis_points": booking_common.occupancy_basis_points(
            store.as_int(totals["seats_booked"]), capacity_offered
        ),
        "revenue_cents": store.as_int(totals["revenue_cents"]),
        "invoiced_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(fare_cents), 0) FROM cinema_bookings "
            "WHERE invoice_id IS NOT NULL",
        ),
    }
