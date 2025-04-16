"""Boat trailer storage: bays priced by axles and length.

Unlike winter storage, which stores a vessel in a space at a flat
monthly rate, a trailer bay prices the trailer itself: a base monthly
fee plus a per-axle charge plus a per-started-metre charge on the
trailer's overall length. The three components are snapshotted onto
the booking at signing, so repricing a bay never rewrites an existing
agreement, and monthly invoicing bills the components as separate
lines. Windows are half-open ``[starts_on, ends_on)``; billing is by
whole calendar months, shared with the other storage resources.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import booking_common, storage_catalog, storage_common, store, validate
from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_vessel

BAY_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "stored", "collected", "cancelled")
_TRANSITIONS = {
    "booked": ("stored", "cancelled"),
    "stored": ("collected",),
    "collected": (),
    "cancelled": (),
}
MAX_AXLES = 6


def _require_axles(axles: int) -> int:
    validate.require_positive(axles, "axles")
    if axles > MAX_AXLES:
        raise ValidationError("invalid_axles", f"axles must be at most {MAX_AXLES}, got {axles}")
    return axles


def _normalise_plate(plate: str) -> str:
    if not isinstance(plate, str):
        raise ValidationError("invalid_plate", "plate must be text")
    clean = plate.replace(" ", "").replace("-", "").upper()
    if not clean or len(clean) > 16 or not clean.isalnum():
        raise ValidationError(
            "invalid_plate", "plate must be 1-16 letters/digits, ignoring spaces and hyphens"
        )
    return clean


def billable_metres(length_cm: int) -> int:
    """Whole started metres in a trailer length, never rounded down."""
    validate.require_positive(length_cm, "length_cm")
    return -(-length_cm // 100)


def price_components(bay: dict[str, object], *, length_cm: int, axles: int) -> tuple[int, int, int]:
    """(base, axle, length) monthly cents for a trailer in ``bay``."""
    _require_axles(axles)
    return (
        store.as_int(bay["base_monthly_cents"]),
        axles * store.as_int(bay["per_axle_monthly_cents"]),
        billable_metres(length_cm) * store.as_int(bay["per_metre_monthly_cents"]),
    )


def create_bay(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    max_length_cm: int,
    max_axles: int,
    base_monthly_cents: int,
    per_axle_monthly_cents: int,
    per_metre_monthly_cents: int,
    covered: bool = False,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    validate.require_positive(max_length_cm, "max_length_cm")
    _require_axles(max_axles)
    validate.require_non_negative(base_monthly_cents, "base_monthly_cents")
    validate.require_non_negative(per_axle_monthly_cents, "per_axle_monthly_cents")
    validate.require_non_negative(per_metre_monthly_cents, "per_metre_monthly_cents")
    if not isinstance(covered, bool):
        raise ValidationError("invalid_covered", "covered must be a boolean")
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.TRAILER_BAYS,
        clean_code,
        "duplicate_trailer_bay_code",
        (
            "code",
            "max_length_cm",
            "max_axles",
            "base_monthly_cents",
            "per_axle_monthly_cents",
            "per_metre_monthly_cents",
            "covered",
        ),
        (
            clean_code,
            max_length_cm,
            max_axles,
            base_monthly_cents,
            per_axle_monthly_cents,
            per_metre_monthly_cents,
            1 if covered else 0,
        ),
        get_bay,
    )


def get_bay(conn: sqlite3.Connection, bay_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(conn, storage_common.TRAILER_BAYS, bay_id)


def list_bays(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    covered: bool | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BAY_STATUSES))
    if covered is not None and not isinstance(covered, bool):
        raise ValidationError("invalid_covered", "covered must be a boolean")
    covered_flag = -1 if covered is None else (1 if covered else 0)
    return storage_catalog.list_resources(
        conn,
        storage_common.TRAILER_BAYS,
        limit,
        [("status", status, ""), ("covered", covered_flag, -1)],
    )


def set_bay_status(
    conn: sqlite3.Connection,
    actor: str,
    bay_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.TRAILER_BAYS, bay_id, status, get_bay, today
    )


def quote_trailer(
    conn: sqlite3.Connection, *, bay_id: int, length_cm: int, axles: int
) -> dict[str, object]:
    """Monthly price breakdown for a trailer, and whether it fits.

    A quote never refuses on fit: ``fits`` reports it, so staff can
    price a longer trailer against several bays. Booking refuses.
    """
    bay = get_bay(conn, bay_id)
    base, axle_cents, length_cents = price_components(bay, length_cm=length_cm, axles=axles)
    return {
        "bay_id": bay_id,
        "bay_code": bay["code"],
        "length_cm": length_cm,
        "billable_metres": billable_metres(length_cm),
        "axles": axles,
        "fits": length_cm <= store.as_int(bay["max_length_cm"])
        and axles <= store.as_int(bay["max_axles"]),
        "base_cents": base,
        "axle_cents": axle_cents,
        "length_cents": length_cents,
        "monthly_cents": base + axle_cents + length_cents,
    }


def book_trailer(
    conn: sqlite3.Connection,
    actor: str,
    *,
    bay_id: int,
    customer_id: int,
    plate: str,
    length_cm: int,
    axles: int,
    starts_on: str,
    ends_on: str,
    vessel_id: int | None = None,
) -> dict[str, object]:
    validate.require_positive(customer_id, "customer_id")
    if vessel_id == 0:
        vessel_id = None
    clean_plate = _normalise_plate(plate)
    _require_axles(axles)
    validate.require_positive(length_cm, "length_cm")
    start, end = storage_common.parse_window(starts_on, ends_on)
    with store.write_transaction(conn):
        bay = get_bay(conn, bay_id)
        booking_common.require_active_customer(conn, customer_id)
        if vessel_id is not None:
            vessel = get_vessel(conn, vessel_id)
            if store.as_int(vessel["customer_id"]) != customer_id:
                raise ValidationError(
                    "vessel_customer_mismatch",
                    f"vessel {vessel_id} does not belong to customer {customer_id}",
                )
        store.require_state(bay, "available", "trailer_bay_not_available", "trailer bay", bay_id)
        if length_cm > store.as_int(bay["max_length_cm"]):
            raise ValidationError(
                "trailer_too_long",
                f"trailer is {length_cm}cm; bay {bay['code']} takes " f"{bay['max_length_cm']}cm",
            )
        if axles > store.as_int(bay["max_axles"]):
            raise ValidationError(
                "trailer_too_many_axles",
                f"trailer has {axles} axles; bay {bay['code']} takes " f"{bay['max_axles']}",
            )
        storage_common.require_window_free(
            conn,
            storage_common.TRAILER_BAYS,
            bay_id,
            start,
            end,
            "trailer_bay_occupied",
            f"trailer bay {bay['code']} is already promised for that window",
            limit_one=True,
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM trailer_bookings WHERE plate = ? "
            "AND status IN ('booked', 'stored') "
            "AND starts_on < ? AND ? < ends_on LIMIT 1",
            (clean_plate, end.isoformat(), start.isoformat()),
            "trailer_plate_already_stored",
            f"trailer {clean_plate} already has storage for that window",
        )
        base, axle_cents, length_cents = price_components(bay, length_cm=length_cm, axles=axles)
        booking_id = store.insert_row(
            conn,
            "INSERT INTO trailer_bookings (bay_id, customer_id, vessel_id, "
            "plate, length_cm, axles, starts_on, ends_on, status, "
            "base_cents, axle_cents, length_cents, monthly_cents, "
            "invoiced_months, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?, ?, 0, ?)",
            (
                bay_id,
                customer_id,
                vessel_id,
                clean_plate,
                length_cm,
                axles,
                start.isoformat(),
                end.isoformat(),
                base,
                axle_cents,
                length_cents,
                base + axle_cents + length_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "trailer_booking",
            booking_id,
            f"bay {bay['code']} plate {clean_plate} {starts_on}..{ends_on}",
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT b.*, y.code AS bay_code, y.covered AS covered "
    "FROM trailer_bookings b "
    "JOIN trailer_bays y ON y.id = b.bay_id "
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(
        conn, _BOOKING_SELECT, "b", booking_id, "booking_id", "trailer_booking"
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    bay_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    return storage_catalog.list_bookings(
        conn,
        _BOOKING_SELECT,
        [("b.bay_id", bay_id), ("b.customer_id", customer_id), ("b.status", status)],
        "b.starts_on, b.id",
        limit,
    )


def transition_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    validate.require_choice(target, "status", BOOKING_STATUSES)
    return storage_common.transition(
        conn,
        actor,
        "trailer_bookings",
        booking_id,
        target,
        get_booking,
        tuple(status for status, targets in _TRANSITIONS.items() if target in targets),
        "invalid_trailer_booking_transition",
        "trailer booking",
        cannot_message=True,
    )


def invoice_booking_months(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    months: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice the next ``months`` whole months, components as lines."""
    validate.require_positive(months, "months")
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["status"] == "cancelled":
            raise StateError("trailer_booking_cancelled", f"booking {booking_id} is cancelled")
        if store.as_int(booking["monthly_cents"]) == 0:
            raise StateError(
                "no_trailer_storage_charge",
                f"booking {booking_id} has no monthly charge to invoice",
            )

        def lines(period_start: date, period_end: date) -> list[tuple[str, int, int]]:
            window = f"{period_start.isoformat()}..{period_end.isoformat()}"
            components = (
                ("base", store.as_int(booking["base_cents"])),
                (f"{booking['axles']} axle(s)", store.as_int(booking["axle_cents"])),
                (
                    f"{billable_metres(store.as_int(booking['length_cm']))} metre(s)",
                    store.as_int(booking["length_cents"]),
                ),
            )
            return [
                (f"trailer storage {booking['bay_code']} {label} {window}", months, cents)
                for label, cents in components
                if cents
            ]

        return storage_common.invoice_months(
            conn,
            actor,
            storage_common.TRAILER_BOOKING_BILLING,
            booking,
            booking_id,
            months,
            due_date,
            store.as_int(booking["customer_id"]),
            lines,
        )


def trailer_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Bays and bookings by status, occupancy today, recurring revenue."""
    bay_counts = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM trailer_bays GROUP BY status", BAY_STATUSES
    )
    booking_counts = store.grouped_counts(
        conn,
        "SELECT status, COUNT(*) FROM trailer_bookings GROUP BY status",
        BOOKING_STATUSES,
    )
    covered = store.fetch_count(conn, "SELECT COUNT(*) FROM trailer_bays WHERE covered = 1")
    active = store.fetch_first(
        conn,
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(monthly_cents), 0) AS monthly, "
        "COALESCE(SUM(axles), 0) AS axles FROM trailer_bookings "
        "WHERE status IN ('booked', 'stored') AND starts_on <= ? AND ? < ends_on",
        (today.isoformat(), today.isoformat()),
    )
    available = bay_counts["available"]
    active_bookings = store.as_int(active["bookings"]) if active else 0
    return {
        "as_of": today.isoformat(),
        "bays": sum(bay_counts.values()),
        "bays_by_status": bay_counts,
        "covered_bays": covered,
        "bookings_by_status": booking_counts,
        "active_bookings": active_bookings,
        "stored_axles": store.as_int(active["axles"]) if active else 0,
        "occupancy_basis_points": (active_bookings * 10000 // available if available else None),
        "monthly_recurring_cents": store.as_int(active["monthly"]) if active else 0,
    }
