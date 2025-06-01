"""Marina pressure washing: units, surface-safe jobs, and invoicing.

Each surface has a maximum safe pressure and a rate per square
metre; a job asking for more pressure than the surface tolerates, or
more than the unit delivers, is refused whole rather than quietly
turned down. Areas and detergent are recorded in tenths so pricing
stays exact integer arithmetic, rounded up once per component.
Setup and detergent prices snapshot from the unit at booking, while
the detergent actually used is recorded at completion and billed as
used. A unit and a vessel each occupy a half-open window, so
back-to-back jobs are fine and overlaps are refused.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import jobs_common, store, validate
from moorwise.errors import ConflictError, ValidationError
from moorwise.pressure_units import (
    UNIT_STATUSES,
    create_unit,
    get_unit,
    list_units,
    reprice_unit,
    set_unit_status,
)

__all__ = [
    "JOB_STATUSES",
    "SURFACES",
    "UNIT_STATUSES",
    "book_job",
    "cancel_job",
    "complete_job",
    "create_unit",
    "get_job",
    "get_unit",
    "invoice_job",
    "list_jobs",
    "list_units",
    "overdue_jobs",
    "pressure_report",
    "quote_job",
    "reprice_unit",
    "set_unit_status",
    "start_job",
]

JOB_STATUSES = ("scheduled", "in_progress", "done", "cancelled")
# surface -> (max safe bar, cents per square metre)
SURFACES: dict[str, tuple[int, int]] = {
    "hull": (250, 45),
    "deck": (180, 35),
    "pontoon": (150, 25),
    "canopy": (80, 55),
}
_MAX_MINUTES = 8 * 60

_JOB_SELECT = (
    "SELECT j.*, u.code AS unit_code, v.name AS vessel_name, "
    "c.name AS customer_name FROM pressure_jobs j "
    "JOIN pressure_units u ON u.id = j.unit_id "
    "JOIN vessels v ON v.id = j.vessel_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _ceil_tenths(amount_x10: int, rate_cents: int) -> int:
    return -(-amount_x10 * rate_cents // 10)


def _parse_window(starts_at: str, ends_at: str) -> tuple[datetime, datetime]:
    parsed: list[datetime] = []
    for value, field in ((starts_at, "starts_at"), (ends_at, "ends_at")):
        try:
            moment = datetime.strptime(value, "%Y-%m-%dT%H:%M")
        except (TypeError, ValueError):
            raise ValidationError(
                "invalid_datetime", f"{field} must be YYYY-MM-DDTHH:MM: {value!r}"
            ) from None
        if moment.strftime("%Y-%m-%dT%H:%M") != value:
            raise ValidationError(
                "invalid_datetime", f"{field} must be YYYY-MM-DDTHH:MM: {value!r}"
            )
        parsed.append(moment)
    start, end = parsed
    minutes = int((end - start).total_seconds() // 60)
    if minutes <= 0:
        raise ValidationError("invalid_interval", "ends_at must be after starts_at")
    if minutes > _MAX_MINUTES:
        raise ValidationError(
            "pressure_job_too_long",
            f"a pressure washing job may last at most {_MAX_MINUTES} minutes",
        )
    return start, end


def _checked_job_inputs(
    surface: str, area_m2_x10: int, pressure_bar: int, detergent_litres_x10: int
) -> tuple[int, int]:
    validate.require_choice(surface, "surface", tuple(SURFACES))
    validate.require_int_range(
        area_m2_x10,
        1,
        100000,
        "invalid_area",
        "area_m2_x10 must be an integer",
        "area_m2_x10 must be between 1 and 100000",
    )
    validate.require_int_range(
        pressure_bar,
        1,
        500,
        "invalid_pressure_bar",
        "pressure_bar must be an integer",
        "pressure_bar must be between 1 and 500",
    )
    validate.require_int_range(
        detergent_litres_x10,
        0,
        10000,
        "invalid_detergent",
        "detergent_litres_x10 must be an integer",
        "detergent_litres_x10 must be between 0 and 10000",
    )
    max_safe, rate = SURFACES[surface]
    if pressure_bar > max_safe:
        raise ValidationError(
            "pressure_exceeds_surface_limit",
            f"{surface} tolerates at most {max_safe} bar, not {pressure_bar}",
        )
    return max_safe, rate


def quote_job(
    conn: sqlite3.Connection,
    *,
    unit_id: int,
    surface: str,
    area_m2_x10: int,
    pressure_bar: int,
    detergent_litres_x10: int = 0,
) -> dict[str, object]:
    _, rate = _checked_job_inputs(surface, area_m2_x10, pressure_bar, detergent_litres_x10)
    unit = get_unit(conn, unit_id)
    wash = _ceil_tenths(area_m2_x10, rate)
    detergent = _ceil_tenths(detergent_litres_x10, store.as_int(unit["detergent_cents_per_litre"]))
    setup = store.as_int(unit["setup_cents"])
    return {
        "unit_id": unit_id,
        "unit_code": unit["code"],
        "surface": surface,
        "area_m2_x10": area_m2_x10,
        "pressure_bar": pressure_bar,
        "unit_max_pressure_bar": unit["max_pressure_bar"],
        "fits": pressure_bar <= store.as_int(unit["max_pressure_bar"]),
        "rate_cents_per_m2": rate,
        "wash_cents": wash,
        "setup_cents": setup,
        "detergent_cents": detergent,
        "total_cents": wash + setup + detergent,
    }


def book_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    unit_id: int,
    vessel_id: int,
    customer_id: int,
    surface: str,
    area_m2_x10: int,
    pressure_bar: int,
    detergent_litres_x10: int,
    starts_at: str,
    ends_at: str,
) -> dict[str, object]:
    _, rate = _checked_job_inputs(surface, area_m2_x10, pressure_bar, detergent_litres_x10)
    start, end = _parse_window(starts_at, ends_at)
    with store.write_transaction(conn):
        unit = get_unit(conn, unit_id)
        store.require_state(
            unit, "available", "pressure_unit_not_available", "pressure_unit", unit_id
        )
        if pressure_bar > store.as_int(unit["max_pressure_bar"]):
            raise ValidationError(
                "pressure_exceeds_unit_limit",
                f"unit {unit['code']} delivers at most "
                f"{unit['max_pressure_bar']} bar, not {pressure_bar}",
            )
        vessel = jobs_common.require_owned_vessel(conn, vessel_id, customer_id)
        for column, value, code, label in (
            ("unit_id", unit_id, "pressure_unit_busy", "unit"),
            ("vessel_id", vessel_id, "pressure_vessel_busy", "vessel"),
        ):
            clash = store.fetch_first(
                conn,
                f"SELECT id FROM pressure_jobs WHERE {column} = ? "  # noqa: S608
                "AND status IN ('scheduled', 'in_progress') "
                "AND starts_at < ? AND ? < ends_at",
                (value, ends_at, starts_at),
            )
            if clash is not None:
                raise ConflictError(
                    code, f"{label} {value} already has pressure job {clash[0]} then"
                )
        wash = _ceil_tenths(area_m2_x10, rate)
        setup = store.as_int(unit["setup_cents"])
        detergent_rate = store.as_int(unit["detergent_cents_per_litre"])
        detergent = _ceil_tenths(detergent_litres_x10, detergent_rate)
        job_id = store.insert_row(
            conn,
            "INSERT INTO pressure_jobs (unit_id, vessel_id, customer_id, surface, "
            "area_m2_x10, pressure_bar, detergent_litres_x10, starts_at, ends_at, "
            "status, rate_cents_per_m2, wash_cents, setup_cents, "
            "detergent_cents_per_litre, detergent_cents, total_cents, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, ?, ?, ?)",
            (
                unit_id,
                vessel_id,
                customer_id,
                surface,
                area_m2_x10,
                pressure_bar,
                detergent_litres_x10,
                starts_at,
                ends_at,
                rate,
                wash,
                setup,
                detergent_rate,
                detergent,
                wash + setup + detergent,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "pressure_job",
            job_id,
            f"{unit['code']} {surface} {vessel['name']} {starts_at}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "pressure_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    unit_id: int = 0,
    vessel_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    surface: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (status, "status", JOB_STATUSES), (surface, "surface", tuple(SURFACES))
    )
    return jobs_common.list_filtered(
        conn,
        _JOB_SELECT,
        [
            ("j.unit_id", unit_id),
            ("j.vessel_id", vessel_id),
            ("j.customer_id", customer_id),
            ("j.status", status),
            ("j.surface", surface),
        ],
        "j.starts_at, j.id",
        limit,
    )


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return jobs_common.transition(
        conn,
        actor,
        "pressure_jobs",
        "pressure_job",
        job_id,
        get_job,
        "scheduled",
        "in_progress",
        "start",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return jobs_common.transition(
        conn,
        actor,
        "pressure_jobs",
        "pressure_job",
        job_id,
        get_job,
        "scheduled",
        "cancelled",
        "cancel",
    )


def complete_job(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    water_litres: int,
    detergent_used_litres_x10: int,
) -> dict[str, object]:
    validate.require_int_range(
        water_litres,
        0,
        1000000,
        "invalid_water",
        "water_litres must be an integer",
        "water_litres must be between 0 and 1000000",
    )
    validate.require_int_range(
        detergent_used_litres_x10,
        0,
        10000,
        "invalid_detergent",
        "detergent_used_litres_x10 must be an integer",
        "detergent_used_litres_x10 must be between 0 and 10000",
    )
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, "in_progress", "invalid_pressure_job_transition", "pressure_job", job_id, "done"
        )
        detergent = _ceil_tenths(
            detergent_used_litres_x10, store.as_int(job["detergent_cents_per_litre"])
        )
        total = store.as_int(job["wash_cents"]) + store.as_int(job["setup_cents"]) + detergent
        conn.execute(
            "UPDATE pressure_jobs SET status = 'done', water_litres = ?, "
            "detergent_used_litres_x10 = ?, detergent_cents = ?, total_cents = ? "
            "WHERE id = ?",
            (water_litres, detergent_used_litres_x10, detergent, total, job_id),
        )
        store.audit(
            conn,
            actor,
            "complete",
            "pressure_job",
            job_id,
            f"{water_litres} litres water {total} cents",
        )
    return get_job(conn, job_id)


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    with jobs_common.invoicing(
        conn, "pressure_job", job_id, get_job, due_date, "done", "pressure_job_not_done"
    ) as job:
        total = store.as_int(job["total_cents"])
        jobs_common.require_charge(
            total,
            "no_pressure_washing_charge",
            f"pressure washing job {job_id} has a zero charge",
        )
        lines: list[tuple[str, int, int]] = [
            (
                f"Pressure washing {job['surface']} {job['vessel_name']}",
                1,
                store.as_int(job["wash_cents"]),
            ),
        ]
        if store.as_int(job["setup_cents"]):
            lines.append(("Pressure washing setup", 1, store.as_int(job["setup_cents"])))
        if store.as_int(job["detergent_cents"]):
            lines.append(("Pressure washing detergent", 1, store.as_int(job["detergent_cents"])))
        jobs_common.link_invoice(
            conn,
            actor,
            "pressure_jobs",
            "pressure_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            lines,
        )
    return get_job(conn, job_id)


from moorwise.pressure_reports import overdue_jobs, pressure_report  # noqa: E402
