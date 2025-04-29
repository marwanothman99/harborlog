"""Outboard service dues and reporting.

The service clock runs from a motor's most recent ready or collected
annual service: the next service falls due 100 running hours later
or twelve calendar months after the ready date. Other work, and
cancelled or merely scheduled annual services, never reset it, and a
motor with no completed annual service has no known due point rather
than a guessed one.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import jobs_common, store
from moorwise.outboard_motors import FUEL_TYPES, MOTOR_STATUSES, get_motor
from moorwise.outboards import JOB_KINDS, JOB_STATUSES, OPEN_STATUSES


def next_service_due(
    conn: sqlite3.Connection, motor_id: int, today: date | None = None
) -> dict[str, object] | None:
    """When the motor's next annual service falls due, if known.

    The clock runs from the most recent ready or collected annual
    service; other work, and cancelled or merely scheduled annual
    services, never reset it. A motor with no completed annual
    service has no known due point and returns ``None`` rather than
    a guessed one.
    """
    get_motor(conn, motor_id)
    checked = jobs_common.require_today(today)
    row = store.row_dict(
        store.fetch_first(
            conn,
            "SELECT j.motor_id AS motor_id, m.serial_number AS serial_number, "
            "m.make AS make, m.model AS model, j.customer_id AS customer_id, "
            "c.name AS customer_name, j.id AS last_job_id, "
            "j.ready_on AS last_service_on, j.engine_hours AS last_engine_hours, "
            "j.next_service_due_hours AS next_service_due_hours, "
            "j.next_service_due_on AS next_service_due_on, "
            "CAST(julianday(j.next_service_due_on) - julianday(?) AS INTEGER) "
            "AS days_until_due "
            "FROM outboard_jobs j JOIN outboard_motors m ON m.id = j.motor_id "
            "JOIN customers c ON c.id = j.customer_id "
            "WHERE j.motor_id = ? AND j.kind = 'annual_service' "
            "AND j.status IN ('ready', 'collected') "
            "ORDER BY j.ready_on DESC, j.engine_hours DESC, j.id DESC LIMIT 1",
            (checked.isoformat(), motor_id),
        )
    )
    if row is None:
        return None
    days = store.as_int(row["days_until_due"])
    row["due_status"] = "overdue" if days < 0 else "due_today" if days == 0 else "upcoming"
    return row


def service_due_report(
    conn: sqlite3.Connection, today: date | None = None
) -> list[dict[str, object]]:
    """Next-service due points for every motor with a reset clock.

    One row per motor, from its latest completed annual service,
    ordered by due date so the most urgent motor comes first.
    """
    checked = jobs_common.require_today(today)
    rows = store.fetch_all(
        conn,
        "SELECT j.motor_id AS motor_id, m.serial_number AS serial_number, "
        "m.make AS make, m.model AS model, j.customer_id AS customer_id, "
        "c.name AS customer_name, j.id AS last_job_id, "
        "j.ready_on AS last_service_on, j.engine_hours AS last_engine_hours, "
        "j.next_service_due_hours AS next_service_due_hours, "
        "j.next_service_due_on AS next_service_due_on, "
        "CAST(julianday(j.next_service_due_on) - julianday(?) AS INTEGER) "
        "AS days_until_due "
        "FROM outboard_jobs j JOIN outboard_motors m ON m.id = j.motor_id "
        "JOIN customers c ON c.id = j.customer_id "
        "WHERE j.kind = 'annual_service' AND j.status IN ('ready', 'collected') "
        "AND j.id = (SELECT j2.id FROM outboard_jobs j2 "
        "WHERE j2.motor_id = j.motor_id AND j2.kind = 'annual_service' "
        "AND j2.status IN ('ready', 'collected') "
        "ORDER BY j2.ready_on DESC, j2.engine_hours DESC, j2.id DESC LIMIT 1) "
        "ORDER BY j.next_service_due_on, j.motor_id",
        (checked.isoformat(),),
    )
    for row in rows:
        days = store.as_int(row["days_until_due"])
        row["due_status"] = "overdue" if days < 0 else "due_today" if days == 0 else "upcoming"
    return rows


def outboard_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Motor and job counts, overdue work, revenue and service dues.

    Invoiced revenue is summed from the invoice lines jobs link to,
    so a voided or repriced invoice is reflected as billed rather
    than as originally quoted; uninvoiced figures use the booked
    component total of ready or collected work. Every fuel type,
    status and kind is reported, zero-filled, even with no motors.
    """
    checked = jobs_common.require_today(today)
    motors_by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM outboard_motors GROUP BY status", MOTOR_STATUSES
    )
    motors_by_fuel = store.grouped_counts(
        conn, "SELECT fuel_type, COUNT(*) FROM outboard_motors GROUP BY fuel_type", FUEL_TYPES
    )
    jobs_by_status = jobs_common.status_counts(conn, "outboard_jobs", JOB_STATUSES)
    fields = (
        "jobs",
        "finished_jobs",
        "invoiced_jobs",
        "invoiced_revenue_cents",
        "uninvoiced_finished_jobs",
        "uninvoiced_finished_cents",
    )
    by_kind: dict[str, dict[str, int]] = {kind: dict.fromkeys(fields, 0) for kind in JOB_KINDS}
    for row in store.fetch_all(
        conn,
        "SELECT j.kind AS kind, COUNT(*) AS jobs, "
        "SUM(j.status IN ('ready', 'collected')) AS finished_jobs, "
        "SUM(j.invoice_id IS NOT NULL) AS invoiced_jobs, "
        "COALESCE(SUM(CASE WHEN j.status IN ('ready', 'collected') "
        "AND j.invoice_id IS NULL THEN 1 ELSE 0 END), 0) "
        "AS uninvoiced_finished_jobs, "
        "COALESCE(SUM(CASE WHEN j.status IN ('ready', 'collected') "
        "AND j.invoice_id IS NULL THEN j.labour_cents + j.parts_cents "
        "+ j.consumables_cents + j.disposal_cents ELSE 0 END), 0) "
        "AS uninvoiced_finished_cents, "
        "COALESCE((SELECT SUM(il.quantity * il.unit_cents) FROM invoice_lines il "
        "JOIN outboard_jobs j2 ON j2.invoice_id = il.invoice_id "
        "WHERE j2.kind = j.kind), 0) AS invoiced_revenue_cents "
        "FROM outboard_jobs j GROUP BY j.kind",
    ):
        by_kind[str(row["kind"])] = {field: store.as_int(row[field]) for field in fields}
    totals = jobs_common.breakdown_totals(
        by_kind,
        (
            "invoiced_jobs",
            "invoiced_revenue_cents",
            "uninvoiced_finished_jobs",
            "uninvoiced_finished_cents",
        ),
    )
    due = service_due_report(conn, checked)
    return {
        "motors": sum(motors_by_status.values()),
        "motors_by_status": motors_by_status,
        "motors_by_fuel": motors_by_fuel,
        "jobs_by_status": jobs_by_status,
        "jobs_by_kind": {kind: by_kind[kind]["jobs"] for kind in JOB_KINDS},
        "by_kind": by_kind,
        "open_jobs": sum(jobs_by_status[status] for status in OPEN_STATUSES),
        "overdue_jobs": jobs_common.overdue_count(
            conn,
            "outboard_jobs",
            checked,
            status_clause="status IN ('scheduled', 'received', 'in_progress')",
            date_column="promised_on",
        ),
        "invoiced_jobs": totals["invoiced_jobs"],
        "invoiced_revenue_cents": totals["invoiced_revenue_cents"],
        "uninvoiced_finished_jobs": totals["uninvoiced_finished_jobs"],
        "uninvoiced_finished_cents": totals["uninvoiced_finished_cents"],
        "service_due": due,
        "service_overdue": sum(1 for row in due if row["due_status"] == "overdue"),
    }
