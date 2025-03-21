"""Marina courtesy cars: short bookings for berth holders ashore.

A car is ``available``, ``out``, ``maintenance``, or ``retired``;
``out`` is only ever set by checking a booking out and cleared when
it comes back, never by hand. Bookings reserve a half-open window
``[starts_at, ends_at)`` of at most twelve hours; touching windows
on the same car do not clash, and cancelled bookings free theirs.

The driver must present a licence that stays valid through the
return date: the licence number is normalised (upper case, spaces
and hyphens stripped) and its expiry is checked at booking time
and again at check-out, because a licence can lapse in between.
Check-out snapshots the fuel percent and odometer; return records
both again and fixes the charge: started hours (one-hour minimum)
at the snapshotted hourly rate plus ``FUEL_CENTS_PER_PERCENT`` per
percent point burned. Returning fuller earns no credit, and the
odometer may never go backwards. A booking still out an hour past
its window end is overdue; exactly one hour late is not.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta

from moorwise import billing, hire_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

CAR_STATUSES = ("available", "out", "maintenance", "retired")
MANUAL_CAR_STATUSES = ("available", "maintenance", "retired")
BOOKING_STATUSES = ("booked", "out", "returned", "cancelled")
FUEL_CENTS_PER_PERCENT = 60
MIN_FUEL_PERCENT_TO_BOOK = 25
MAX_BOOKING = timedelta(hours=12)
OVERDUE_GRACE = timedelta(hours=1)
_LICENCE = re.compile(r"^[A-Z0-9]{5,20}$")
_PLATE = re.compile(r"^[A-Z0-9]{2,10}$")
_BOOKING_SELECT = (
    "SELECT b.*, c.code AS car_code, c.plate AS car_plate, "
    "cu.name AS customer_name FROM courtesy_bookings b "
    "JOIN courtesy_cars c ON c.id = b.car_id "
    "JOIN customers cu ON cu.id = b.customer_id "
)


def _require_fuel_percent(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ValidationError(
            "invalid_fuel_percent", f"{field} must be a whole percent between 0 and 100"
        )
    return value


def normalise_plate(plate: str) -> str:
    """Upper-case plate with spaces and hyphens stripped, validated."""
    clean = plate.strip().upper().replace(" ", "").replace("-", "")
    if not _PLATE.match(clean):
        raise ValidationError("invalid_plate", f"plate must be 2-10 letters/digits: {plate!r}")
    return clean


def normalise_licence(licence: str) -> str:
    """Upper-case licence number with spaces and hyphens stripped."""
    clean = licence.strip().upper().replace(" ", "").replace("-", "")
    if not _LICENCE.match(clean):
        raise ValidationError(
            "invalid_licence", "licence must be 5-20 letters/digits once normalised"
        )
    return clean


def fuel_charge_cents(fuel_out_percent: int, fuel_in_percent: int) -> int:
    """Fuel burned between check-out and return, at the fixed rate."""
    _require_fuel_percent(fuel_out_percent, "fuel_out_percent")
    _require_fuel_percent(fuel_in_percent, "fuel_in_percent")
    return FUEL_CENTS_PER_PERCENT * max(0, fuel_out_percent - fuel_in_percent)


def create_car(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    plate: str,
    seats: int,
    hourly_cents: int,
    fuel_percent: int = 100,
    odometer_km: int = 0,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_plate = normalise_plate(plate)
    validate.require_positive(seats, "seats")
    validate.require_non_negative(hourly_cents, "hourly_cents")
    _require_fuel_percent(fuel_percent, "fuel_percent")
    validate.require_non_negative(odometer_km, "odometer_km")
    with store.write_transaction(conn):
        if (
            store.fetch_first(conn, "SELECT id FROM courtesy_cars WHERE code = ?", (clean_code,))
            is not None
        ):
            raise ConflictError("duplicate_car_code", f"code {clean_code} already exists")
        if (
            store.fetch_first(conn, "SELECT id FROM courtesy_cars WHERE plate = ?", (clean_plate,))
            is not None
        ):
            raise ConflictError("duplicate_car_plate", f"plate {clean_plate} already exists")
        car_id = store.insert_row(
            conn,
            "INSERT INTO courtesy_cars (code, plate, seats, hourly_cents, fuel_percent, "
            "odometer_km, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_plate,
                seats,
                hourly_cents,
                fuel_percent,
                odometer_km,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "create",
            "courtesy_car",
            car_id,
            f"{clean_code} {clean_plate} {hourly_cents} cents/hour, fuel {fuel_percent}%",
        )
    return get_car(conn, car_id)


def get_car(conn: sqlite3.Connection, car_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM courtesy_cars WHERE id = ?", car_id, "car_id", "courtesy_car"
    )


def list_cars(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", CAR_STATUSES))
    if status:
        return store.fetch_all(
            conn,
            "SELECT * FROM courtesy_cars WHERE status = ? ORDER BY code LIMIT ?",
            (status, limit),
        )
    return store.fetch_all(conn, "SELECT * FROM courtesy_cars ORDER BY code LIMIT ?", (limit,))


def set_car_status(
    conn: sqlite3.Connection, actor: str, car_id: int, status: str
) -> dict[str, object]:
    """Move a car in/out of service by hand; refused while it is out."""
    validate.require_choice(status, "status", MANUAL_CAR_STATUSES)
    with store.write_transaction(conn):
        car = get_car(conn, car_id)
        if car["status"] == "out":
            raise StateError(
                "car_out",
                f"courtesy car {car['code']} is out with a customer; " "return the booking first",
            )
        conn.execute("UPDATE courtesy_cars SET status = ? WHERE id = ?", (status, car_id))
        store.audit(conn, actor, "status", "courtesy_car", car_id, status)
    return get_car(conn, car_id)


def refuel_car(
    conn: sqlite3.Connection, actor: str, car_id: int, fuel_percent: int
) -> dict[str, object]:
    """Record the tank level after refuelling; only ever raises it."""
    _require_fuel_percent(fuel_percent, "fuel_percent")
    with store.write_transaction(conn):
        car = get_car(conn, car_id)
        if car["status"] == "out":
            raise StateError(
                "car_out",
                f"courtesy car {car['code']} is out with a customer; "
                "it cannot be refuelled until it comes back",
            )
        current = store.as_int(car["fuel_percent"])
        if fuel_percent < current:
            raise ValidationError(
                "fuel_level_decrease",
                f"refuelling cannot lower the level from {current}% to {fuel_percent}%",
            )
        conn.execute(
            "UPDATE courtesy_cars SET fuel_percent = ? WHERE id = ?", (fuel_percent, car_id)
        )
        store.audit(
            conn, actor, "refuel", "courtesy_car", car_id, f"fuel {current}% -> {fuel_percent}%"
        )
    return get_car(conn, car_id)


def _require_licence_valid(licence_expires_on: str, ends_at: datetime) -> None:
    expires = validate.parse_date(licence_expires_on, "licence_expires_on")
    if expires < ends_at.date():
        raise ValidationError(
            "licence_expired",
            f"licence expires {expires.isoformat()} before the car is due back "
            f"{ends_at.date().isoformat()}",
        )


def book_car(
    conn: sqlite3.Connection,
    actor: str,
    *,
    car_id: int,
    customer_id: int,
    starts_at: str,
    ends_at: str,
    licence: str,
    licence_expires_on: str,
) -> dict[str, object]:
    """Reserve an available car for a licensed, active customer."""
    start = parse_datetime(starts_at, "starts_at")
    end = parse_datetime(ends_at, "ends_at")
    if end <= start:
        raise ValidationError("invalid_window", "ends_at must be after starts_at")
    if end - start > MAX_BOOKING:
        raise ValidationError("courtesy_booking_too_long", "bookings are at most 12 hours")
    clean_licence = normalise_licence(licence)
    _require_licence_valid(licence_expires_on, end)
    with store.write_transaction(conn):
        car = get_car(conn, car_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(car, "available", "car_not_available", "courtesy car", car["code"])
        clash = store.fetch_first(
            conn,
            "SELECT id FROM courtesy_bookings WHERE car_id = ? "
            "AND status IN ('booked', 'out') AND starts_at < ? AND ? < ends_at LIMIT 1",
            (car_id, ends_at, starts_at),
        )
        if clash is not None:
            raise ConflictError(
                "car_occupied",
                f"courtesy car {car['code']} is already booked over that window",
            )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO courtesy_bookings (car_id, customer_id, starts_at, ends_at, "
            "licence, licence_expires_on, hourly_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', ?)",
            (
                car_id,
                customer_id,
                starts_at,
                ends_at,
                clean_licence,
                licence_expires_on,
                store.as_int(car["hourly_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "courtesy_booking",
            booking_id,
            f"car {car['code']} to customer {customer_id} {starts_at}..{ends_at}",
        )
    return get_booking(conn, booking_id)


def _with_charge(booking: dict[str, object]) -> dict[str, object]:
    if booking["returned_at"] is None:
        booking["fuel_used_percent"] = None
        booking["fuel_charge_cents"] = None
        booking["distance_km"] = None
    else:
        fuel_out = store.as_int(booking["fuel_out_percent"])
        fuel_in = store.as_int(booking["fuel_in_percent"])
        booking["fuel_used_percent"] = max(0, fuel_out - fuel_in)
        booking["fuel_charge_cents"] = fuel_charge_cents(fuel_out, fuel_in)
        booking["distance_km"] = store.as_int(booking["odometer_in_km"]) - store.as_int(
            booking["odometer_out_km"]
        )
    return booking


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    row = store.fetch_by_id(
        conn, _BOOKING_SELECT + "WHERE b.id = ?", booking_id, "booking_id", "courtesy_booking"
    )
    return _with_charge(row)


def list_bookings(
    conn: sqlite3.Connection,
    *,
    car_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    clauses: list[str] = []
    params: list[object] = []
    if car_id:
        clauses.append("b.car_id = ?")
        params.append(car_id)
    if customer_id:
        clauses.append("b.customer_id = ?")
        params.append(customer_id)
    if status:
        clauses.append("b.status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    rows = store.fetch_all(
        conn,
        _BOOKING_SELECT + where + "ORDER BY b.starts_at, b.id LIMIT ?",
        (*params, limit),
    )
    return [_with_charge(row) for row in rows]


def check_out(
    conn: sqlite3.Connection, actor: str, booking_id: int, *, at: str = ""
) -> dict[str, object]:
    """Hand the car over, re-checking licence and fuel at the desk."""
    moment = hire_common.moment(at, "at")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "booked", "invalid_booking_transition", "courtesy booking", booking_id, "out"
        )
        _require_licence_valid(
            str(booking["licence_expires_on"]),
            parse_datetime(str(booking["ends_at"]), "ends_at"),
        )
        car = get_car(conn, store.as_int(booking["car_id"]))
        store.require_state(car, "available", "car_not_available", "courtesy car", car["code"])
        fuel_out = store.as_int(car["fuel_percent"])
        if fuel_out < MIN_FUEL_PERCENT_TO_BOOK:
            raise StateError(
                "car_fuel_too_low",
                f"courtesy car {car['code']} has {fuel_out}% fuel; "
                f"at least {MIN_FUEL_PERCENT_TO_BOOK}% is required to check out",
            )
        stamp = hire_common.stamp(moment)
        conn.execute(
            "UPDATE courtesy_bookings SET status = 'out', checked_out_at = ?, "
            "fuel_out_percent = ?, odometer_out_km = ? WHERE id = ?",
            (stamp, fuel_out, store.as_int(car["odometer_km"]), booking_id),
        )
        conn.execute(
            "UPDATE courtesy_cars SET status = 'out' WHERE id = ?",
            (store.as_int(booking["car_id"]),),
        )
        store.audit(
            conn,
            actor,
            "check_out",
            "courtesy_booking",
            booking_id,
            f"car {booking['car_code']} out at {stamp}, fuel {fuel_out}%",
        )
    return get_booking(conn, booking_id)


def return_car(
    conn: sqlite3.Connection,
    actor: str,
    booking_id: int,
    *,
    fuel_in_percent: int,
    odometer_km: int,
    at: str = "",
) -> dict[str, object]:
    """Take the car back and fix its time-plus-fuel charge."""
    _require_fuel_percent(fuel_in_percent, "fuel_in_percent")
    validate.require_non_negative(odometer_km, "odometer_km")
    moment = hire_common.moment(at, "at")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "out",
            "invalid_booking_transition",
            "courtesy booking",
            booking_id,
            "returned",
        )
        odometer_out = store.as_int(booking["odometer_out_km"])
        if odometer_km < odometer_out:
            raise ValidationError(
                "odometer_backwards",
                f"odometer cannot go from {odometer_out} km back to {odometer_km} km",
            )
        start = parse_datetime(str(booking["starts_at"]), "starts_at")
        minutes = int((moment - start).total_seconds() // 60)
        if minutes < 0:
            raise ValidationError("invalid_window", "return is before the booking starts")
        hours = hire_common.billed_hours(minutes, validate_minutes=False)
        fuel_out = store.as_int(booking["fuel_out_percent"])
        charge = hours * store.as_int(booking["hourly_cents"]) + fuel_charge_cents(
            fuel_out, fuel_in_percent
        )
        stamp = hire_common.stamp(moment)
        conn.execute(
            "UPDATE courtesy_bookings SET status = 'returned', returned_at = ?, "
            "fuel_in_percent = ?, odometer_in_km = ?, charge_cents = ? WHERE id = ?",
            (stamp, fuel_in_percent, odometer_km, charge, booking_id),
        )
        conn.execute(
            "UPDATE courtesy_cars SET status = 'available', fuel_percent = ?, "
            "odometer_km = ? WHERE id = ?",
            (fuel_in_percent, odometer_km, store.as_int(booking["car_id"])),
        )
        store.audit(
            conn,
            actor,
            "return",
            "courtesy_booking",
            booking_id,
            f"car {booking['car_code']} back at {stamp}; {hours} billed hours, "
            f"fuel {fuel_out}% -> {fuel_in_percent}%, charge {charge} cents",
        )
    return get_booking(conn, booking_id)


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booking that has not been checked out yet."""
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "booked",
            "invalid_booking_transition",
            "courtesy booking",
            booking_id,
            "cancelled",
        )
        conn.execute(
            "UPDATE courtesy_bookings SET status = 'cancelled' WHERE id = ?", (booking_id,)
        )
        store.audit(
            conn, actor, "cancel", "courtesy_booking", booking_id, f"car {booking['car_code']}"
        )
    return get_booking(conn, booking_id)


def invoice_booking(
    conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for the fixed charge of a returned booking, once."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "returned", "courtesy_booking_not_returned", "courtesy booking", booking_id
        )
        store.require_not_invoiced(
            booking, "courtesy_booking_already_invoiced", "courtesy booking", booking_id
        )
        charge = store.as_int(booking["charge_cents"])
        if charge <= 0:
            raise ValidationError(
                "nothing_to_invoice", f"courtesy booking {booking_id} has no charge"
            )
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Courtesy car {booking['car_code']} "
                    f"{booking['starts_at']}..{booking['returned_at']}",
                    1,
                    charge,
                )
            ],
        )
        conn.execute(
            "UPDATE courtesy_bookings SET invoiced_invoice_id = ? WHERE id = ?",
            (store.as_int(invoice["id"]), booking_id),
        )
        store.audit(
            conn,
            actor,
            "invoice",
            "courtesy_booking",
            booking_id,
            f"invoice {invoice['id']} {charge} cents",
        )
    return invoice
