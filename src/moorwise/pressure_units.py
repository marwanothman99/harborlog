"""Pressure washing units: rated machines and their pricing."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import jobs_common, store, validate
from moorwise.errors import ConflictError, StateError

UNIT_STATUSES = ("available", "maintenance", "retired")


def create_unit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    max_pressure_bar: int,
    flow_litres_per_minute: int,
    setup_cents: int,
    detergent_cents_per_litre: int,
) -> dict[str, object]:
    checked_code = validate.require_code(code, "code").upper()
    checked_name = validate.require_text(name, "name")
    validate.require_int_range(
        max_pressure_bar,
        20,
        500,
        "invalid_pressure_bar",
        "max_pressure_bar must be an integer",
        "max_pressure_bar must be between 20 and 500",
    )
    validate.require_int_range(
        flow_litres_per_minute,
        1,
        100,
        "invalid_flow",
        "flow_litres_per_minute must be an integer",
        "flow_litres_per_minute must be between 1 and 100",
    )
    jobs_common.require_cents(setup_cents, "setup_cents")
    jobs_common.require_cents(detergent_cents_per_litre, "detergent_cents_per_litre")
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn, "SELECT id FROM pressure_units WHERE code = ?", (checked_code,)
        )
        if clash is not None:
            raise ConflictError(
                "duplicate_pressure_unit_code",
                f"pressure unit code {checked_code} already exists (unit {clash[0]})",
            )
        unit_id = store.insert_row(
            conn,
            "INSERT INTO pressure_units (code, name, max_pressure_bar, "
            "flow_litres_per_minute, setup_cents, detergent_cents_per_litre, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                checked_code,
                checked_name,
                max_pressure_bar,
                flow_litres_per_minute,
                setup_cents,
                detergent_cents_per_litre,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "create",
            "pressure_unit",
            unit_id,
            f"{checked_code} {max_pressure_bar} bar",
        )
    return get_unit(conn, unit_id)


def get_unit(conn: sqlite3.Connection, unit_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM pressure_units WHERE id = ?",
        unit_id,
        "unit_id",
        "pressure_unit",
    )


def list_units(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", UNIT_STATUSES))
    if status:
        return store.fetch_all(
            conn,
            "SELECT * FROM pressure_units WHERE status = ? ORDER BY code LIMIT ?",
            (status, limit),
        )
    return store.fetch_all(conn, "SELECT * FROM pressure_units ORDER BY code LIMIT ?", (limit,))


def set_unit_status(
    conn: sqlite3.Connection,
    actor: str,
    unit_id: int,
    status: str,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", UNIT_STATUSES)
    moment = now or datetime.now()
    with store.write_transaction(conn):
        unit = get_unit(conn, unit_id)
        if unit["status"] == status:
            raise StateError(
                "pressure_unit_status_unchanged",
                f"pressure unit {unit_id} is already {status}",
            )
        if status != "available" and unit["status"] == "available":
            live = store.fetch_first(
                conn,
                "SELECT id FROM pressure_jobs WHERE unit_id = ? "
                "AND status IN ('scheduled', 'in_progress') AND ends_at > ?",
                (unit_id, moment.strftime("%Y-%m-%dT%H:%M")),
            )
            if live is not None:
                raise ConflictError(
                    "pressure_unit_has_live_jobs",
                    f"pressure unit {unit_id} still has live job {live[0]}",
                )
        conn.execute("UPDATE pressure_units SET status = ? WHERE id = ?", (status, unit_id))
        store.audit(conn, actor, "status", "pressure_unit", unit_id, status)
    return get_unit(conn, unit_id)


def reprice_unit(
    conn: sqlite3.Connection,
    actor: str,
    unit_id: int,
    *,
    setup_cents: int,
    detergent_cents_per_litre: int,
) -> dict[str, object]:
    jobs_common.require_cents(setup_cents, "setup_cents")
    jobs_common.require_cents(detergent_cents_per_litre, "detergent_cents_per_litre")
    with store.write_transaction(conn):
        get_unit(conn, unit_id)
        conn.execute(
            "UPDATE pressure_units SET setup_cents = ?, "
            "detergent_cents_per_litre = ? WHERE id = ?",
            (setup_cents, detergent_cents_per_litre, unit_id),
        )
        store.audit(
            conn,
            actor,
            "price",
            "pressure_unit",
            unit_id,
            f"setup {setup_cents} detergent {detergent_cents_per_litre}",
        )
    return get_unit(conn, unit_id)
