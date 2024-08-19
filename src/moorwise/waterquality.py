"""Harbour water quality samples and compliance reporting.

Measurements are stored exactly as taken, in scaled integers where a
decimal would otherwise appear: pH in hundredths (720 means 7.20),
dissolved oxygen and turbidity in tenths, temperature in tenths of a
degree Celsius, and E. coli as a plain colony count per 100 ml.

A sample is compliant when all three regulated measures sit inside
their limits -- pH 6.50 to 8.50, dissolved oxygen at least 5.0 mg/L,
E. coli at most 500 cfu -- with the boundary values themselves passing.
Turbidity and temperature are recorded and averaged but carry no limit,
so they never make a sample noncompliant on their own. Nothing is
interpolated: a month with no samples reports ``None`` averages and a
``None`` compliance rate rather than a fabricated clean bill.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping

from moorwise import store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ValidationError

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS water_samples (
    id INTEGER PRIMARY KEY,
    sampled_at TEXT NOT NULL,
    location TEXT NOT NULL,
    ph_x100 INTEGER NOT NULL CHECK (ph_x100 BETWEEN 0 AND 1400),
    dissolved_oxygen_x10 INTEGER NOT NULL CHECK (dissolved_oxygen_x10 >= 0),
    turbidity_ntu_x10 INTEGER NOT NULL CHECK (turbidity_ntu_x10 >= 0),
    ecoli_cfu INTEGER NOT NULL CHECK (ecoli_cfu >= 0),
    temperature_c_x10 INTEGER NOT NULL
        CHECK (temperature_c_x10 BETWEEN -600 AND 600),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS water_samples_sampled_at
    ON water_samples (sampled_at);
CREATE INDEX IF NOT EXISTS water_samples_location_sampled
    ON water_samples (location, sampled_at);
"""

PH_MIN_X100 = 650
PH_MAX_X100 = 850
DISSOLVED_OXYGEN_MIN_X10 = 50
ECOLI_MAX_CFU = 500

_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"
# The compliance predicate, shared by the monthly counts and the alerts
# query so the SQL and compliance() can never drift apart in meaning.
_COMPLIANT_SQL = "(ph_x100 BETWEEN ? AND ? AND dissolved_oxygen_x10 >= ? AND ecoli_cfu <= ?)"
_COMPLIANT_PARAMS = (PH_MIN_X100, PH_MAX_X100, DISSOLVED_OXYGEN_MIN_X10, ECOLI_MAX_CFU)
# _COMPLIANT_SQL is a fixed internal fragment; every value is bound.
_MONTHLY_SQL = (
    "SELECT COUNT(*) AS sample_count, SUM(ph_x100) AS ph_sum, "  # noqa: S608
    "SUM(dissolved_oxygen_x10) AS oxygen_sum, "
    "SUM(turbidity_ntu_x10) AS turbidity_sum, SUM(ecoli_cfu) AS ecoli_sum, "
    "SUM(temperature_c_x10) AS temperature_sum, "
    f"SUM(CASE WHEN {_COMPLIANT_SQL} THEN 1 ELSE 0 END) AS compliant_count "
    "FROM water_samples WHERE substr(sampled_at, 1, 7) = ?"
)
_MONTHLY_BY_LOCATION_SQL = (
    "SELECT location, COUNT(*) AS sample_count, "  # noqa: S608
    f"SUM(CASE WHEN {_COMPLIANT_SQL} THEN 1 ELSE 0 END) AS compliant_count "
    "FROM water_samples WHERE substr(sampled_at, 1, 7) = ? "
    "GROUP BY location ORDER BY location"
)
_ALERTS_SQL = (
    f"SELECT * FROM water_samples WHERE NOT {_COMPLIANT_SQL} "  # noqa: S608
    "ORDER BY sampled_at DESC, id DESC LIMIT ?"
)


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _require_range(value: int, field: str, low: int, high: int, code: str) -> int:
    checked = _require_int(value, field)
    if not low <= checked <= high:
        raise ValidationError(code, f"{field} must be between {low} and {high}")
    return checked


def _require_non_negative(value: int, field: str) -> int:
    return validate.require_non_negative(_require_int(value, field), field)


def compliance(sample: Mapping[str, object]) -> dict[str, object]:
    """Compliance flags for one sample row; boundaries pass.

    Pure: takes any mapping carrying the three regulated measures, so a
    caller can check a sample before recording it as well as after.
    """
    ph = store.as_int(sample.get("ph_x100"))
    oxygen = store.as_int(sample.get("dissolved_oxygen_x10"))
    ecoli = store.as_int(sample.get("ecoli_cfu"))
    ph_ok = PH_MIN_X100 <= ph <= PH_MAX_X100
    oxygen_ok = oxygen >= DISSOLVED_OXYGEN_MIN_X10
    ecoli_ok = ecoli <= ECOLI_MAX_CFU
    violations: list[str] = []
    if not ph_ok:
        violations.append("ph_out_of_range")
    if not oxygen_ok:
        violations.append("dissolved_oxygen_low")
    if not ecoli_ok:
        violations.append("ecoli_high")
    return {
        "ph_ok": ph_ok,
        "dissolved_oxygen_ok": oxygen_ok,
        "ecoli_ok": ecoli_ok,
        "compliant": ph_ok and oxygen_ok and ecoli_ok,
        "violations": violations,
    }


def _with_compliance(sample: dict[str, object]) -> dict[str, object]:
    return {**sample, "compliance": compliance(sample)}


def record_sample(
    conn: sqlite3.Connection,
    actor: str,
    *,
    sampled_at: str,
    location: str,
    ph_x100: int,
    dissolved_oxygen_x10: int,
    turbidity_ntu_x10: int,
    ecoli_cfu: int,
    temperature_c_x10: int,
) -> dict[str, object]:
    """Record one sample exactly as measured; out-of-limit is data, not an error."""
    sampled = parse_datetime(sampled_at, "sampled_at")
    clean_location = validate.require_text(location, "location", max_length=120)
    ph = _require_range(ph_x100, "ph_x100", 0, 1400, "invalid_ph")
    oxygen = _require_non_negative(dissolved_oxygen_x10, "dissolved_oxygen_x10")
    turbidity = _require_non_negative(turbidity_ntu_x10, "turbidity_ntu_x10")
    ecoli = _require_non_negative(ecoli_cfu, "ecoli_cfu")
    temperature = _require_range(
        temperature_c_x10, "temperature_c_x10", -600, 600, "invalid_temperature"
    )
    stamp = sampled.strftime(_DATETIME_FORMAT)
    with store.write_transaction(conn):
        sample_id = store.insert_row(
            conn,
            "INSERT INTO water_samples (sampled_at, location, ph_x100, "
            "dissolved_oxygen_x10, turbidity_ntu_x10, ecoli_cfu, "
            "temperature_c_x10, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                stamp,
                clean_location,
                ph,
                oxygen,
                turbidity,
                ecoli,
                temperature,
                store.utc_now(),
            ),
        )
        verdict = compliance({"ph_x100": ph, "dissolved_oxygen_x10": oxygen, "ecoli_cfu": ecoli})
        state = "compliant" if verdict["compliant"] else "noncompliant"
        store.audit(
            conn, actor, "record", "water_sample", sample_id, f"{stamp} {clean_location} {state}"
        )
    return get_sample(conn, sample_id)


def get_sample(conn: sqlite3.Connection, sample_id: int) -> dict[str, object]:
    """One sample by id, with its compliance flags."""
    sample = store.fetch_by_id(
        conn,
        "SELECT * FROM water_samples WHERE id = ?",
        sample_id,
        "sample_id",
        "water_sample",
    )
    return _with_compliance(sample)


def list_samples(
    conn: sqlite3.Connection,
    *,
    location: str = "",
    from_at: str = "",
    to_at: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Samples oldest first, optionally filtered by location and minute bounds."""
    store.require_list_options(limit)
    start = parse_datetime(from_at, "from_at") if from_at else None
    end = parse_datetime(to_at, "to_at") if to_at else None
    if start is not None and end is not None and end < start:
        raise ValidationError("invalid_interval", "to_at cannot be before from_at")
    start_stamp = start.strftime(_DATETIME_FORMAT) if start else ""
    end_stamp = end.strftime(_DATETIME_FORMAT) if end else ""
    rows = store.fetch_all(
        conn,
        "SELECT * FROM water_samples "
        "WHERE (? = '' OR location = ?) "
        "AND (? = '' OR sampled_at >= ?) AND (? = '' OR sampled_at <= ?) "
        "ORDER BY sampled_at, id LIMIT ?",
        (location, location, start_stamp, start_stamp, end_stamp, end_stamp, limit),
    )
    return [_with_compliance(row) for row in rows]


def _average(total: object, count: int) -> int | None:
    """Mean of a scaled-integer column, rounded half up exactly.

    Sums can be negative (temperature), so the rounding is done on the
    absolute value and the sign reapplied: -12.5 averages to -13, the
    mirror of 12.5 averaging to 13.
    """
    if count == 0:
        return None
    summed = store.as_int(total)
    magnitude = (abs(summed) * 2 + count) // (2 * count)
    return magnitude if summed >= 0 else -magnitude


def _basis_points(part: int, whole: int) -> int | None:
    """Floored share in basis points, or None when there is nothing to share."""
    if whole == 0:
        return None
    return part * 10000 // whole


def _require_month(month: str) -> str:
    try:
        first = validate.parse_date(f"{month.strip()}-01", "month")
    except ValidationError:
        raise ValidationError("invalid_month", f"month must be YYYY-MM: {month!r}") from None
    if first.strftime("%Y-%m") != month.strip():
        raise ValidationError("invalid_month", f"month must be YYYY-MM: {month!r}")
    return month.strip()


def monthly_report(conn: sqlite3.Connection, month: str) -> dict[str, object]:
    """One month's averages and compliance rate, overall and by location."""
    checked = _require_month(month)
    rows = store.fetch_all(conn, _MONTHLY_SQL, (*_COMPLIANT_PARAMS, checked))
    # An aggregate without GROUP BY always returns exactly one row.
    summary = rows[0]
    count = store.as_int(summary["sample_count"])
    compliant = store.as_int(summary["compliant_count"]) if count else 0
    by_location = []
    for row in store.fetch_all(conn, _MONTHLY_BY_LOCATION_SQL, (*_COMPLIANT_PARAMS, checked)):
        location_count = store.as_int(row["sample_count"])
        location_compliant = store.as_int(row["compliant_count"])
        by_location.append(
            {
                "location": row["location"],
                "sample_count": location_count,
                "compliant_count": location_compliant,
                "compliant_basis_points": _basis_points(location_compliant, location_count),
            }
        )
    return {
        "month": checked,
        "sample_count": count,
        "average_ph_x100": _average(summary["ph_sum"], count),
        "average_dissolved_oxygen_x10": _average(summary["oxygen_sum"], count),
        "average_turbidity_ntu_x10": _average(summary["turbidity_sum"], count),
        "average_ecoli_cfu": _average(summary["ecoli_sum"], count),
        "average_temperature_c_x10": _average(summary["temperature_sum"], count),
        "compliant_count": compliant,
        "noncompliant_count": count - compliant,
        "compliant_basis_points": _basis_points(compliant, count),
        "by_location": by_location,
    }


def alerts(conn: sqlite3.Connection, *, limit: int = 20) -> list[dict[str, object]]:
    """The latest noncompliant samples, newest first, with their violations."""
    store.require_list_options(limit)
    rows = store.fetch_all(conn, _ALERTS_SQL, (*_COMPLIANT_PARAMS, limit))
    return [_with_compliance(row) for row in rows]
