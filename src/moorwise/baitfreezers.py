"""Bait freezer lockers rented by the month, with temperature readings.

A locker is a coded freezer compartment with a weight capacity and a
setpoint in tenths of a degree Celsius. A rental snapshots the monthly
rate and deposit at signing, declares the bait weight it will hold
(refused whole over capacity, never clamped), and bills by whole
calendar months like the other storage resources. The deposit is held
outside the invoice and settled explicitly once the rental ends.

Staff record temperature readings against a locker; a reading more
than five degrees above the setpoint is an excursion, flagged at
record time so a later setpoint change never rewrites history.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import storage_catalog, storage_common, storage_reports, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_customer

LOCKER_STATUSES = ("available", "maintenance", "closed")
RENTAL_STATUSES = ("active", "ended", "cancelled")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")
# Setpoints are tenths of a degree: -30.0C to -5.0C keeps bait frozen
# without pretending a locker is a blast freezer or a fridge.
MIN_SETPOINT_X10 = -300
MAX_SETPOINT_X10 = -50
# A reading this far above the setpoint (5.0C) is an excursion.
EXCURSION_MARGIN_X10 = 50
MAX_CAPACITY_KG = 500


def _decorate(locker: dict[str, object]) -> dict[str, object]:
    locker["alarm_threshold_c_x10"] = store.as_int(locker["setpoint_c_x10"]) + EXCURSION_MARGIN_X10
    return locker


def create_locker(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    location: str,
    capacity_kg: int,
    setpoint_c_x10: int,
    monthly_cents: int,
    deposit_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_location = validate.require_text(location, "location", max_length=64)
    validate.require_int_range(
        capacity_kg,
        1,
        MAX_CAPACITY_KG,
        "invalid_freezer_capacity_kg",
        "capacity_kg must be a whole number of kilograms",
        f"capacity_kg must be between 1 and {MAX_CAPACITY_KG}",
    )
    validate.require_int_range(
        setpoint_c_x10,
        MIN_SETPOINT_X10,
        MAX_SETPOINT_X10,
        "invalid_freezer_setpoint",
        "setpoint_c_x10 must be a whole number of tenths of a degree",
        f"setpoint_c_x10 must be between {MIN_SETPOINT_X10} and {MAX_SETPOINT_X10}",
    )
    validate.require_non_negative(monthly_cents, "monthly_cents")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    return _decorate(
        storage_catalog.create_resource(
            conn,
            actor,
            storage_common.BAIT_FREEZERS,
            clean_code,
            "duplicate_bait_freezer_code",
            (
                "code",
                "location",
                "capacity_kg",
                "setpoint_c_x10",
                "monthly_cents",
                "deposit_cents",
            ),
            (
                clean_code,
                clean_location,
                capacity_kg,
                setpoint_c_x10,
                monthly_cents,
                deposit_cents,
            ),
            get_locker,
        )
    )


def get_locker(conn: sqlite3.Connection, locker_id: int) -> dict[str, object]:
    return _decorate(storage_catalog.get_resource(conn, storage_common.BAIT_FREEZERS, locker_id))


def list_lockers(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", LOCKER_STATUSES))
    rows = storage_catalog.list_resources(
        conn, storage_common.BAIT_FREEZERS, limit, [("status", status, "")]
    )
    return [_decorate(row) for row in rows]


def set_locker_status(
    conn: sqlite3.Connection,
    actor: str,
    locker_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return _decorate(
        storage_catalog.set_resource_status(
            conn, actor, storage_common.BAIT_FREEZERS, locker_id, status, get_locker, today
        )
    )


def rent_locker(
    conn: sqlite3.Connection,
    actor: str,
    *,
    locker_id: int,
    customer_id: int,
    contents: str,
    declared_kg: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    clean_contents = validate.require_text(contents, "contents", max_length=120)
    validate.require_positive(declared_kg, "declared_kg")
    start, end = storage_common.parse_window(starts_on, ends_on)
    with store.write_transaction(conn):
        locker = get_locker(conn, locker_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(
            locker, "available", "bait_freezer_not_available", "bait freezer locker", locker["code"]
        )
        if declared_kg > store.as_int(locker["capacity_kg"]):
            raise ValidationError(
                "bait_exceeds_capacity",
                f"declared {declared_kg} kg exceeds locker {locker['code']} "
                f"capacity {locker['capacity_kg']} kg",
            )
        storage_common.require_window_free(
            conn,
            storage_common.BAIT_FREEZERS,
            locker_id,
            start,
            end,
            "bait_freezer_occupied",
            f"bait freezer locker {locker['code']} is already rented in that window",
        )
        rental_id = store.insert_row(
            conn,
            "INSERT INTO bait_freezer_rentals (locker_id, customer_id, contents, "
            "declared_kg, starts_on, ends_on, status, monthly_cents, deposit_cents, "
            "deposit_status, invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, 'held', 0, ?)",
            (
                locker_id,
                customer_id,
                clean_contents,
                declared_kg,
                start.isoformat(),
                end.isoformat(),
                store.as_int(locker["monthly_cents"]),
                store.as_int(locker["deposit_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "rent",
            "bait_freezer_rental",
            rental_id,
            f"locker {locker['code']} {starts_on}..{ends_on}",
        )
    return get_rental(conn, rental_id)


_RENTAL_SELECT = (
    "SELECT r.*, l.code AS locker_code, c.name AS customer_name "
    "FROM bait_freezer_rentals r "
    "JOIN bait_freezer_lockers l ON l.id = r.locker_id "
    "JOIN customers c ON c.id = r.customer_id "
)


def get_rental(conn: sqlite3.Connection, rental_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(
        conn, _RENTAL_SELECT, "r", rental_id, "rental_id", "bait_freezer_rental"
    )


def list_rentals(
    conn: sqlite3.Connection,
    *,
    locker_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", RENTAL_STATUSES))
    return storage_catalog.list_bookings(
        conn,
        _RENTAL_SELECT,
        [("r.locker_id", locker_id), ("r.customer_id", customer_id), ("r.status", status)],
        "r.starts_on, r.id",
        limit,
    )


def _transition_rental(
    conn: sqlite3.Connection, actor: str, rental_id: int, target: str
) -> dict[str, object]:
    return storage_common.transition(
        conn,
        actor,
        "bait_freezer_rentals",
        rental_id,
        target,
        get_rental,
        ("active",),
        "invalid_bait_freezer_rental_transition",
        "bait freezer rental",
    )


def end_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _transition_rental(conn, actor, rental_id, "ended")


def cancel_rental(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _transition_rental(conn, actor, rental_id, "cancelled")


def _settle_deposit(
    conn: sqlite3.Connection, actor: str, rental_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        rental = get_rental(conn, rental_id)
        if rental["deposit_status"] != "held":
            raise StateError(
                "bait_freezer_deposit_settled",
                f"bait freezer rental {rental_id} deposit is already "
                f"{rental['deposit_status']}",
            )
        if target == "forfeited" and rental["status"] != "ended":
            raise StateError(
                "bait_freezer_deposit_not_forfeitable",
                f"bait freezer rental {rental_id} is {rental['status']}; "
                "only an ended rental can forfeit its deposit",
            )
        if target == "returned" and rental["status"] == "active":
            raise StateError(
                "bait_freezer_deposit_not_returnable",
                f"bait freezer rental {rental_id} is still active; "
                "end or cancel it before returning the deposit",
            )
        conn.execute(
            "UPDATE bait_freezer_rentals SET deposit_status = ? WHERE id = ?",
            (target, rental_id),
        )
        store.audit(
            conn,
            actor,
            f"deposit_{target}",
            "bait_freezer_rental",
            rental_id,
            f"{rental['deposit_cents']} cents",
        )
    return get_rental(conn, rental_id)


def return_deposit(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _settle_deposit(conn, actor, rental_id, "returned")


def forfeit_deposit(conn: sqlite3.Connection, actor: str, rental_id: int) -> dict[str, object]:
    return _settle_deposit(conn, actor, rental_id, "forfeited")


def invoice_rental_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    rental_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months not yet billed on a rental."""
    validate.require_positive(months, "months")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        rental = get_rental(conn, rental_id)
        store.require_state(
            rental, ("active", "ended"), "bait_freezer_rental_cancelled", "rental", rental_id
        )
        if store.as_int(rental["monthly_cents"]) == 0:
            raise StateError(
                "no_bait_freezer_charge",
                f"bait freezer rental {rental_id} has a zero monthly rate; nothing to invoice",
            )
        return storage_common.invoice_months(
            conn,
            actor,
            storage_common.BAIT_FREEZER_RENTAL_BILLING,
            rental,
            rental_id,
            months,
            due_date,
            store.as_int(rental["customer_id"]),
            lambda period_start, period_end: [
                (
                    f"bait freezer locker {rental['locker_code']} rental "
                    f"{period_start.isoformat()}..{period_end.isoformat()}",
                    months,
                    store.as_int(rental["monthly_cents"]),
                )
            ],
        )


_READING_SELECT = (
    "SELECT t.*, l.code AS locker_code FROM bait_freezer_readings t "
    "JOIN bait_freezer_lockers l ON l.id = t.locker_id "
)


def record_reading(
    conn: sqlite3.Connection,
    actor: str,
    *,
    locker_id: int,
    recorded_at: str,
    temperature_c_x10: int,
) -> dict[str, object]:
    """Record one temperature reading; excursions are flagged, not refused.

    A warm reading is exactly the evidence the marina needs, so it is
    stored and marked rather than rejected at entry.
    """
    recorded = parse_datetime(recorded_at, "recorded_at")
    validate.require_int_range(
        temperature_c_x10,
        -400,
        100,
        "invalid_freezer_temperature",
        "temperature_c_x10 must be a whole number of tenths of a degree",
        "temperature_c_x10 must be between -400 and 100",
    )
    with store.write_transaction(conn):
        locker = get_locker(conn, locker_id)
        store.require_no_clash(
            conn,
            "SELECT id FROM bait_freezer_readings " "WHERE locker_id = ? AND recorded_at = ?",
            (locker_id, recorded.strftime("%Y-%m-%dT%H:%M")),
            "duplicate_freezer_reading",
            f"locker {locker['code']} already has a reading at {recorded_at}",
        )
        threshold = store.as_int(locker["alarm_threshold_c_x10"])
        excursion = 1 if temperature_c_x10 > threshold else 0
        reading_id = store.insert_row(
            conn,
            "INSERT INTO bait_freezer_readings (locker_id, recorded_at, "
            "temperature_c_x10, excursion, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                locker_id,
                recorded.strftime("%Y-%m-%dT%H:%M"),
                temperature_c_x10,
                excursion,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "record_reading",
            "bait_freezer_locker",
            locker_id,
            f"{temperature_c_x10} tenths C at {recorded_at}" + (" excursion" if excursion else ""),
        )
    return store.fetch_by_id(
        conn, _READING_SELECT + "WHERE t.id = ?", reading_id, "reading_id", "bait_freezer_reading"
    )


def list_readings(
    conn: sqlite3.Connection,
    *,
    locker_id: int = 0,
    excursions_only: bool = False,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    return storage_catalog.list_bookings(
        conn,
        _READING_SELECT,
        [("t.locker_id", locker_id), ("t.excursion", 1 if excursions_only else 0)],
        "t.recorded_at, t.id",
        limit,
    )


def bait_freezers_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Occupancy and recurring revenue today, deposits, and excursions."""
    occupancy = storage_reports.occupancy(conn, storage_common.BAIT_FREEZERS, today)[0]
    rentals, mrr = storage_reports.recurring_revenue(conn, storage_common.BAIT_FREEZERS, today)
    deposits = {
        status: store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(deposit_cents), 0) FROM bait_freezer_rentals "
            "WHERE deposit_status = ?",
            (status,),
        )
        for status in DEPOSIT_STATUSES
    }
    readings = store.fetch_count(conn, "SELECT COUNT(*) FROM bait_freezer_readings", ())
    excursions = store.fetch_count(
        conn, "SELECT COUNT(*) FROM bait_freezer_readings WHERE excursion = 1", ()
    )
    # A locker is currently in excursion when its latest reading is one.
    in_excursion = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM bait_freezer_lockers l WHERE EXISTS ("
        "  SELECT 1 FROM bait_freezer_readings t WHERE t.locker_id = l.id "
        "  AND t.excursion = 1 AND t.recorded_at = ("
        "    SELECT MAX(recorded_at) FROM bait_freezer_readings WHERE locker_id = l.id))",
        (),
    )
    return {
        "as_of": today.isoformat(),
        "lockers": store.as_int(occupancy["total"]),
        "free": store.as_int(occupancy["free"]),
        "occupied": store.as_int(occupancy["occupied"]),
        "out_of_service": store.as_int(occupancy["out_of_service"]),
        "active_rentals": rentals,
        "monthly_recurring_cents": mrr,
        "deposits_held_cents": deposits["held"],
        "deposits_returned_cents": deposits["returned"],
        "deposits_forfeited_cents": deposits["forfeited"],
        "readings": readings,
        "excursions": excursions,
        "lockers_in_excursion": in_excursion,
    }
