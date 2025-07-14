"""Charge readings, overdue sessions and the battery locker report.

Split from battery_lockers for size. A reading above 45 degrees
Celsius, or past the session target percentage, is flagged as a
safety alert at record time; the reading itself is stored either
way, because it is evidence.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import store, validate
from moorwise.battery_lockers import (
    ALERT_TEMPERATURE_C_X10,
    CONNECTORS,
    DEPOSIT_STATUSES,
    LOCKER_STATUSES,
    SESSION_STATUSES,
)
from moorwise.battery_sessions import SESSION_SELECT, get_session
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

READING_SELECT = (
    "SELECT r.*, s.battery_serial, s.target_percent, l.code AS locker_code "
    "FROM battery_readings r "
    "JOIN battery_sessions s ON s.id = r.session_id "
    "JOIN battery_lockers l ON l.id = s.locker_id "
)


def _decorate_reading(reading: dict[str, object]) -> dict[str, object]:
    reasons = []
    if store.as_int(reading["temperature_c_x10"]) > ALERT_TEMPERATURE_C_X10:
        reasons.append("temperature")
    if store.as_int(reading["percent"]) > store.as_int(reading["target_percent"]):
        reasons.append("over_target")
    reading["alert_reason"] = "+".join(reasons)
    return reading


def record_reading(
    conn: sqlite3.Connection,
    actor: str,
    *,
    session_id: int,
    recorded_at: str,
    percent: int,
    temperature_c_x10: int,
    voltage_mv: int = 0,
) -> dict[str, object]:
    recorded = parse_datetime(recorded_at, "recorded_at")
    validate.require_int_range(
        percent,
        0,
        100,
        "invalid_charge_percent",
        "percent must be a whole percentage",
        "percent must be between 0 and 100",
    )
    validate.require_int_range(
        temperature_c_x10,
        -200,
        800,
        "invalid_battery_temperature",
        "temperature_c_x10 must be a whole number of tenths of a degree",
        "temperature_c_x10 must be between -200 and 800",
    )
    validate.require_int_range(
        voltage_mv,
        0,
        100000,
        "invalid_battery_voltage",
        "voltage_mv must be a whole number of millivolts",
        "voltage_mv must be between 0 and 100000",
    )
    with store.write_transaction(conn):
        session = get_session(conn, session_id)
        store.require_state(
            session, "charging", "battery_session_not_charging", "battery session", session_id
        )
        if recorded < parse_datetime(str(session["starts_at"]), "starts_at"):
            raise ValidationError(
                "battery_reading_before_start",
                f"reading at {recorded_at} precedes the session start {session['starts_at']}",
            )
        latest = conn.execute(
            "SELECT recorded_at, percent FROM battery_readings "
            "WHERE session_id = ? ORDER BY recorded_at DESC, id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if latest is not None:
            if recorded_at == latest[0]:
                raise ValidationError(
                    "duplicate_battery_reading",
                    f"session {session_id} already has a reading at {recorded_at}",
                )
            if recorded_at < latest[0]:
                raise ValidationError(
                    "battery_reading_out_of_order",
                    f"reading at {recorded_at} precedes the latest reading {latest[0]}",
                )
            if percent < int(latest[1]):
                raise ValidationError(
                    "battery_charge_went_backwards",
                    f"percent {percent} is below the previous reading {latest[1]}",
                )
        if percent < store.as_int(session["start_percent"]):
            raise ValidationError(
                "battery_charge_went_backwards",
                f"percent {percent} is below start_percent {session['start_percent']}",
            )
        alert = (
            1
            if temperature_c_x10 > ALERT_TEMPERATURE_C_X10
            or percent > store.as_int(session["target_percent"])
            else 0
        )
        reading_id = store.insert_row(
            conn,
            "INSERT INTO battery_readings (session_id, recorded_at, percent, "
            "temperature_c_x10, voltage_mv, alert, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                recorded.strftime("%Y-%m-%dT%H:%M"),
                percent,
                temperature_c_x10,
                voltage_mv,
                alert,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "record_reading",
            "battery_session",
            session_id,
            f"{percent}% {temperature_c_x10} tenths C at {recorded_at}"
            + (" alert" if alert else ""),
        )
    return _decorate_reading(
        store.fetch_by_id(
            conn,
            READING_SELECT + "WHERE r.id = ?",
            reading_id,
            "reading_id",
            "battery_reading",
        )
    )


def list_readings(
    conn: sqlite3.Connection,
    *,
    session_id: int = 0,
    alerts_only: bool = False,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit)
    rows = store.fetch_all(
        conn,
        READING_SELECT + "WHERE (? = 0 OR r.session_id = ?) AND (? = 0 OR r.alert = 1) "
        "ORDER BY r.recorded_at, r.id LIMIT ?",
        (session_id, session_id, 1 if alerts_only else 0, limit),
    )
    return [_decorate_reading(row) for row in rows]


def overdue_sessions(
    conn: sqlite3.Connection, now: datetime | None = None, *, limit: int = 500
) -> list[dict[str, object]]:
    if now is None:
        now = datetime.now()
    if not isinstance(now, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    store.require_list_options(limit)
    return store.fetch_all(
        conn,
        SESSION_SELECT + "WHERE s.status IN ('booked', 'charging') AND s.ends_at < ? "
        "ORDER BY s.ends_at, s.id LIMIT ?",
        (now.strftime("%Y-%m-%dT%H:%M"), limit),
    )


def battery_lockers_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Locker and session counts, energy delivered, alerts and money."""
    deposits = {
        status: store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(deposit_cents), 0) FROM battery_sessions "
            "WHERE deposit_status = ?",
            (status,),
        )
        for status in DEPOSIT_STATUSES
    }
    return {
        "lockers": store.fetch_count(conn, "SELECT COUNT(*) FROM battery_lockers", ()),
        "lockers_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM battery_lockers GROUP BY status",
            LOCKER_STATUSES,
        ),
        "lockers_by_connector": store.grouped_counts(
            conn,
            "SELECT connector, COUNT(*) FROM battery_lockers GROUP BY connector",
            CONNECTORS,
        ),
        "sessions_by_status": store.grouped_counts(
            conn,
            "SELECT status, COUNT(*) FROM battery_sessions GROUP BY status",
            SESSION_STATUSES,
        ),
        "estimated_wh": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(estimated_wh), 0) FROM battery_sessions "
            "WHERE status IN ('booked', 'charging')",
            (),
        ),
        "delivered_wh": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(actual_wh), 0) FROM battery_sessions "
            "WHERE status = 'completed'",
            (),
        ),
        "readings": store.fetch_count(conn, "SELECT COUNT(*) FROM battery_readings", ()),
        "alerts": store.fetch_count(
            conn, "SELECT COUNT(*) FROM battery_readings WHERE alert = 1", ()
        ),
        "deposits_held_cents": deposits["held"],
        "deposits_returned_cents": deposits["returned"],
        "deposits_forfeited_cents": deposits["forfeited"],
        "pipeline_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(session_cents), 0) FROM battery_sessions "
            "WHERE status IN ('booked', 'charging')",
            (),
        ),
        "invoiced_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(total_cents), 0) FROM battery_sessions "
            "WHERE invoiced_invoice_id IS NOT NULL",
            (),
        ),
    }
