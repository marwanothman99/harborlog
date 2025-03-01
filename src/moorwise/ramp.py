"""Boat ramp launch permits: lanes, timed slots and vehicle permits.

A lane is one physical ramp lane with a maximum boat length and a
per-launch fee. A slot is a timed launch window on one lane with a
fixed vehicle capacity; slots on a lane may touch but never overlap.
A permit books one vehicle (by normalised plate) and boat into one
slot for one customer, snapshotting the lane fee at booking time so
repricing a lane never rewrites permits already sold.

Capacity is counted over permits still holding a place (``booked``,
``checked_in`` and ``launched``); cancelling frees the place at once
and a permit that does not fit whole is refused whole. One plate may
hold only one live permit per slot. A permit is checked in, then
launched; only a launched permit may be invoiced, once, at its
snapshotted fee. Cancelling a slot cancels every permit still booked
or checked in on it, since none of them can launch there.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from moorwise import billing, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

LANE_STATUSES = ("available", "maintenance", "closed")
SLOT_STATUSES = ("scheduled", "cancelled")
PERMIT_STATUSES = ("booked", "checked_in", "launched", "cancelled")
MAX_PLATE_LENGTH = 16
_DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _normalise_plate(plate: str) -> str:
    normalised = "".join(plate.split()).upper()
    if not normalised:
        raise ValidationError("plate_required", "a launch permit requires a plate")
    if len(normalised) > MAX_PLATE_LENGTH:
        raise ValidationError(
            "plate_too_long", f"plate must be at most {MAX_PLATE_LENGTH} characters"
        )
    return normalised


def create_lane(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    max_length_cm: int,
    fee_cents: int,
) -> dict[str, object]:
    """Add one ramp lane; codes are unique, stored upper-case."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name")
    validate.require_positive(max_length_cm, "max_length_cm")
    validate.require_non_negative(fee_cents, "fee_cents")
    with store.write_transaction(conn):
        clash = store.fetch_first(conn, "SELECT id FROM ramp_lanes WHERE code = ?", (clean_code,))
        if clash is not None:
            raise ConflictError(
                "duplicate_ramp_lane", f"ramp lane {clash[0]} already uses code {clean_code}"
            )
        lane_id = store.insert_row(
            conn,
            "INSERT INTO ramp_lanes (code, name, max_length_cm, fee_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, 'available', ?)",
            (clean_code, clean_name, max_length_cm, fee_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "ramp_lane", lane_id, clean_code)
    return get_lane(conn, lane_id)


def get_lane(conn: sqlite3.Connection, lane_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM ramp_lanes WHERE id = ?", lane_id, "lane_id", "ramp_lane"
    )


def list_lanes(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", LANE_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM ramp_lanes WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_lane_status(
    conn: sqlite3.Connection,
    actor: str,
    lane_id: int,
    status: str,
    *,
    today: str = "",
) -> dict[str, object]:
    """Move a lane out of service only with no future live slots."""
    validate.require_choice(status, "status", LANE_STATUSES)
    moment = (
        parse_datetime(today, "today").strftime(_DATETIME_FORMAT)
        if today
        else datetime.now().strftime(_DATETIME_FORMAT)
    )
    with store.write_transaction(conn):
        lane = get_lane(conn, lane_id)
        if status != "available" and lane["status"] == "available":
            future = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM ramp_slots WHERE lane_id = ? "
                "AND status = 'scheduled' AND ends_at > ?",
                (lane_id, moment),
            )
            if future:
                raise StateError(
                    "ramp_lane_has_future_slots",
                    f"ramp lane {lane_id} has {future} future slot(s); "
                    "cancel them before taking it out of service",
                )
        conn.execute("UPDATE ramp_lanes SET status = ? WHERE id = ?", (status, lane_id))
        store.audit(conn, actor, "status", "ramp_lane", lane_id, status)
    return get_lane(conn, lane_id)


def schedule_slot(
    conn: sqlite3.Connection,
    actor: str,
    *,
    lane_id: int,
    starts_at: str,
    ends_at: str,
    capacity: int,
) -> dict[str, object]:
    """Schedule one launch window on an available lane.

    Windows on a lane are half-open: a slot ending at 10:00 and the
    next starting at 10:00 share no minute and both may stand.
    """
    starts = parse_datetime(starts_at, "starts_at").strftime(_DATETIME_FORMAT)
    ends = parse_datetime(ends_at, "ends_at").strftime(_DATETIME_FORMAT)
    if ends <= starts:
        raise ValidationError(
            "invalid_ramp_slot_window", f"ends_at must be after starts_at ({starts} to {ends})"
        )
    validate.require_positive(capacity, "capacity")
    with store.write_transaction(conn):
        lane = get_lane(conn, lane_id)
        store.require_state(lane, "available", "ramp_lane_not_available", "ramp lane", lane_id)
        clash = store.fetch_first(
            conn,
            "SELECT id FROM ramp_slots WHERE lane_id = ? AND status = 'scheduled' "
            "AND starts_at < ? AND ? < ends_at",
            (lane_id, ends, starts),
        )
        if clash is not None:
            raise ConflictError(
                "ramp_slot_overlap",
                f"slot {clash[0]} already covers part of {starts} to {ends} on lane {lane_id}",
            )
        slot_id = store.insert_row(
            conn,
            "INSERT INTO ramp_slots (lane_id, starts_at, ends_at, capacity, status, created_at) "
            "VALUES (?, ?, ?, ?, 'scheduled', ?)",
            (lane_id, starts, ends, capacity, store.utc_now()),
        )
        store.audit(conn, actor, "schedule", "ramp_slot", slot_id, f"lane {lane_id} {starts}")
    return get_slot(conn, slot_id)


_SLOT_SELECT = (
    "SELECT s.*, l.code AS lane_code, l.status AS lane_status, "
    "(SELECT COUNT(*) FROM ramp_permits p WHERE p.slot_id = s.id "
    "AND p.status IN ('booked', 'checked_in', 'launched')) AS permits_booked, "
    "(SELECT COUNT(*) FROM ramp_permits p WHERE p.slot_id = s.id "
    "AND p.status = 'launched') AS permits_launched, "
    "(SELECT COALESCE(SUM(p.fee_cents), 0) FROM ramp_permits p "
    "WHERE p.slot_id = s.id AND p.status IN ('booked', 'checked_in', 'launched')) "
    "AS revenue_cents "
    "FROM ramp_slots s JOIN ramp_lanes l ON l.id = s.lane_id"
)


def _with_places(slot: dict[str, object]) -> dict[str, object]:
    capacity = store.as_int(slot["capacity"])
    booked = store.as_int(slot["permits_booked"])
    slot["places_available"] = capacity - booked
    slot["occupancy_basis_points"] = booked * 10000 // capacity if capacity else None
    return slot


def get_slot(conn: sqlite3.Connection, slot_id: int) -> dict[str, object]:
    slot = store.fetch_by_id(
        conn, _SLOT_SELECT + " WHERE s.id = ?", slot_id, "slot_id", "ramp_slot"
    )
    return _with_places(slot)


def list_slots(
    conn: sqlite3.Connection,
    *,
    lane_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", SLOT_STATUSES))
    slots = store.fetch_all(
        conn,
        _SLOT_SELECT + " WHERE (? = 0 OR s.lane_id = ?) AND (? = '' OR s.status = ?) "
        "ORDER BY s.starts_at, s.id LIMIT ?",
        (lane_id, lane_id, status, status, limit),
    )
    return [_with_places(slot) for slot in slots]


def cancel_slot(conn: sqlite3.Connection, actor: str, slot_id: int) -> dict[str, object]:
    """Cancel a scheduled slot and its unlaunched permits.

    Launched permits already used the ramp and keep their state; a
    slot with launches may still be cancelled for its remainder.
    """
    with store.write_transaction(conn):
        slot = get_slot(conn, slot_id)
        store.require_state(
            slot, "scheduled", "invalid_ramp_slot_transition", "ramp slot", slot_id, "cancelled"
        )
        held = store.fetch_all(
            conn,
            "SELECT id FROM ramp_permits WHERE slot_id = ? "
            "AND status IN ('booked', 'checked_in') ORDER BY id",
            (slot_id,),
        )
        conn.execute(
            "UPDATE ramp_permits SET status = 'cancelled' WHERE slot_id = ? "
            "AND status IN ('booked', 'checked_in')",
            (slot_id,),
        )
        for permit in held:
            store.audit(
                conn, actor, "cancel", "ramp_permit", store.as_int(permit["id"]), "slot cancelled"
            )
        conn.execute("UPDATE ramp_slots SET status = 'cancelled' WHERE id = ?", (slot_id,))
        store.audit(conn, actor, "cancel", "ramp_slot", slot_id, "cancelled")
    return get_slot(conn, slot_id)


def book_permit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    slot_id: int,
    customer_id: int,
    plate: str,
    boat_length_cm: int,
) -> dict[str, object]:
    """Book one vehicle into a slot at the lane's current fee.

    The customer must be active, the boat must fit the lane, the
    plate must not already hold a live permit on the slot, and the
    slot must still have a place; the count is re-read inside the
    write transaction, so it is the capacity authority.
    """
    clean_plate = _normalise_plate(plate)
    validate.require_positive(boat_length_cm, "boat_length_cm")
    with store.write_transaction(conn):
        slot = get_slot(conn, slot_id)
        store.require_state(slot, "scheduled", "ramp_slot_not_bookable", "ramp slot", slot_id)
        lane = get_lane(conn, store.as_int(slot["lane_id"]))
        store.require_state(
            lane, "available", "ramp_lane_not_available", "ramp lane", store.as_int(lane["id"])
        )
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        max_length = store.as_int(lane["max_length_cm"])
        if boat_length_cm > max_length:
            raise StateError(
                "boat_too_long_for_lane",
                f"boat is {boat_length_cm}cm, lane {lane['code']} takes at most {max_length}cm",
            )
        clash = store.fetch_first(
            conn,
            "SELECT id FROM ramp_permits WHERE slot_id = ? AND plate = ? "
            "AND status IN ('booked', 'checked_in', 'launched')",
            (slot_id, clean_plate),
        )
        if clash is not None:
            raise ConflictError(
                "plate_already_permitted",
                f"plate {clean_plate} already holds permit {clash[0]} on slot {slot_id}",
            )
        held = store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM ramp_permits WHERE slot_id = ? "
            "AND status IN ('booked', 'checked_in', 'launched')",
            (slot_id,),
        )
        capacity = store.as_int(slot["capacity"])
        if held >= capacity:
            raise ConflictError(
                "ramp_slot_full",
                f"slot {slot_id} has {capacity - held} place(s) left, cannot book a permit",
            )
        fee_cents = store.as_int(lane["fee_cents"])
        permit_id = store.insert_row(
            conn,
            "INSERT INTO ramp_permits (slot_id, customer_id, plate, boat_length_cm, "
            "fee_cents, status, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'booked', NULL, ?)",
            (slot_id, customer_id, clean_plate, boat_length_cm, fee_cents, store.utc_now()),
        )
        store.audit(
            conn,
            actor,
            "book",
            "ramp_permit",
            permit_id,
            f"slot {slot_id} {clean_plate} fee {fee_cents}",
        )
    return get_permit(conn, permit_id)


_PERMIT_SELECT = (
    "SELECT p.*, s.starts_at AS starts_at, s.ends_at AS ends_at, "
    "s.status AS slot_status, l.code AS lane_code, c.name AS customer_name "
    "FROM ramp_permits p "
    "JOIN ramp_slots s ON s.id = p.slot_id "
    "JOIN ramp_lanes l ON l.id = s.lane_id "
    "JOIN customers c ON c.id = p.customer_id"
)


def get_permit(conn: sqlite3.Connection, permit_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, _PERMIT_SELECT + " WHERE p.id = ?", permit_id, "permit_id", "ramp_permit"
    )


def list_permits(
    conn: sqlite3.Connection,
    *,
    slot_id: int = 0,
    customer_id: int = 0,
    plate: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", PERMIT_STATUSES))
    clean_plate = _normalise_plate(plate) if plate else ""
    return store.fetch_all(
        conn,
        _PERMIT_SELECT + " WHERE (? = 0 OR p.slot_id = ?) "
        "AND (? = 0 OR p.customer_id = ?) AND (? = '' OR p.plate = ?) "
        "AND (? = '' OR p.status = ?) ORDER BY s.starts_at, p.id LIMIT ?",
        (
            slot_id,
            slot_id,
            customer_id,
            customer_id,
            clean_plate,
            clean_plate,
            status,
            status,
            limit,
        ),
    )


def _transition_permit(
    conn: sqlite3.Connection,
    actor: str,
    permit_id: int,
    *,
    allowed: str,
    target: str,
    action: str,
) -> dict[str, object]:
    with store.write_transaction(conn):
        permit = get_permit(conn, permit_id)
        store.require_state(
            permit, allowed, "invalid_ramp_permit_transition", "ramp permit", permit_id, target
        )
        conn.execute("UPDATE ramp_permits SET status = ? WHERE id = ?", (target, permit_id))
        store.audit(conn, actor, action, "ramp_permit", permit_id, target)
    return get_permit(conn, permit_id)


def check_in_permit(conn: sqlite3.Connection, actor: str, permit_id: int) -> dict[str, object]:
    """Check a booked vehicle in at the ramp."""
    return _transition_permit(
        conn, actor, permit_id, allowed="booked", target="checked_in", action="check-in"
    )


def launch_permit(conn: sqlite3.Connection, actor: str, permit_id: int) -> dict[str, object]:
    """Record the launch of a checked-in vehicle."""
    return _transition_permit(
        conn, actor, permit_id, allowed="checked_in", target="launched", action="launch"
    )


def cancel_permit(conn: sqlite3.Connection, actor: str, permit_id: int) -> dict[str, object]:
    """Cancel a booked permit, freeing its place.

    A checked-in vehicle is already at the ramp and a launched one
    has used it; neither can cancel.
    """
    return _transition_permit(
        conn, actor, permit_id, allowed="booked", target="cancelled", action="cancel"
    )


def invoice_permit(
    conn: sqlite3.Connection, actor: str, *, permit_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a launched permit once, at its snapshotted fee."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        permit = get_permit(conn, permit_id)
        store.require_state(
            permit, "launched", "ramp_permit_not_launched", "ramp_permit", permit_id
        )
        if permit["invoice_id"] is not None:
            raise StateError(
                "ramp_permit_already_invoiced",
                f"ramp_permit {permit_id} was already invoiced as invoice {permit['invoice_id']}",
            )
        fee = store.as_int(permit["fee_cents"])
        if fee == 0:
            raise StateError("no_launch_fee", f"ramp_permit {permit_id} has a zero fee")
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(permit["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Boat ramp launch {permit['lane_code']} {permit['starts_at']} "
                    f"plate {permit['plate']}",
                    1,
                    fee,
                )
            ],
        )
        invoice_id = store.as_int(invoice["id"])
        conn.execute("UPDATE ramp_permits SET invoice_id = ? WHERE id = ?", (invoice_id, permit_id))
        store.audit(conn, actor, "invoice", "ramp_permit", permit_id, f"invoice {invoice_id}")
    return get_permit(conn, permit_id)


def ramp_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Lane, slot and permit counts with occupancy and fee revenue.

    Occupancy and revenue cover scheduled slots only: a cancelled
    slot offered no places and its unlaunched fees were not earned.
    ``None`` occupancy when no slot has offered capacity yet, never a
    fabricated zero percent.
    """

    def counts(table: str, statuses: tuple[str, ...]) -> dict[str, int]:
        rows = store.fetch_all(
            conn,
            f"SELECT status, COUNT(*) AS n FROM {table} GROUP BY status",  # noqa: S608
        )
        found = {str(row["status"]): store.as_int(row["n"]) for row in rows}
        return {status: found.get(status, 0) for status in statuses}

    capacity_offered = store.fetch_count(
        conn, "SELECT COALESCE(SUM(capacity), 0) FROM ramp_slots WHERE status = 'scheduled'"
    )
    permits_booked = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM ramp_permits p JOIN ramp_slots s ON s.id = p.slot_id "
        "WHERE p.status IN ('booked', 'checked_in', 'launched') AND s.status = 'scheduled'",
    )
    revenue_cents = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(p.fee_cents), 0) FROM ramp_permits p "
        "JOIN ramp_slots s ON s.id = p.slot_id "
        "WHERE p.status IN ('booked', 'checked_in', 'launched') AND s.status = 'scheduled'",
    )
    invoiced_cents = store.fetch_count(
        conn,
        "SELECT COALESCE(SUM(fee_cents), 0) FROM ramp_permits WHERE invoice_id IS NOT NULL",
    )
    return {
        "lanes_by_status": counts("ramp_lanes", LANE_STATUSES),
        "slots_by_status": counts("ramp_slots", SLOT_STATUSES),
        "permits_by_status": counts("ramp_permits", PERMIT_STATUSES),
        "capacity_offered": capacity_offered,
        "permits_booked": permits_booked,
        "occupancy_basis_points": (
            permits_booked * 10000 // capacity_offered if capacity_offered else None
        ),
        "revenue_cents": revenue_cents,
        "invoiced_cents": invoiced_cents,
    }
