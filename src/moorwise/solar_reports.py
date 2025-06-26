"""Solar cleaning overdue list and reporting."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import jobs_common, store
from moorwise.errors import ValidationError
from moorwise.solar import _JOB_SELECT, ARRAY_STATUSES, JOB_STATUSES, METHODS


def overdue_jobs(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, object]]:
    moment = now or datetime.now()
    if not isinstance(moment, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    return store.fetch_all(
        conn,
        _JOB_SELECT + " WHERE j.status IN ('scheduled', 'in_progress') "
        "AND j.ends_at < ? ORDER BY j.ends_at, j.id",
        (moment.strftime("%Y-%m-%dT%H:%M"),),
    )


def solar_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    checked = jobs_common.require_today(today)
    by_method: dict[str, dict[str, int]] = {}
    for method in METHODS:
        rows = store.fetch_all(
            conn,
            "SELECT COUNT(*) AS jobs, COALESCE(SUM(status = 'done'), 0) AS done_jobs, "
            "COALESCE(SUM(panels_cleaned), 0) AS panels_cleaned, "
            "COALESCE(SUM(water_litres), 0) AS water_litres, "
            "COALESCE(SUM(output_gain_watts), 0) AS output_gain_watts, "
            "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
            "THEN total_cents ELSE 0 END), 0) AS uninvoiced_done_cents "
            "FROM solar_cleaning_jobs WHERE method = ?",
            (method,),
        )
        row = rows[0]
        by_method[method] = {
            field: store.as_int(row[field])
            for field in (
                "jobs",
                "done_jobs",
                "panels_cleaned",
                "water_litres",
                "output_gain_watts",
                "uninvoiced_done_cents",
            )
        }
    return {
        "arrays": store.fetch_count(conn, "SELECT COUNT(*) FROM solar_arrays"),
        "arrays_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM solar_arrays GROUP BY status",
            ARRAY_STATUSES,
        ),
        "total_panels": store.fetch_count(
            conn, "SELECT COALESCE(SUM(panel_count), 0) FROM solar_arrays"
        ),
        "total_capacity_watts": store.fetch_count(
            conn, "SELECT COALESCE(SUM(capacity_watts), 0) FROM solar_arrays"
        ),
        "jobs_by_status": jobs_common.status_counts(conn, "solar_cleaning_jobs", JOB_STATUSES),
        "by_method": by_method,
        "overdue_jobs": jobs_common.overdue_count(
            conn,
            "solar_cleaning_jobs",
            checked,
            status_clause="status IN ('scheduled', 'in_progress')",
            date_column="date(ends_at)",
        ),
        "panels_cleaned": sum(e["panels_cleaned"] for e in by_method.values()),
        "water_litres": sum(e["water_litres"] for e in by_method.values()),
        "output_gain_watts": sum(e["output_gain_watts"] for e in by_method.values()),
        "invoiced_jobs": jobs_common.invoiced_count(conn, "solar_cleaning_jobs"),
        "invoiced_revenue_cents": jobs_common.invoiced_revenue(conn, "solar_cleaning_jobs"),
        "uninvoiced_done_cents": sum(e["uninvoiced_done_cents"] for e in by_method.values()),
    }
