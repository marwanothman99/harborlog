"""Outboard motor registry: motors registered by serial number.

A motor is registered once, by its normalised serial number, to the
customer who owns it; service jobs in :mod:`moorwise.outboards` are
then booked against that registration, so billing always follows the
recorded owner. A motor with an open bench job cannot be retired.
"""

from __future__ import annotations

import re
import sqlite3

from moorwise import jobs_common, store, validate
from moorwise.errors import ConflictError, StateError, ValidationError

FUEL_TYPES = ("petrol_two_stroke", "petrol_four_stroke", "diesel", "electric")
MOTOR_STATUSES = ("active", "retired")
_SERIAL = re.compile(r"^[A-Z0-9]{4,32}$")
_MOTOR_SELECT = (
    "SELECT m.*, c.name AS customer_name, "
    "(SELECT COUNT(*) FROM outboard_jobs j WHERE j.motor_id = m.id "
    "AND j.status IN ('scheduled', 'received', 'in_progress', 'ready')) "
    "AS open_jobs "
    "FROM outboard_motors m JOIN customers c ON c.id = m.customer_id"
)


def _require_range(value: int, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValidationError(
            "out_of_range", f"{field} must be an integer between {low} and {high}"
        )
    return value


def _normalise_serial(serial_number: str) -> str:
    serial = re.sub(r"[\s-]", "", validate.require_text(serial_number, "serial_number")).upper()
    if not _SERIAL.match(serial):
        raise ValidationError(
            "invalid_serial_number",
            "serial_number must be 4-32 letters or digits, ignoring spaces and hyphens",
        )
    return serial


def register_motor(
    conn: sqlite3.Connection,
    actor: str,
    *,
    customer_id: int,
    serial_number: str,
    make: str,
    model: str,
    model_year: int,
    horsepower_x10: int,
    shaft_length_cm: int,
    fuel_type: str,
) -> dict[str, object]:
    """Register a customer's outboard motor by unique serial number."""
    serial = _normalise_serial(serial_number)
    make = validate.require_text(make, "make", max_length=80)
    model = validate.require_text(model, "model", max_length=80)
    _require_range(model_year, "model_year", 1950, 2100)
    _require_range(horsepower_x10, "horsepower_x10", 1, 5000)
    _require_range(shaft_length_cm, "shaft_length_cm", 25, 100)
    validate.require_choice(fuel_type, "fuel_type", FUEL_TYPES)
    with store.write_transaction(conn):
        jobs_common.require_active_customer(conn, customer_id)
        clash = store.fetch_first(
            conn, "SELECT id FROM outboard_motors WHERE serial_number = ?", (serial,)
        )
        if clash is not None:
            raise ConflictError(
                "outboard_serial_exists",
                f"outboard serial {serial} is already registered as motor {clash[0]}",
            )
        motor_id = store.insert_row(
            conn,
            "INSERT INTO outboard_motors (customer_id, serial_number, make, model, "
            "model_year, horsepower_x10, shaft_length_cm, fuel_type, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                customer_id,
                serial,
                make,
                model,
                model_year,
                horsepower_x10,
                shaft_length_cm,
                fuel_type,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "register",
            "outboard_motor",
            motor_id,
            f"{make} {model} {serial}",
        )
    return get_motor(conn, motor_id)


def get_motor(conn: sqlite3.Connection, motor_id: int) -> dict[str, object]:
    return jobs_common.get_record(
        conn, _MOTOR_SELECT, motor_id, "motor_id", "outboard_motor", alias="m"
    )


def list_motors(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    fuel_type: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (fuel_type, "fuel_type", FUEL_TYPES),
        (status, "status", MOTOR_STATUSES),
    )
    if isinstance(customer_id, bool) or customer_id < 0:
        raise ValidationError("negative_value", "customer_id must not be negative")
    return jobs_common.list_filtered(
        conn,
        _MOTOR_SELECT,
        [
            ("m.customer_id", customer_id),
            ("m.fuel_type", fuel_type),
            ("m.status", status),
        ],
        "m.serial_number, m.id",
        limit,
    )


def set_motor_status(
    conn: sqlite3.Connection, actor: str, motor_id: int, status: str
) -> dict[str, object]:
    """Retire or reactivate a motor; an open job blocks retirement."""
    validate.require_choice(status, "status", MOTOR_STATUSES)
    with store.write_transaction(conn):
        motor = get_motor(conn, motor_id)
        if motor["status"] == status:
            raise StateError(
                "outboard_motor_status_unchanged",
                f"outboard motor {motor_id} is already {status}",
            )
        if status == "retired" and store.as_int(motor["open_jobs"]) > 0:
            raise StateError(
                "outboard_motor_has_open_job",
                f"outboard motor {motor_id} has an open service job",
            )
        conn.execute("UPDATE outboard_motors SET status = ? WHERE id = ?", (status, motor_id))
        store.audit(conn, actor, "status", "outboard_motor", motor_id, status)
    return get_motor(conn, motor_id)
