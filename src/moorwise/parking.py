"""Car parking zones and the permits that fill them, day by day.

A zone has a fixed number of spaces; a permit reserves one space for a
half-open window ``[starts_on, ends_on)`` and snapshots the zone's daily
rate at issue, so a later price change never rewrites an existing permit.
Capacity is a per-day rule, not a window rule: the busiest single day of
the requested window must still have a free space. Two permits that merely
touch the window on different days therefore do not block a third permit
that threads between them. A plate may hold only one active permit at a
time, across all zones, because one car cannot park in two places.

Billing is whole days times the snapshotted rate, invoiced once. A
cancelled permit is never billed; an ended permit still is, for its full
window, exactly as issued.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_customer

ZONE_STATUSES = ("open", "closed")
PERMIT_STATUSES = ("active", "ended", "cancelled")
MAX_PLATE_LENGTH = 16


def _normalise_plate(plate: str) -> str:
    # Plates arrive typed with spaces and mixed case; the same car must
    # collide with itself, so store one canonical form (as passes do).
    normalised = "".join(plate.split()).upper()
    if not normalised:
        raise ValidationError("plate_required", "a parking permit requires a plate")
    if len(normalised) > MAX_PLATE_LENGTH:
        raise ValidationError(
            "plate_too_long", f"plate must be at most {MAX_PLATE_LENGTH} characters"
        )
    return normalised


def create_zone(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    capacity: int,
    daily_cents: int,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(capacity, "capacity")
    validate.require_non_negative(daily_cents, "daily_cents")
    with store.write_transaction(conn):
        store.require_unique(
            conn, "parking_zones", "code", clean_code, "duplicate_parking_zone_code"
        )
        zone_id = store.insert_row(
            conn,
            "INSERT INTO parking_zones (code, capacity, daily_cents, status, "
            "created_at) VALUES (?, ?, ?, 'open', ?)",
            (clean_code, capacity, daily_cents, store.utc_now()),
        )
        store.audit(conn, actor, "create", "parking_zone", zone_id, clean_code)
    return get_zone(conn, zone_id)


def get_zone(conn: sqlite3.Connection, zone_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM parking_zones WHERE id = ?", zone_id, "zone_id", "parking_zone"
    )


def list_zones(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ZONE_STATUSES))
    return store.fetch_all(
        conn,
        "SELECT * FROM parking_zones WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    )


def set_zone_status(
    conn: sqlite3.Connection,
    actor: str,
    zone_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    validate.require_choice(status, "status", ZONE_STATUSES)
    with store.write_transaction(conn):
        get_zone(conn, zone_id)
        if status == "closed":
            active = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM parking_permits WHERE zone_id = ? "
                "AND status = 'active' AND ends_on > ?",
                (zone_id, (today or date.today()).isoformat()),
            )
            if active:
                raise StateError(
                    "parking_zone_has_active_permits",
                    f"parking zone {zone_id} has {active} current/future permit(s)",
                )
        store.set_status(conn, actor, "parking_zones", zone_id, status)
    return get_zone(conn, zone_id)


def _busiest_day(conn: sqlite3.Connection, zone_id: int, start: date, end: date) -> int:
    """Most active permits covering any single day of ``[start, end)``.

    Overlapping permits are clamped to the window and swept in date
    order; a permit ending on a day frees its space that same day
    (half-open), so departures are applied before arrivals.
    """
    rows = store.fetch_all(
        conn,
        "SELECT starts_on, ends_on FROM parking_permits WHERE zone_id = ? "
        "AND status = 'active' AND starts_on < ? AND ? < ends_on",
        (zone_id, end.isoformat(), start.isoformat()),
    )
    events: list[tuple[date, int]] = []
    for row in rows:
        clamped_start = max(validate.parse_date(str(row["starts_on"]), "starts_on"), start)
        clamped_end = min(validate.parse_date(str(row["ends_on"]), "ends_on"), end)
        events.append((clamped_start, 1))
        events.append((clamped_end, -1))
    events.sort(key=lambda event: (event[0], event[1]))
    current = 0
    busiest = 0
    for _, delta in events:
        current += delta
        busiest = max(busiest, current)
    return busiest


def issue_permit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    zone_id: int,
    customer_id: int,
    plate: str,
    starts_on: str,
    ends_on: str,
) -> dict[str, object]:
    clean_plate = _normalise_plate(plate)
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on")
    validate.require_interval(start, end, start_field="starts_on")
    with store.write_transaction(conn):
        zone = get_zone(conn, zone_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(zone, "open", "parking_zone_closed", "parking zone", zone["code"])
        store.require_no_clash(
            conn,
            "SELECT id FROM parking_permits WHERE plate = ? "
            "AND status = 'active' AND starts_on < ? AND ? < ends_on",
            (clean_plate, end.isoformat(), start.isoformat()),
            "plate_already_permitted",
            f"plate {clean_plate} already holds active permit {{clash}} in that window",
        )
        capacity = store.as_int(zone["capacity"])
        if _busiest_day(conn, zone_id, start, end) >= capacity:
            raise ConflictError(
                "parking_zone_full",
                f"parking zone {zone['code']} is full on at least one day "
                f"of {starts_on}..{ends_on} (capacity {capacity})",
            )
        permit_id = store.insert_row(
            conn,
            "INSERT INTO parking_permits (zone_id, customer_id, plate, "
            "starts_on, ends_on, status, daily_cents, invoiced_invoice_id, "
            "created_at) VALUES (?, ?, ?, ?, ?, 'active', ?, NULL, ?)",
            (
                zone_id,
                customer_id,
                clean_plate,
                start.isoformat(),
                end.isoformat(),
                store.as_int(zone["daily_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "issue",
            "parking_permit",
            permit_id,
            f"zone {zone['code']} {clean_plate} {starts_on}..{ends_on}",
        )
    return get_permit(conn, permit_id)


def get_permit(conn: sqlite3.Connection, permit_id: int) -> dict[str, object]:
    permit = store.fetch_by_id(
        conn,
        "SELECT p.*, z.code AS zone_code, c.name AS customer_name "
        "FROM parking_permits p "
        "JOIN parking_zones z ON z.id = p.zone_id "
        "JOIN customers c ON c.id = p.customer_id WHERE p.id = ?",
        permit_id,
        "permit_id",
        "parking_permit",
    )
    days = (
        validate.parse_date(str(permit["ends_on"]), "ends_on")
        - validate.parse_date(str(permit["starts_on"]), "starts_on")
    ).days
    permit["days"] = days
    permit["amount_cents"] = days * store.as_int(permit["daily_cents"])
    return permit


def list_permits(
    conn: sqlite3.Connection,
    *,
    zone_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    plate: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", PERMIT_STATUSES))
    clean_plate = _normalise_plate(plate) if plate else ""
    return store.fetch_all(
        conn,
        "SELECT p.*, z.code AS zone_code, c.name AS customer_name "
        "FROM parking_permits p "
        "JOIN parking_zones z ON z.id = p.zone_id "
        "JOIN customers c ON c.id = p.customer_id "
        "WHERE (? = 0 OR p.zone_id = ?) AND (? = 0 OR p.customer_id = ?) "
        "AND (? = '' OR p.status = ?) AND (? = '' OR p.plate = ?) "
        "ORDER BY p.starts_on, p.id LIMIT ?",
        (
            zone_id,
            zone_id,
            customer_id,
            customer_id,
            status,
            status,
            clean_plate,
            clean_plate,
            limit,
        ),
    )


def _transition_permit(
    conn: sqlite3.Connection, actor: str, permit_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        current = get_permit(conn, permit_id)
        store.require_state(
            current, "active", "invalid_permit_transition", "permit", permit_id, target
        )
        store.set_status(
            conn, actor, "parking_permits", permit_id, target, action=target, detail=""
        )
    return get_permit(conn, permit_id)


def end_permit(conn: sqlite3.Connection, actor: str, permit_id: int) -> dict[str, object]:
    return _transition_permit(conn, actor, permit_id, "ended")


def cancel_permit(conn: sqlite3.Connection, actor: str, permit_id: int) -> dict[str, object]:
    return _transition_permit(conn, actor, permit_id, "cancelled")


def invoice_permit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    permit_id: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice a permit once, for its whole window at the snapshot rate."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        permit = get_permit(conn, permit_id)
        if permit["status"] == "cancelled":
            raise StateError("permit_cancelled", f"permit {permit_id} is cancelled")
        store.require_not_invoiced(permit, "permit_already_invoiced", "permit", permit_id)
        if store.as_int(permit["daily_cents"]) == 0:
            raise StateError(
                "no_parking_charge",
                f"permit {permit_id} is free; there is nothing to invoice",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=store.as_int(permit["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"parking zone {permit['zone_code']} ({permit['plate']}) "
                    f"{permit['starts_on']}..{permit['ends_on']}",
                    store.as_int(permit["days"]),
                    store.as_int(permit["daily_cents"]),
                )
            ],
        )
        store.mark_invoiced(conn, actor, "parking_permits", permit_id, store.as_int(invoice["id"]))
    return invoice


def zone_occupancy(conn: sqlite3.Connection, zone_id: int, on: date) -> dict[str, object]:
    """Spaces taken in one zone on one day, with floored utilisation."""
    zone = get_zone(conn, zone_id)
    taken = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM parking_permits WHERE zone_id = ? "
        "AND status = 'active' AND starts_on <= ? AND ? < ends_on",
        (zone_id, on.isoformat(), on.isoformat()),
    )
    capacity = store.as_int(zone["capacity"])
    return {
        "zone_id": zone_id,
        "zone_code": zone["code"],
        "status": zone["status"],
        "date": on.isoformat(),
        "capacity": capacity,
        "permits_active": taken,
        "free_spaces": capacity - taken,
        "utilisation_basis_points": taken * 10000 // capacity,
    }


def parking_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Per-zone occupancy today, permit counts, and invoiced revenue."""
    zones = [zone_occupancy(conn, store.as_int(zone["id"]), today) for zone in list_zones(conn)]
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM parking_permits GROUP BY status", PERMIT_STATUSES
    )
    revenue = store.fetch_all(
        conn,
        "SELECT COUNT(DISTINCT p.id) AS invoiced, "
        "COALESCE(SUM(l.quantity * l.unit_cents), 0) AS cents "
        "FROM parking_permits p "
        "JOIN invoice_lines l ON l.invoice_id = p.invoiced_invoice_id",
    )[0]
    return {
        "as_of": today.isoformat(),
        "zones": zones,
        "total_capacity": sum(store.as_int(zone["capacity"]) for zone in zones),
        "permits_active_today": sum(store.as_int(zone["permits_active"]) for zone in zones),
        "free_spaces_today": sum(store.as_int(zone["free_spaces"]) for zone in zones),
        "permits_by_status": by_status,
        "invoiced_permits": store.as_int(revenue["invoiced"]),
        "invoiced_revenue_cents": store.as_int(revenue["cents"]),
    }
