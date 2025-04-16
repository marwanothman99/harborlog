"""Helipad reads: pad and booking queries, weather check, report.

The write side (registering pads, booking, landing, departing,
invoicing) lives in ``helipads``; the shared selects, figures and
weather-limit helpers live here so both sides use one definition.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import jobs_common, store, validate, window_common
from moorwise.errors import ValidationError

PAD_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "landed", "departed", "cancelled")
MAX_DURATION_MINUTES = 24 * 60
MAX_PASSENGERS = 30

_PAD_SELECT = "SELECT * FROM helipads"
_BOOKING_SELECT = (
    "SELECT b.*, p.code AS pad_code, p.name AS pad_name, "
    "p.max_weight_kg AS pad_max_weight_kg, "
    "p.max_wind_knots AS pad_max_wind_knots, "
    "p.max_gust_knots AS pad_max_gust_knots, "
    "p.min_visibility_m AS pad_min_visibility_m, "
    "cu.name AS customer_name FROM helipad_bookings b "
    "JOIN helipads p ON p.id = b.pad_id "
    "JOIN customers cu ON cu.id = b.customer_id"
)


def _started_hours(minutes: int) -> int:
    return max(1, -(-minutes // 60))


def _with_booking_figures(booking: dict[str, object]) -> dict[str, object]:
    weight = store.as_int(booking["aircraft_weight_kg"])
    capacity = store.as_int(booking["pad_max_weight_kg"])
    booking["load_basis_points"] = weight * 10000 // capacity
    booking["booked_hours"] = _started_hours(store.as_int(booking["duration_minutes"]))
    booking["quote_cents"] = store.as_int(booking["landing_cents"]) + (
        store.as_int(booking["booked_hours"]) * store.as_int(booking["hourly_cents"])
    )
    return booking


def _require_weather(wind_knots: int, gust_knots: int, visibility_m: int) -> None:
    for value, field in (
        (wind_knots, "wind_knots"),
        (gust_knots, "gust_knots"),
        (visibility_m, "visibility_m"),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError("invalid_integer", f"{field} must be an integer")
        validate.require_non_negative(value, field)
    if gust_knots < wind_knots:
        raise ValidationError(
            "gust_below_wind", f"gust_knots {gust_knots} cannot be below wind_knots {wind_knots}"
        )


def _weather_reasons(
    pad: dict[str, object], wind_knots: int, gust_knots: int, visibility_m: int
) -> list[str]:
    reasons = []
    if wind_knots > store.as_int(pad["max_wind_knots"]):
        reasons.append(f"wind {wind_knots}kn over the {pad['max_wind_knots']}kn limit")
    if gust_knots > store.as_int(pad["max_gust_knots"]):
        reasons.append(f"gust {gust_knots}kn over the {pad['max_gust_knots']}kn limit")
    if visibility_m < store.as_int(pad["min_visibility_m"]):
        reasons.append(f"visibility {visibility_m}m under the {pad['min_visibility_m']}m minimum")
    return reasons


def get_pad(conn: sqlite3.Connection, pad_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, _PAD_SELECT + " WHERE id = ?", pad_id, "pad_id", "helipad")


def list_pads(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    return window_common.list_by_status(conn, "helipads", PAD_STATUSES, status=status, limit=limit)


def weather_check(
    conn: sqlite3.Connection,
    pad_id: int,
    *,
    wind_knots: int,
    gust_knots: int,
    visibility_m: int,
) -> dict[str, object]:
    """Would these conditions allow a landing on this pad right now?"""
    _require_weather(wind_knots, gust_knots, visibility_m)
    pad = get_pad(conn, pad_id)
    reasons = _weather_reasons(pad, wind_knots, gust_knots, visibility_m)
    if pad["status"] != "available":
        reasons.append(f"helipad {pad['code']} is {pad['status']}")
    return {
        "pad_id": pad_id,
        "pad_code": str(pad["code"]),
        "wind_knots": wind_knots,
        "gust_knots": gust_knots,
        "visibility_m": visibility_m,
        "ok": not reasons,
        "reasons": reasons,
    }


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    found = jobs_common.get_record(
        conn, _BOOKING_SELECT, booking_id, "booking_id", "helipad_booking", alias="b"
    )
    return _with_booking_figures(found)


def list_bookings(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    pad_id: int = 0,
    customer_id: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    for value, field in ((pad_id, "pad_id"), (customer_id, "customer_id")):
        if value:
            validate.require_positive(value, field)
    rows = jobs_common.list_filtered(
        conn,
        _BOOKING_SELECT,
        [("b.status", status), ("b.pad_id", pad_id), ("b.customer_id", customer_id)],
        "b.starts_at, b.id",
        limit,
    )
    return [_with_booking_figures(row) for row in rows]


def booking_quote(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    """The frozen quote: landing fee plus booked started hours."""
    booking = get_booking(conn, booking_id)
    return {
        "booking_id": store.as_int(booking["id"]),
        "pad_code": str(booking["pad_code"]),
        "aircraft_registration": str(booking["aircraft_registration"]),
        "aircraft_weight_kg": store.as_int(booking["aircraft_weight_kg"]),
        "load_basis_points": store.as_int(booking["load_basis_points"]),
        "booked_hours": store.as_int(booking["booked_hours"]),
        "landing_cents": store.as_int(booking["landing_cents"]),
        "hourly_cents": store.as_int(booking["hourly_cents"]),
        "quote_cents": store.as_int(booking["quote_cents"]),
    }


def overdue_bookings(
    conn: sqlite3.Connection, now: datetime | None = None
) -> list[dict[str, object]]:
    """Booked slots already ended and aircraft still on the pad."""
    moment = now or datetime.now().replace(second=0, microsecond=0)
    if not isinstance(moment, datetime):
        raise ValidationError("invalid_datetime", "now must be a datetime")
    rows = store.fetch_all(
        conn,
        _BOOKING_SELECT + " WHERE b.status IN ('booked', 'landed') AND b.ends_at < ? "
        "ORDER BY b.starts_at, b.id",
        (moment.strftime("%Y-%m-%dT%H:%M"),),
    )
    return [_with_booking_figures(row) for row in rows]


def helipad_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Pads and bookings by status, landings, overstay, revenue."""
    by_pad = store.fetch_all(
        conn,
        "SELECT p.code, p.max_weight_kg, p.status, COUNT(b.id) AS bookings, "
        "COALESCE(SUM(CASE WHEN b.status = 'departed' THEN 1 END), 0) AS landings, "
        "COALESCE(SUM(b.overstay_minutes), 0) AS overstay_minutes, "
        "COALESCE(SUM(CASE WHEN b.status IN ('booked', 'landed') "
        "THEN b.landing_cents + ((b.duration_minutes + 59) / 60) "
        "* b.hourly_cents END), 0) AS pipeline_quote_cents "
        "FROM helipads p LEFT JOIN helipad_bookings b ON b.pad_id = p.id "
        "GROUP BY p.id ORDER BY p.code",
        (),
    )
    return {
        "pads_by_status": store.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM helipads GROUP BY status", PAD_STATUSES
        ),
        "bookings_by_status": jobs_common.status_counts(conn, "helipad_bookings", BOOKING_STATUSES),
        "landings": jobs_common.aggregate(
            conn, "helipad_bookings", "COUNT(*)", "WHERE status = 'departed'"
        ),
        "passengers_carried": jobs_common.aggregate(
            conn,
            "helipad_bookings",
            "COALESCE(SUM(passengers), 0)",
            "WHERE status = 'departed'",
        ),
        "overstay_minutes": jobs_common.aggregate(
            conn, "helipad_bookings", "COALESCE(SUM(overstay_minutes), 0)"
        ),
        "pipeline_quote_cents": jobs_common.aggregate(
            conn,
            "helipad_bookings",
            "COALESCE(SUM(landing_cents + ((duration_minutes + 59) / 60) " "* hourly_cents), 0)",
            "WHERE status IN ('booked', 'landed')",
        ),
        "invoiced_bookings": jobs_common.invoiced_count(conn, "helipad_bookings"),
        "invoiced_revenue_cents": jobs_common.invoiced_revenue(conn, "helipad_bookings"),
        "by_pad": by_pad,
    }
