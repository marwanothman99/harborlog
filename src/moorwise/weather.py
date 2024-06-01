"""Harbour weather log: observations, daily summaries, and gale days.

Readings are stored exactly as observed, in scaled integers where a
decimal would otherwise appear: pressure in tenths of a hectopascal
(10132 means 1013.2 hPa) and temperature in tenths of a degree Celsius.
Nothing is interpolated or filled in -- a day with no readings reports
``None`` extremes rather than a fabricated calm, and a pressure trend
needs readings on both days before it says anything at all.

One reading per minute: ``observed_at`` is unique, so a duplicated
import or a double entry is refused instead of silently doubling the
day's statistics.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, ValidationError

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS weather_readings (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL UNIQUE,
    wind_knots INTEGER NOT NULL CHECK (wind_knots >= 0),
    gust_knots INTEGER NOT NULL CHECK (gust_knots >= wind_knots),
    direction_deg INTEGER NOT NULL CHECK (direction_deg BETWEEN 0 AND 359),
    pressure_hpa_x10 INTEGER NOT NULL
        CHECK (pressure_hpa_x10 BETWEEN 8000 AND 11000),
    temperature_c_x10 INTEGER NOT NULL
        CHECK (temperature_c_x10 BETWEEN -600 AND 600),
    visibility_m INTEGER NOT NULL CHECK (visibility_m >= 0),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS weather_readings_observed
    ON weather_readings (observed_at);
"""

GALE_GUST_KNOTS = 34
# A day-over-day average pressure move of more than 1.0 hPa is a trend;
# anything smaller is steady, so instrument noise never reads as weather.
_TREND_THRESHOLD_X10 = 10
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _require_range(value: int, field: str, low: int, high: int, code: str) -> int:
    checked = _require_int(value, field)
    if not low <= checked <= high:
        raise ValidationError(code, f"{field} must be between {low} and {high}")
    return checked


def _require_day(value: date, field: str) -> date:
    # datetime is a date subclass; a timestamp where a day is meant would
    # silently compare against the wrong boundary.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValidationError("invalid_date", f"{field} must be a date")
    return value


def record_reading(
    conn: sqlite3.Connection,
    actor: str,
    *,
    observed_at: str,
    wind_knots: int,
    gust_knots: int,
    direction_deg: int,
    pressure_hpa_x10: int,
    temperature_c_x10: int,
    visibility_m: int,
    notes: str = "",
) -> dict[str, object]:
    """Record one observation; a second reading for the minute is refused."""
    observed = parse_datetime(observed_at, "observed_at")
    wind = validate.require_non_negative(_require_int(wind_knots, "wind_knots"), "wind_knots")
    gust = validate.require_non_negative(_require_int(gust_knots, "gust_knots"), "gust_knots")
    if gust < wind:
        raise ValidationError(
            "gust_below_wind", f"gust_knots {gust} cannot be below wind_knots {wind}"
        )
    direction = _require_range(direction_deg, "direction_deg", 0, 359, "invalid_direction")
    pressure = _require_range(pressure_hpa_x10, "pressure_hpa_x10", 8000, 11000, "invalid_pressure")
    temperature = _require_range(
        temperature_c_x10, "temperature_c_x10", -600, 600, "invalid_temperature"
    )
    visibility = validate.require_non_negative(
        _require_int(visibility_m, "visibility_m"), "visibility_m"
    )
    clean_notes = validate.require_text(notes, "notes", max_length=1000) if notes.strip() else ""
    stamp = observed.strftime(_DATETIME_FORMAT)
    with store.write_transaction(conn):
        clash = store.fetch_first(
            conn, "SELECT id FROM weather_readings WHERE observed_at = ?", (stamp,)
        )
        if clash is not None:
            raise ConflictError("duplicate_weather_reading", f"a reading already exists at {stamp}")
        reading_id = store.insert_row(
            conn,
            "INSERT INTO weather_readings (observed_at, wind_knots, gust_knots, "
            "direction_deg, pressure_hpa_x10, temperature_c_x10, visibility_m, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                stamp,
                wind,
                gust,
                direction,
                pressure,
                temperature,
                visibility,
                clean_notes,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "record", "weather_reading", reading_id, f"{stamp} wind {wind}kn")
    return get_reading(conn, reading_id)


def get_reading(conn: sqlite3.Connection, reading_id: int) -> dict[str, object]:
    """One reading by id."""
    return store.fetch_by_id(
        conn,
        "SELECT * FROM weather_readings WHERE id = ?",
        reading_id,
        "reading_id",
        "weather_reading",
    )


def list_readings(
    conn: sqlite3.Connection,
    *,
    from_at: str = "",
    to_at: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Readings oldest first, optionally bounded inclusively by minute."""
    store.require_list_options(limit)
    start = parse_datetime(from_at, "from_at") if from_at else None
    end = parse_datetime(to_at, "to_at") if to_at else None
    if start is not None and end is not None and end < start:
        raise ValidationError("invalid_interval", "to_at cannot be before from_at")
    return store.fetch_all(
        conn,
        "SELECT * FROM weather_readings "
        "WHERE (? = '' OR observed_at >= ?) AND (? = '' OR observed_at <= ?) "
        "ORDER BY observed_at, id LIMIT ?",
        (
            start.strftime(_DATETIME_FORMAT) if start else "",
            start.strftime(_DATETIME_FORMAT) if start else "",
            end.strftime(_DATETIME_FORMAT) if end else "",
            end.strftime(_DATETIME_FORMAT) if end else "",
            limit,
        ),
    )


def _day_aggregate(conn: sqlite3.Connection, day: date) -> dict[str, object]:
    rows = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS reading_count, MIN(wind_knots) AS min_wind_knots, "
        "MAX(wind_knots) AS max_wind_knots, SUM(wind_knots) AS wind_sum, "
        "MAX(gust_knots) AS max_gust_knots, "
        "MIN(pressure_hpa_x10) AS min_pressure_hpa_x10, "
        "MAX(pressure_hpa_x10) AS max_pressure_hpa_x10, "
        "SUM(pressure_hpa_x10) AS pressure_sum, "
        "MIN(temperature_c_x10) AS min_temperature_c_x10, "
        "MAX(temperature_c_x10) AS max_temperature_c_x10, "
        "MIN(visibility_m) AS min_visibility_m "
        "FROM weather_readings WHERE substr(observed_at, 1, 10) = ?",
        (day.isoformat(),),
    )
    # An aggregate without GROUP BY always returns exactly one row.
    return rows[0]


def _average(total: object, count: int, scale: int) -> int | None:
    """Mean times ``scale``, rounded half up with exact integer arithmetic.

    Wind is stored whole, so its average is scaled by ten; pressure is
    already stored in tenths, so its average keeps scale one.
    """
    if count == 0:
        return None
    return (store.as_int(total) * scale * 2 + count) // (2 * count)


def daily_summary(conn: sqlite3.Connection, day: date) -> dict[str, object]:
    """One day's extremes plus the pressure trend against the day before.

    The trend compares average pressure with the previous day's average:
    a move over 1.0 hPa is rising or falling, anything smaller is steady,
    and a missing day on either side is ``no_data`` rather than a guess.
    """
    checked = _require_day(day, "day")
    today = _day_aggregate(conn, checked)
    count = store.as_int(today["reading_count"])
    average_pressure = _average(today["pressure_sum"], count, 1)
    previous = _day_aggregate(conn, checked - timedelta(days=1))
    previous_count = store.as_int(previous["reading_count"])
    previous_average = _average(previous["pressure_sum"], previous_count, 1)
    if average_pressure is None or previous_average is None:
        delta: int | None = None
        trend = "no_data"
    else:
        delta = average_pressure - previous_average
        if delta > _TREND_THRESHOLD_X10:
            trend = "rising"
        elif delta < -_TREND_THRESHOLD_X10:
            trend = "falling"
        else:
            trend = "steady"
    return {
        "date": checked.isoformat(),
        "reading_count": count,
        "min_wind_knots": today["min_wind_knots"],
        "max_wind_knots": today["max_wind_knots"],
        "average_wind_knots_x10": _average(today["wind_sum"], count, 10),
        "max_gust_knots": today["max_gust_knots"],
        "min_pressure_hpa_x10": today["min_pressure_hpa_x10"],
        "max_pressure_hpa_x10": today["max_pressure_hpa_x10"],
        "average_pressure_hpa_x10": average_pressure,
        "pressure_trend": trend,
        "pressure_delta_hpa_x10": delta,
        "min_temperature_c_x10": today["min_temperature_c_x10"],
        "max_temperature_c_x10": today["max_temperature_c_x10"],
        "min_visibility_m": today["min_visibility_m"],
    }


def gale_days(conn: sqlite3.Connection, month: str) -> list[dict[str, object]]:
    """Days in ``month`` (YYYY-MM) whose strongest gust reached gale force."""
    first = validate.parse_date(f"{month.strip()}-01", "month")
    if first.strftime("%Y-%m") != month.strip():
        raise ValidationError("invalid_month", f"month must be YYYY-MM: {month!r}")
    return store.fetch_all(
        conn,
        "SELECT substr(observed_at, 1, 10) AS date, COUNT(*) AS reading_count, "
        "MAX(gust_knots) AS max_gust_knots FROM weather_readings "
        "WHERE substr(observed_at, 1, 7) = ? "
        "GROUP BY date HAVING MAX(gust_knots) >= ? ORDER BY date",
        (month.strip(), GALE_GUST_KNOTS),
    )


def weather_report(conn: sqlite3.Connection, today: date | None = None) -> dict[str, object]:
    """Extremes over the last 30 days, today included."""
    end = _require_day(today, "today") if today is not None else date.today()
    start = end - timedelta(days=29)
    rows = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS reading_count, MAX(wind_knots) AS max_wind_knots, "
        "MAX(gust_knots) AS max_gust_knots, "
        "MIN(pressure_hpa_x10) AS min_pressure_hpa_x10, "
        "MAX(pressure_hpa_x10) AS max_pressure_hpa_x10, "
        "MIN(temperature_c_x10) AS min_temperature_c_x10, "
        "MAX(temperature_c_x10) AS max_temperature_c_x10, "
        "MIN(visibility_m) AS min_visibility_m "
        "FROM weather_readings WHERE substr(observed_at, 1, 10) BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    )
    summary = rows[0]
    gale_count = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM (SELECT substr(observed_at, 1, 10) AS day "
        "FROM weather_readings WHERE substr(observed_at, 1, 10) BETWEEN ? AND ? "
        "GROUP BY day HAVING MAX(gust_knots) >= ?)",
        (start.isoformat(), end.isoformat(), GALE_GUST_KNOTS),
    )
    return {
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "reading_count": summary["reading_count"],
        "max_wind_knots": summary["max_wind_knots"],
        "max_gust_knots": summary["max_gust_knots"],
        "gale_days": gale_count,
        "min_pressure_hpa_x10": summary["min_pressure_hpa_x10"],
        "max_pressure_hpa_x10": summary["max_pressure_hpa_x10"],
        "min_temperature_c_x10": summary["min_temperature_c_x10"],
        "max_temperature_c_x10": summary["max_temperature_c_x10"],
        "min_visibility_m": summary["min_visibility_m"],
    }
