"""Pressure washing overdue list and reporting."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from moorwise import jobs_common, store
from moorwise.errors import ValidationError
from moorwise.pressure import _JOB_SELECT, JOB_STATUSES, SURFACES
from moorwise.pressure_units import UNIT_STATUSES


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


def pressure_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    checked = jobs_common.require_today(today)
    by_surface: dict[str, dict[str, int]] = {}
    for surface in SURFACES:
        rows = store.fetch_all(
            conn,
            "SELECT COUNT(*) AS jobs, COALESCE(SUM(status = 'done'), 0) AS done_jobs, "
            "COALESCE(SUM(area_m2_x10), 0) AS area_m2_x10, "
            "COALESCE(SUM(water_litres), 0) AS water_litres, "
            "COALESCE(SUM(CASE WHEN status = 'done' AND invoice_id IS NULL "
            "THEN total_cents ELSE 0 END), 0) AS uninvoiced_done_cents "
            "FROM pressure_jobs WHERE surface = ?",
            (surface,),
        )
        row = rows[0]
        by_surface[surface] = {
            field: store.as_int(row[field])
            for field in (
                "jobs",
                "done_jobs",
                "area_m2_x10",
                "water_litres",
                "uninvoiced_done_cents",
            )
        }
    return {
        "units": store.fetch_count(conn, "SELECT COUNT(*) FROM pressure_units"),
        "units_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM pressure_units GROUP BY status",
            UNIT_STATUSES,
        ),
        "jobs_by_status": jobs_common.status_counts(conn, "pressure_jobs", JOB_STATUSES),
        "by_surface": by_surface,
        "overdue_jobs": jobs_common.overdue_count(
            conn,
            "pressure_jobs",
            checked,
            status_clause="status IN ('scheduled', 'in_progress')",
            date_column="date(ends_at)",
        ),
        "water_litres": sum(e["water_litres"] for e in by_surface.values()),
        "invoiced_jobs": jobs_common.invoiced_count(conn, "pressure_jobs"),
        "invoiced_revenue_cents": jobs_common.invoiced_revenue(conn, "pressure_jobs"),
        "uninvoiced_done_cents": sum(e["uninvoiced_done_cents"] for e in by_surface.values()),
    }
