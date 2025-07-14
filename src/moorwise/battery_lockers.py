"""Battery charging lockers with timed, metered charging sessions.

A locker is a coded compartment with one connector type, a charger
power rating, and a largest battery it may hold. A session books the
locker for a half-open window, snapshots the session fee, energy
price and deposit, and declares the battery serial, capacity and
charge percentages. The estimated energy and the minutes the charger
needs for it are derived at booking; a window too short for the
requested charge is refused whole rather than silently undercharging
the battery. Completion records the metered watt-hours actually
delivered, and invoicing bills the session fee plus that energy.
The deposit is held outside the invoice and settled explicitly.

Staff record charge readings while a session is charging. A reading
above 45 degrees Celsius, or past the session target percentage, is
flagged as a safety alert at record time; the reading itself is
stored either way, because it is evidence.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from moorwise import store, validate, window_common
from moorwise.errors import StateError, ValidationError

LOCKER_STATUSES = ("available", "maintenance", "closed")
SESSION_STATUSES = ("booked", "charging", "completed", "cancelled")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")
CONNECTORS = ("usb_c", "barrel", "xt60", "anderson", "mains")
MAX_WATTS = 10000
MAX_BATTERY_WH = 100000
MAX_SESSION_MINUTES = 24 * 60
ALERT_TEMPERATURE_C_X10 = 450
_SERIAL = re.compile(r"^[A-Z0-9]{4,32}$")


def ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def normalise_serial(value: str) -> str:
    serial = value.replace(" ", "").replace("-", "").upper()
    if not _SERIAL.match(serial):
        raise ValidationError(
            "invalid_battery_serial",
            "battery_serial must be 4-32 letters or digits, ignoring spaces and hyphens",
        )
    return serial


def validate_battery(battery_wh: int, start_percent: int, target_percent: int) -> None:
    validate.require_int_range(
        battery_wh,
        1,
        MAX_BATTERY_WH,
        "invalid_battery_wh",
        "battery_wh must be a whole number of watt-hours",
        f"battery_wh must be between 1 and {MAX_BATTERY_WH}",
    )
    for field, percent in (
        ("start_percent", start_percent),
        ("target_percent", target_percent),
    ):
        validate.require_int_range(
            percent,
            0,
            100,
            "invalid_charge_percent",
            f"{field} must be a whole percentage",
            f"{field} must be between 0 and 100",
        )
    if target_percent <= start_percent:
        raise ValidationError(
            "invalid_charge_target",
            f"target_percent {target_percent} must exceed start_percent {start_percent}",
        )


def create_locker(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    location: str,
    connector: str,
    max_watts: int,
    max_battery_wh: int,
    session_cents: int,
    energy_cents_per_kwh: int,
    deposit_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code").upper()
    clean_location = validate.require_text(location, "location", max_length=64)
    validate.require_choice(connector, "connector", CONNECTORS)
    validate.require_int_range(
        max_watts,
        1,
        MAX_WATTS,
        "invalid_charger_watts",
        "max_watts must be a whole number of watts",
        f"max_watts must be between 1 and {MAX_WATTS}",
    )
    validate.require_int_range(
        max_battery_wh,
        1,
        MAX_BATTERY_WH,
        "invalid_battery_wh",
        "max_battery_wh must be a whole number of watt-hours",
        f"max_battery_wh must be between 1 and {MAX_BATTERY_WH}",
    )
    validate.require_non_negative(session_cents, "session_cents")
    validate.require_non_negative(energy_cents_per_kwh, "energy_cents_per_kwh")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    with store.write_transaction(conn):
        window_common.require_code_free(
            conn,
            "battery_lockers",
            "code",
            clean_code,
            "duplicate_battery_locker_code",
            f"battery locker code {clean_code} already exists",
        )
        locker_id = store.insert_row(
            conn,
            "INSERT INTO battery_lockers (code, location, connector, max_watts, "
            "max_battery_wh, session_cents, energy_cents_per_kwh, deposit_cents, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_location,
                connector,
                max_watts,
                max_battery_wh,
                session_cents,
                energy_cents_per_kwh,
                deposit_cents,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "battery_locker", locker_id, clean_code)
    return get_locker(conn, locker_id)


def get_locker(conn: sqlite3.Connection, locker_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM battery_lockers WHERE id = ?", locker_id, "locker_id", "battery_locker"
    )


def list_lockers(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    connector: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (status, "status", LOCKER_STATUSES), (connector, "connector", CONNECTORS)
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM battery_lockers WHERE (? = '' OR status = ?) "
        "AND (? = '' OR connector = ?) ORDER BY code LIMIT ?",
        (status, status, connector, connector, limit),
    )


def set_locker_status(
    conn: sqlite3.Connection,
    actor: str,
    locker_id: int,
    status: str,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", LOCKER_STATUSES)
    if now is not None and not isinstance(now, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    with store.write_transaction(conn):
        locker = get_locker(conn, locker_id)
        if status in ("maintenance", "closed"):
            moment = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M")
            live = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM battery_sessions WHERE locker_id = ? "
                "AND status IN ('booked', 'charging') AND ends_at > ?",
                (locker_id, moment),
            )
            if live:
                raise StateError(
                    "battery_locker_has_live_sessions",
                    f"battery locker {locker['code']} has {live} current/future session(s)",
                )
        window_common.update_status(conn, actor, "battery_lockers", locker_id, status)
    return get_locker(conn, locker_id)


def reprice_locker(
    conn: sqlite3.Connection,
    actor: str,
    locker_id: int,
    *,
    session_cents: int,
    energy_cents_per_kwh: int,
    deposit_cents: int,
) -> dict[str, object]:
    """Change prices for future sessions; booked sessions keep snapshots."""
    validate.require_non_negative(session_cents, "session_cents")
    validate.require_non_negative(energy_cents_per_kwh, "energy_cents_per_kwh")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    with store.write_transaction(conn):
        get_locker(conn, locker_id)
        conn.execute(
            "UPDATE battery_lockers SET session_cents = ?, energy_cents_per_kwh = ?, "
            "deposit_cents = ? WHERE id = ?",
            (session_cents, energy_cents_per_kwh, deposit_cents, locker_id),
        )
        store.audit(
            conn,
            actor,
            "reprice",
            "battery_locker",
            locker_id,
            f"session {session_cents} energy {energy_cents_per_kwh}/kWh deposit {deposit_cents}",
        )
    return get_locker(conn, locker_id)


def quote_session(
    conn: sqlite3.Connection,
    *,
    locker_id: int,
    connector: str,
    battery_wh: int,
    start_percent: int,
    target_percent: int,
) -> dict[str, object]:
    """Estimate energy, minutes and price without booking anything."""
    validate.require_choice(connector, "connector", CONNECTORS)
    validate_battery(battery_wh, start_percent, target_percent)
    locker = get_locker(conn, locker_id)
    estimated_wh = ceil_div(battery_wh * (target_percent - start_percent), 100)
    required_minutes = ceil_div(estimated_wh * 60, store.as_int(locker["max_watts"]))
    energy_cents = ceil_div(estimated_wh * store.as_int(locker["energy_cents_per_kwh"]), 1000)
    return {
        "locker_id": locker_id,
        "locker_code": locker["code"],
        "connector": connector,
        "fits": connector == locker["connector"]
        and battery_wh <= store.as_int(locker["max_battery_wh"]),
        "estimated_wh": estimated_wh,
        "required_minutes": required_minutes,
        "session_cents": locker["session_cents"],
        "estimated_energy_cents": energy_cents,
        "estimated_total_cents": store.as_int(locker["session_cents"]) + energy_cents,
        "deposit_cents": locker["deposit_cents"],
    }
