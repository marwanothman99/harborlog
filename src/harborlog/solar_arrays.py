"""Solar arrays: customer-owned panel installations and pricing."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from harborlog import jobs_common, store, validate
from harborlog.errors import ConflictError, StateError, ValidationError

ARRAY_STATUSES = ("available", "maintenance", "retired")
MOUNTINGS = ("vessel", "roof", "canopy", "ground")
_ARRAY_SELECT = (
    "SELECT a.*, c.name AS customer_name, v.name AS vessel_name "
    "FROM solar_arrays a JOIN customers c ON c.id = a.customer_id "
    "LEFT JOIN vessels v ON v.id = a.vessel_id"
)


def create_array(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    customer_id: int,
    vessel_id: int = 0,
    name: str,
    location: str,
    mounting: str,
    panel_count: int,
    capacity_watts: int,
    tilt_degrees: int,
    clean_cents_per_panel: int,
    setup_cents: int,
) -> dict[str, object]:
    checked_code = validate.require_code(code, "code").upper()
    checked_name = validate.require_text(name, "name")
    checked_location = validate.require_text(location, "location")
    validate.require_choice(mounting, "mounting", MOUNTINGS)
    validate.require_int_range(
        panel_count,
        1,
        10000,
        "invalid_panel_count",
        "panel_count must be an integer",
        "panel_count must be between 1 and 10000",
    )
    validate.require_int_range(
        capacity_watts,
        1,
        10000000,
        "invalid_capacity_watts",
        "capacity_watts must be an integer",
        "capacity_watts must be between 1 and 10000000",
    )
    validate.require_int_range(
        tilt_degrees,
        0,
        90,
        "invalid_tilt_degrees",
        "tilt_degrees must be an integer",
        "tilt_degrees must be between 0 and 90",
    )
    jobs_common.require_cents(clean_cents_per_panel, "clean_cents_per_panel")
    jobs_common.require_cents(setup_cents, "setup_cents")
    if mounting == "vessel" and not vessel_id:
        raise ValidationError(
            "solar_vessel_required", "a vessel-mounted array must name its vessel"
        )
    if mounting != "vessel" and vessel_id:
        raise ValidationError(
            "solar_vessel_not_allowed",
            f"a {mounting}-mounted array does not name a vessel",
        )
    with store.write_transaction(conn):
        jobs_common.require_customer_and_optional_vessel(conn, customer_id, vessel_id)
        clash = store.fetch_first(
            conn, "SELECT id FROM solar_arrays WHERE code = ?", (checked_code,)
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_solar_array_code",
                f"solar array code {checked_code} already exists (array {clash[0]})",
            )
        array_id = store.insert_row(
            conn,
            "INSERT INTO solar_arrays (code, customer_id, vessel_id, name, location, "
            "mounting, panel_count, capacity_watts, tilt_degrees, "
            "clean_cents_per_panel, setup_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                checked_code,
                customer_id,
                vessel_id or None,
                checked_name,
                checked_location,
                mounting,
                panel_count,
                capacity_watts,
                tilt_degrees,
                clean_cents_per_panel,
                setup_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "create",
            "solar_array",
            array_id,
            f"{checked_code} {panel_count} panels {capacity_watts}W",
        )
    return get_array(conn, array_id)


def get_array(conn: sqlite3.Connection, array_id: int) -> dict[str, object]:
    return jobs_common.get_record(
        conn, _ARRAY_SELECT, array_id, "array_id", "solar_array", alias="a"
    )


def list_arrays(
    conn: sqlite3.Connection,
    *,
    customer_id: int = 0,
    status: str = "",
    mounting: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (status, "status", ARRAY_STATUSES),
        (mounting, "mounting", MOUNTINGS),
    )
    return jobs_common.list_filtered(
        conn,
        _ARRAY_SELECT,
        [("a.customer_id", customer_id), ("a.status", status), ("a.mounting", mounting)],
        "a.code",
        limit,
    )


def set_array_status(
    conn: sqlite3.Connection,
    actor: str,
    array_id: int,
    status: str,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", ARRAY_STATUSES)
    moment = now or datetime.now()
    if not isinstance(moment, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    with store.write_transaction(conn):
        array = get_array(conn, array_id)
        if array["status"] == status:
            raise StateError(
                "solar_array_status_unchanged",
                f"solar array {array_id} is already {status}",
            )
        if status != "available" and array["status"] == "available":
            live = store.fetch_first(
                conn,
                "SELECT id FROM solar_cleaning_jobs WHERE array_id = ? "
                "AND status IN ('scheduled', 'in_progress') AND ends_at > ?",
                (array_id, moment.strftime("%Y-%m-%dT%H:%M")),
            )
            if live is not None:
                raise ConflictError(
                    "solar_array_has_live_jobs",
                    f"solar array {array_id} still has live cleaning job {live[0]}",
                )
        conn.execute("UPDATE solar_arrays SET status = ? WHERE id = ?", (status, array_id))
        store.audit(conn, actor, "status", "solar_array", array_id, status)
    return get_array(conn, array_id)


def reprice_array(
    conn: sqlite3.Connection,
    actor: str,
    array_id: int,
    *,
    clean_cents_per_panel: int,
    setup_cents: int,
) -> dict[str, object]:
    jobs_common.require_cents(clean_cents_per_panel, "clean_cents_per_panel")
    jobs_common.require_cents(setup_cents, "setup_cents")
    with store.write_transaction(conn):
        get_array(conn, array_id)
        conn.execute(
            "UPDATE solar_arrays SET clean_cents_per_panel = ?, setup_cents = ? WHERE id = ?",
            (clean_cents_per_panel, setup_cents, array_id),
        )
        store.audit(
            conn,
            actor,
            "price",
            "solar_array",
            array_id,
            f"per panel {clean_cents_per_panel} setup {setup_cents}",
        )
    return get_array(conn, array_id)
