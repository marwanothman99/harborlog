"""Marina barbecue and picnic area bookings.

An area is booked for a half-open window ``[starts_at, ends_at)``, so a
party ending at 18:00 and another starting at 18:00 do not clash. The
hourly rate and the refundable deposit are snapshotted at booking time;
the deposit is held outside the invoice and settled explicitly, either
returned or forfeited, never silently netted against the bill.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import booking_common, store, validate
from moorwise.billing import create_invoice
from moorwise.crew import parse_datetime
from moorwise.registry import get_customer

AREA_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "cancelled", "completed")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")
MAX_BOOKING = timedelta(hours=8)


def create_area(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    capacity: int,
    grills: int,
    hourly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(grills, "grills")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    with store.write_transaction(conn):
        store.require_unique(conn, "picnic_areas", "code", clean_code, "duplicate_picnic_code")
        area_id = store.insert_row(
            conn,
            "INSERT INTO picnic_areas (code, name, capacity, grills, hourly_cents, "
            "deposit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_name,
                capacity,
                grills,
                hourly_cents,
                deposit_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "picnic_area", area_id, clean_code)
    return get_area(conn, area_id)


def get_area(conn: sqlite3.Connection, area_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM picnic_areas WHERE id = ?", area_id, "area_id", "picnic_area"
    )


def list_areas(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", AREA_STATUSES))
    query = "SELECT * FROM picnic_areas WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?"
    return store.fetch_all(conn, query, (status, status, limit))


def set_area_status(
    conn: sqlite3.Connection,
    actor: str,
    area_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", AREA_STATUSES)
    with store.write_transaction(conn):
        get_area(conn, area_id)
        if status != "available":
            booking_common.require_no_future_bookings(
                conn,
                table="picnic_bookings",
                parent_key="area_id",
                parent_id=area_id,
                now=now,
                code="picnic_area_has_future_bookings",
                message=f"picnic area {area_id} has {{count}} current/future booking(s)",
            )
        store.set_status(conn, actor, "picnic_areas", area_id, status)
    return get_area(conn, area_id)


def book_area(
    conn: sqlite3.Connection,
    actor: str,
    *,
    area_id: int,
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
        interval_code="invalid_picnic_interval",
        interval_message="ends_at must be after starts_at",
        too_long_code="picnic_booking_too_long",
        too_long_message="picnic bookings are at most 8 hours",
    )
    with store.write_transaction(conn):
        area = get_area(conn, area_id)
        customer = get_customer(conn, customer_id)
        store.require_state(
            area, "available", "picnic_area_not_available", "picnic area", area["code"]
        )
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        booking_common.require_guests_fit(
            guests,
            area["capacity"],
            f"{guests} guests exceed picnic area capacity {area['capacity']}",
        )
        booking_common.require_window_free(
            conn,
            table="picnic_bookings",
            parent_key="area_id",
            parent_id=area_id,
            starts_at=starts_at,
            ends_at=ends_at,
            code="picnic_area_occupied",
            message=f"picnic area {area['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO picnic_bookings (area_id, customer_id, starts_at, ends_at, "
            "guests, hourly_cents, deposit_cents, deposit_status, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'held', 'booked', ?)",
            (
                area_id,
                customer_id,
                starts_at,
                ends_at,
                guests,
                store.as_int(area["hourly_cents"]),
                store.as_int(area["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "book", "picnic_booking", booking_id, str(area["code"]))
    return get_booking(conn, booking_id)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT b.*, a.code AS area_code, c.name AS customer_name "
        "FROM picnic_bookings b JOIN picnic_areas a ON a.id = b.area_id "
        "JOIN customers c ON c.id = b.customer_id WHERE b.id = ?",
        booking_id,
        "booking_id",
        "picnic_booking",
    )


def list_bookings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT b.*, a.code AS area_code, c.name AS customer_name "
        "FROM picnic_bookings b JOIN picnic_areas a ON a.id = b.area_id "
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
            current, "booked", "invalid_picnic_transition", "picnic booking", booking_id, target
        )
        store.set_status(
            conn, actor, "picnic_bookings", booking_id, target, action=target, detail=""
        )
    return get_booking(conn, booking_id)


def settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
) -> dict[str, object]:
    """Return or forfeit a held deposit once the booking is finished.

    A cancelled booking's deposit can only be returned; forfeiting is
    for damage or mess left by a party that actually used the area.
    """
    validate.require_choice(outcome, "deposit_status", ("returned", "forfeited"))
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            ("cancelled", "completed"),
            "picnic_booking_not_finished",
            "picnic booking",
            booking_id,
        )
        if booking["deposit_status"] != "held":
            store.require_state(
                {"status": booking["deposit_status"]},
                "held",
                "picnic_deposit_already_settled",
                "picnic deposit",
                booking_id,
            )
        if outcome == "forfeited" and booking["status"] == "cancelled":
            store.require_state(
                booking,
                "completed",
                "picnic_deposit_forfeit_needs_completed",
                "picnic booking",
                booking_id,
            )
        conn.execute(
            "UPDATE picnic_bookings SET deposit_status = ? WHERE id = ?",
            (outcome, booking_id),
        )
        store.audit(
            conn,
            actor,
            "deposit_" + outcome,
            "picnic_booking",
            booking_id,
            str(store.as_int(booking["deposit_cents"])),
        )
    return get_booking(conn, booking_id)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice per started hour at the snapshotted rate, once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "completed", "picnic_booking_not_completed", "picnic booking", booking_id
        )
        store.require_not_invoiced(
            booking, "picnic_booking_already_invoiced", "picnic booking", booking_id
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
                    f"Picnic area {booking['area_code']} "
                    f"{booking['starts_at']}..{booking['ends_at']}",
                    booking_common.billable_hours(start, end),
                    store.as_int(booking["hourly_cents"]),
                )
            ],
        )
        store.mark_invoiced(conn, actor, "picnic_bookings", booking_id, store.as_int(invoice["id"]))
    return invoice


def picnic_report(conn: sqlite3.Connection) -> dict[str, object]:
    counts = booking_common.status_counts(conn, "picnic_bookings", BOOKING_STATUSES)
    deposits = store.fetch_first(
        conn,
        "SELECT COALESCE(SUM(CASE WHEN deposit_status = 'held' THEN deposit_cents END), 0) "
        "AS held, COALESCE(SUM(CASE WHEN deposit_status = 'forfeited' "
        "THEN deposit_cents END), 0) AS forfeited FROM picnic_bookings",
    )
    revenue_rows = booking_common.monthly_revenue(conn, "picnic_bookings", coalesce=False)
    return {
        "areas": store.fetch_count(conn, "SELECT COUNT(*) FROM picnic_areas"),
        "booked": counts["booked"],
        "completed": counts["completed"],
        "cancelled": counts["cancelled"],
        "deposits_held_cents": store.as_int(deposits["held"]) if deposits else 0,
        "deposits_forfeited_cents": store.as_int(deposits["forfeited"]) if deposits else 0,
        "revenue_by_month": [
            {"month": str(row["month"]), "revenue_cents": store.as_int(row["revenue_cents"] or 0)}
            for row in revenue_rows
        ],
    }
