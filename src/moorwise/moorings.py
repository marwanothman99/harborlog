"""Swing moorings: inspection-gated stays in the mooring field.

A mooring may only be booked when its ground tackle was inspected within
the year before the stay starts; an uninspected mooring is treated as
overdue, never assumed sound. Stays are half-open ``[starts_on, ends_on)``
like berth reservations, so the departure day is free for the next vessel.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise import storage_catalog, storage_common, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.pricing import discount_percent
from moorwise.registry import get_vessel

MOORING_STATUSES = ("available", "maintenance", "closed")
STAY_STATUSES = ("booked", "occupied", "completed", "cancelled")
INSPECTION_VALID_DAYS = 365


def create_mooring(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    max_weight_kg: int,
    nightly_cents: int,
    last_inspected_on: str = "",
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(max_length_cm, "max_length_cm")
    validate.require_positive(max_weight_kg, "max_weight_kg")
    validate.require_non_negative(nightly_cents, "nightly_cents")
    inspected = (
        validate.parse_date(last_inspected_on, "last_inspected_on").isoformat()
        if last_inspected_on
        else None
    )
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.MOORINGS,
        clean_code,
        "duplicate_mooring_code",
        ("code", "max_length_cm", "max_weight_kg", "nightly_cents", "last_inspected_on"),
        (clean_code, max_length_cm, max_weight_kg, nightly_cents, inspected),
        get_mooring,
    )


def get_mooring(conn: sqlite3.Connection, mooring_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(conn, storage_common.MOORINGS, mooring_id)


def list_moorings(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", MOORING_STATUSES))
    return storage_catalog.list_resources(
        conn, storage_common.MOORINGS, limit, [("status", status, "")]
    )


def record_inspection(
    conn: sqlite3.Connection,
    actor: str,
    mooring_id: int,
    inspected_on: str,
    today: date | None = None,
) -> dict[str, object]:
    inspected = validate.parse_date(inspected_on, "inspected_on")
    if inspected > (today or date.today()):
        raise ValidationError(
            "inspection_in_future", f"inspection date {inspected_on} is in the future"
        )
    with store.write_transaction(conn):
        get_mooring(conn, mooring_id)
        conn.execute(
            "UPDATE moorings SET last_inspected_on = ? WHERE id = ?",
            (inspected.isoformat(), mooring_id),
        )
        store.audit(conn, actor, "inspect", "mooring", mooring_id, inspected.isoformat())
    return get_mooring(conn, mooring_id)


def set_mooring_status(
    conn: sqlite3.Connection,
    actor: str,
    mooring_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.MOORINGS, mooring_id, status, get_mooring, today
    )


def book_mooring(
    conn: sqlite3.Connection,
    actor: str,
    *,
    mooring_id: int,
    vessel_id: int,
    vessel_weight_kg: int,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    start, end = storage_common.parse_window(starts_on, ends_on)
    validate.require_positive(vessel_weight_kg, "vessel_weight_kg")
    with store.write_transaction(conn):
        mooring = get_mooring(conn, mooring_id)
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        store.require_state(
            mooring, "available", "mooring_not_available", "mooring", mooring["code"]
        )
        if store.as_int(vessel["length_cm"]) > store.as_int(mooring["max_length_cm"]):
            raise ValidationError(
                "vessel_too_long",
                f"vessel is {vessel['length_cm']}cm; mooring {mooring['code']} "
                f"takes at most {mooring['max_length_cm']}cm",
            )
        if vessel_weight_kg > store.as_int(mooring["max_weight_kg"]):
            raise ValidationError(
                "vessel_too_heavy",
                f"vessel weighs {vessel_weight_kg}kg; mooring {mooring['code']} "
                f"takes at most {mooring['max_weight_kg']}kg",
            )
        inspected_raw = mooring["last_inspected_on"]
        if (
            inspected_raw is None
            or (start - date.fromisoformat(str(inspected_raw))).days > INSPECTION_VALID_DAYS
        ):
            raise StateError(
                "mooring_inspection_overdue",
                f"mooring {mooring['code']} was last inspected "
                f"{inspected_raw or 'never'}; stays starting {starts_on} need an "
                f"inspection within {INSPECTION_VALID_DAYS} days",
            )
        storage_common.require_window_free(
            conn,
            storage_common.MOORINGS,
            mooring_id,
            start,
            end,
            "mooring_occupied",
            f"mooring {mooring['code']} is already promised for that window",
            limit_one=True,
        )
        nights = (end - start).days
        subtotal = nights * store.as_int(mooring["nightly_cents"])
        quoted = subtotal - subtotal * discount_percent(nights) // 100
        stay_id = store.insert_row(
            conn,
            "INSERT INTO mooring_stays (mooring_id, vessel_id, starts_on, "
            "ends_on, status, quoted_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?)",
            (mooring_id, vessel_id, start.isoformat(), end.isoformat(), quoted, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "book",
            "mooring_stay",
            stay_id,
            f"mooring {mooring['code']} {starts_on}..{ends_on} quoted {quoted} cents",
        )
    return get_stay(conn, stay_id)


_STAY_SELECT = (
    "SELECT s.*, m.code AS mooring_code, v.name AS vessel_name, "
    "v.customer_id AS customer_id FROM mooring_stays s "
    "JOIN moorings m ON m.id = s.mooring_id "
    "JOIN vessels v ON v.id = s.vessel_id "
)
_STAY_LIST_SELECT = (
    "SELECT s.*, m.code AS mooring_code, v.name AS vessel_name "
    "FROM mooring_stays s JOIN moorings m ON m.id = s.mooring_id "
    "JOIN vessels v ON v.id = s.vessel_id "
)


def get_stay(conn: sqlite3.Connection, stay_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(conn, _STAY_SELECT, "s", stay_id, "stay_id", "mooring_stay")


def list_stays(
    conn: sqlite3.Connection,
    *,
    mooring_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", STAY_STATUSES))
    return storage_catalog.list_bookings(
        conn,
        _STAY_LIST_SELECT,
        [("s.mooring_id", mooring_id), ("s.status", status)],
        "s.starts_on, s.id",
        limit,
    )


def transition_stay(
    conn: sqlite3.Connection, actor: str, stay_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", STAY_STATUSES)
    allowed = {
        "occupied": ("booked",),
        "completed": ("occupied",),
        "cancelled": ("booked",),
        "booked": (),
    }[target]
    return storage_common.transition(
        conn,
        actor,
        "mooring_stays",
        stay_id,
        target,
        get_stay,
        allowed,
        "invalid_stay_transition",
        "mooring stay",
    )


def moorings_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Field occupancy today, plus inspections falling due within 60 days."""
    moorings = list_moorings(conn, limit=100_000)
    occupied = store.fetch_count(
        conn,
        "SELECT COUNT(DISTINCT mooring_id) FROM mooring_stays "
        "WHERE status IN ('booked', 'occupied') "
        "AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    )
    horizon = today + timedelta(days=60)
    due: list[dict[str, object]] = []
    for mooring in moorings:
        raw = mooring["last_inspected_on"]
        due_on = (
            None
            if raw is None
            else date.fromisoformat(str(raw)) + timedelta(days=INSPECTION_VALID_DAYS)
        )
        if due_on is None or due_on <= horizon:
            due.append(
                {
                    "mooring_id": mooring["id"],
                    "code": mooring["code"],
                    "last_inspected_on": raw,
                    "inspection_due_on": due_on.isoformat() if due_on else None,
                    "overdue": due_on is None or due_on < today,
                }
            )
    return {
        "as_of": today.isoformat(),
        "moorings_total": len(moorings),
        "occupied_today": occupied,
        "available_today": sum(1 for m in moorings if m["status"] == "available") - occupied,
        "inspections_due": due,
    }
