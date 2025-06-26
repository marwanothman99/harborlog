"""Marina solar panel cleaning: arrays, cleaning jobs, invoicing.

An array belongs to one customer and, when vessel-mounted, to one
of that customer's vessels; shore arrays (roof, canopy, ground)
name no vessel. A cleaning job books a half-open window on one
array for a stated number of panels -- never more than the array
holds -- by a dry, wet, or deionised method, each method carrying
a price multiplier over the array's per-panel rate. Prices
snapshot at booking. Completion records panels actually cleaned,
water used (a dry clean uses none, a wet clean must use some),
and measured output before and after, so the gain is evidence
rather than a claim; output can never exceed rated capacity.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import jobs_common, store, validate
from moorwise.errors import ConflictError, ValidationError
from moorwise.solar_arrays import (
    ARRAY_STATUSES,
    MOUNTINGS,
    create_array,
    get_array,
    list_arrays,
    reprice_array,
    set_array_status,
)

__all__ = [
    "ARRAY_STATUSES",
    "JOB_STATUSES",
    "METHODS",
    "MOUNTINGS",
    "book_job",
    "cancel_job",
    "complete_job",
    "create_array",
    "get_array",
    "get_job",
    "invoice_job",
    "list_arrays",
    "list_jobs",
    "overdue_jobs",
    "quote_job",
    "reprice_array",
    "set_array_status",
    "solar_report",
    "start_job",
]


JOB_STATUSES = ("scheduled", "in_progress", "done", "cancelled")
# method -> price multiplier in basis points over the per-panel rate
METHODS: dict[str, int] = {"dry": 10000, "wet": 12500, "deionised": 15000}
_MAX_MINUTES = 8 * 60

_JOB_SELECT = (
    "SELECT j.*, a.code AS array_code, a.panel_count AS array_panel_count, "
    "a.capacity_watts AS array_capacity_watts, c.name AS customer_name "
    "FROM solar_cleaning_jobs j JOIN solar_arrays a ON a.id = j.array_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def _cleaning_cents(panels: int, rate_cents: int, method: str) -> int:
    return -(-panels * rate_cents * METHODS[method] // 10000)


def _checked_panels(panels: int, method: str) -> None:
    validate.require_choice(method, "method", tuple(METHODS))
    validate.require_int_range(
        panels,
        1,
        10000,
        "invalid_panels",
        "panels must be an integer",
        "panels must be between 1 and 10000",
    )


def quote_job(
    conn: sqlite3.Connection, *, array_id: int, panels: int, method: str
) -> dict[str, object]:
    _checked_panels(panels, method)
    array = get_array(conn, array_id)
    rate = store.as_int(array["clean_cents_per_panel"])
    cleaning = _cleaning_cents(panels, rate, method)
    setup = store.as_int(array["setup_cents"])
    return {
        "array_id": array_id,
        "array_code": array["code"],
        "method": method,
        "panels": panels,
        "array_panel_count": array["panel_count"],
        "fits": panels <= store.as_int(array["panel_count"]),
        "clean_cents_per_panel": rate,
        "cleaning_cents": cleaning,
        "setup_cents": setup,
        "total_cents": cleaning + setup,
    }


def _parse_window(starts_at: str, ends_at: str) -> None:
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
    minutes = int((parsed[1] - parsed[0]).total_seconds() // 60)
    if minutes <= 0:
        raise ValidationError("invalid_interval", "ends_at must be after starts_at")
    if minutes > _MAX_MINUTES:
        raise ValidationError(
            "solar_job_too_long",
            f"a solar cleaning job may last at most {_MAX_MINUTES} minutes",
        )


def book_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    array_id: int,
    customer_id: int,
    method: str,
    panels: int,
    starts_at: str,
    ends_at: str,
) -> dict[str, object]:
    _checked_panels(panels, method)
    _parse_window(starts_at, ends_at)
    with store.write_transaction(conn):
        array = get_array(conn, array_id)
        store.require_state(
            array, "available", "solar_array_not_available", "solar_array", array_id
        )
        jobs_common.require_active_customer(conn, customer_id)
        if store.as_int(array["customer_id"]) != customer_id:
            raise ConflictError(
                "solar_array_customer_mismatch",
                f"solar array {array_id} belongs to customer {array['customer_id']}, "
                f"not customer {customer_id}",
            )
        if panels > store.as_int(array["panel_count"]):
            raise ValidationError(
                "solar_panels_exceed_array",
                f"array {array['code']} holds {array['panel_count']} panels, not {panels}",
            )
        clash = store.fetch_first(
            conn,
            "SELECT id FROM solar_cleaning_jobs WHERE array_id = ? "
            "AND status IN ('scheduled', 'in_progress') "
            "AND starts_at < ? AND ? < ends_at",
            (array_id, ends_at, starts_at),
        )
        if clash is not None:
            raise ConflictError(
                "solar_array_busy",
                f"array {array_id} already has cleaning job {clash[0]} then",
            )
        rate = store.as_int(array["clean_cents_per_panel"])
        cleaning = _cleaning_cents(panels, rate, method)
        setup = store.as_int(array["setup_cents"])
        job_id = store.insert_row(
            conn,
            "INSERT INTO solar_cleaning_jobs (array_id, customer_id, method, panels, "
            "starts_at, ends_at, status, clean_cents_per_panel, cleaning_cents, "
            "setup_cents, total_cents, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, ?)",
            (
                array_id,
                customer_id,
                method,
                panels,
                starts_at,
                ends_at,
                rate,
                cleaning,
                setup,
                cleaning + setup,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "solar_cleaning_job",
            job_id,
            f"{array['code']} {method} {panels} panels {starts_at}",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "solar_cleaning_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    array_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    method: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (status, "status", JOB_STATUSES), (method, "method", tuple(METHODS))
    )
    return jobs_common.list_filtered(
        conn,
        _JOB_SELECT,
        [
            ("j.array_id", array_id),
            ("j.customer_id", customer_id),
            ("j.status", status),
            ("j.method", method),
        ],
        "j.starts_at, j.id",
        limit,
    )


def start_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    return jobs_common.transition(
        conn,
        actor,
        "solar_cleaning_jobs",
        "solar_cleaning_job",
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
        "solar_cleaning_jobs",
        "solar_cleaning_job",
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
    panels_cleaned: int,
    water_litres: int,
    output_before_watts: int,
    output_after_watts: int,
) -> dict[str, object]:
    validate.require_int_range(
        panels_cleaned,
        1,
        10000,
        "invalid_panels_cleaned",
        "panels_cleaned must be an integer",
        "panels_cleaned must be between 1 and 10000",
    )
    validate.require_int_range(
        water_litres,
        0,
        1000000,
        "invalid_water",
        "water_litres must be an integer",
        "water_litres must be between 0 and 1000000",
    )
    for value, field in (
        (output_before_watts, "output_before_watts"),
        (output_after_watts, "output_after_watts"),
    ):
        validate.require_int_range(
            value,
            0,
            10000000,
            "invalid_output_watts",
            f"{field} must be an integer",
            f"{field} must be between 0 and 10000000",
        )
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job,
            "in_progress",
            "invalid_solar_cleaning_job_transition",
            "solar_cleaning_job",
            job_id,
            "done",
        )
        if panels_cleaned > store.as_int(job["panels"]):
            raise ValidationError(
                "solar_panels_cleaned_exceeds_booked",
                f"job {job_id} booked {job['panels']} panels, " f"not {panels_cleaned} cleaned",
            )
        if job["method"] == "dry" and water_litres:
            raise ValidationError(
                "solar_dry_clean_uses_no_water",
                "a dry clean records zero water litres",
            )
        if job["method"] != "dry" and not water_litres:
            raise ValidationError(
                "solar_wet_clean_needs_water",
                f"a {job['method']} clean records the water it used",
            )
        capacity = store.as_int(job["array_capacity_watts"])
        for value, field in (
            (output_before_watts, "output_before_watts"),
            (output_after_watts, "output_after_watts"),
        ):
            if value > capacity:
                raise ValidationError(
                    "solar_output_exceeds_capacity",
                    f"{field} {value} exceeds array capacity {capacity} watts",
                )
        gain = output_after_watts - output_before_watts
        gain_bp = gain * 10000 // output_before_watts if output_before_watts else None
        conn.execute(
            "UPDATE solar_cleaning_jobs SET status = 'done', panels_cleaned = ?, "
            "water_litres = ?, output_before_watts = ?, output_after_watts = ?, "
            "output_gain_watts = ?, output_gain_basis_points = ? WHERE id = ?",
            (
                panels_cleaned,
                water_litres,
                output_before_watts,
                output_after_watts,
                gain,
                gain_bp,
                job_id,
            ),
        )
        store.audit(
            conn,
            actor,
            "complete",
            "solar_cleaning_job",
            job_id,
            f"{panels_cleaned} panels gain {gain} watts",
        )
    return get_job(conn, job_id)


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    with jobs_common.invoicing(
        conn,
        "solar_cleaning_job",
        job_id,
        get_job,
        due_date,
        "done",
        "solar_cleaning_job_not_done",
    ) as job:
        total = store.as_int(job["total_cents"])
        jobs_common.require_charge(
            total,
            "no_solar_cleaning_charge",
            f"solar cleaning job {job_id} has a zero charge",
        )
        lines: list[tuple[str, int, int]] = [
            (
                f"Solar panel cleaning {job['array_code']} {job['method']}",
                1,
                store.as_int(job["cleaning_cents"]),
            ),
        ]
        if store.as_int(job["setup_cents"]):
            lines.append(("Solar cleaning setup", 1, store.as_int(job["setup_cents"])))
        jobs_common.link_invoice(
            conn,
            actor,
            "solar_cleaning_jobs",
            "solar_cleaning_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            lines,
        )
    return get_job(conn, job_id)


from moorwise.solar_reports import overdue_jobs, solar_report  # noqa: E402
