"""Marina helipad bookings: rated pads, timed slots, weather gate.

A pad is registered with a maximum aircraft weight in kilograms, a
landing fee plus an hourly parking rate (integer cents), and the
weather limits it may operate in: maximum sustained wind and gust in
knots and a minimum visibility in metres. A booking reserves one pad
for a half-open slot ``[starts_at, starts_at + duration)`` for one
aircraft, identified by its normalised registration, billed to an
active customer. An aircraft heavier than the pad rating is refused
whole, never clamped, and the load factor is reported in floored
basis points. Two live bookings (booked or landed) may not overlap
on the same pad, and one aircraft may not hold two overlapping
slots; touching slots are allowed and cancelling frees the slot.

The landing fee and hourly rate are frozen at booking, so repricing
a pad never rewrites an accepted slot. The quote is the landing fee
plus the booked duration in started hours. Landing is the weather
gate: the crew records the observed wind, gust and visibility, and
the landing is refused while any of them is outside the pad limits
(exactly at a limit is allowed). The recorded conditions stay on the
booking. Departure prices the actual stay -- landing fee plus
started hours between landing and departure, minimum one hour -- so
an overstay is billed for the time really used and reported in
minutes. Only a departed booking can be invoiced, exactly once,
with the landing fee and parking hours as separate lines; a
zero-price stay is refused rather than billed at zero.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from moorwise import jobs_common, store, validate, window_common
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.helipad_queries import (
    BOOKING_STATUSES,
    MAX_DURATION_MINUTES,
    MAX_PASSENGERS,
    PAD_STATUSES,
    _require_weather,
    _started_hours,
    _weather_reasons,
    booking_quote,
    get_booking,
    get_pad,
    helipad_report,
    list_bookings,
    list_pads,
    overdue_bookings,
    weather_check,
)

__all__ = [
    "BOOKING_STATUSES",
    "MAX_DURATION_MINUTES",
    "MAX_PASSENGERS",
    "PAD_STATUSES",
    "add_pad",
    "book_slot",
    "booking_quote",
    "cancel_booking",
    "depart_booking",
    "get_booking",
    "get_pad",
    "helipad_report",
    "invoice_booking",
    "land_booking",
    "list_bookings",
    "list_pads",
    "overdue_bookings",
    "set_pad_status",
    "weather_check",
]


def _normalise_registration(value: str) -> str:
    clean = validate.require_text(value, "aircraft_registration", max_length=16)
    compact = clean.replace(" ", "").replace("-", "").upper()
    if not compact.isalnum() or len(compact) < 3:
        raise ValidationError(
            "invalid_aircraft_registration",
            f"aircraft_registration {value!r} is not a registration",
        )
    return compact


def add_pad(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    max_weight_kg: int,
    landing_cents: int,
    hourly_cents: int,
    max_wind_knots: int,
    max_gust_knots: int,
    min_visibility_m: int,
) -> dict[str, object]:
    """Register a helipad; codes are normalised and unique."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name")
    validate.require_positive(max_weight_kg, "max_weight_kg")
    jobs_common.require_cents(landing_cents, "landing_cents")
    jobs_common.require_cents(hourly_cents, "hourly_cents")
    _require_weather(max_wind_knots, max_gust_knots, min_visibility_m)
    with store.write_transaction(conn):
        window_common.require_code_free(
            conn,
            "helipads",
            "code",
            clean_code,
            "duplicate_helipad_code",
            f"helipad code {clean_code} already exists",
        )
        pad_id = store.insert_row(
            conn,
            "INSERT INTO helipads (code, name, max_weight_kg, landing_cents, "
            "hourly_cents, max_wind_knots, max_gust_knots, min_visibility_m, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                clean_code,
                clean_name,
                max_weight_kg,
                landing_cents,
                hourly_cents,
                max_wind_knots,
                max_gust_knots,
                min_visibility_m,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "add",
            "helipad",
            pad_id,
            f"{clean_code} {clean_name}, max {max_weight_kg}kg",
        )
    return get_pad(conn, pad_id)


def set_pad_status(
    conn: sqlite3.Connection,
    actor: str,
    pad_id: int,
    status: str,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """Take a pad out of service only when no live booking needs it."""
    validate.require_choice(status, "status", PAD_STATUSES)
    moment = now or datetime.now().replace(second=0, microsecond=0)
    with store.write_transaction(conn):
        pad = get_pad(conn, pad_id)
        if status != "available":
            # A pad with an aircraft booked or sitting on it cannot
            # vanish into maintenance; the guard re-reads inside the
            # write transaction so a racing booking cannot slip past.
            store.require_no_clash(
                conn,
                "SELECT id FROM helipad_bookings WHERE pad_id = ? "
                "AND status IN ('booked', 'landed') AND ends_at > ?",
                (pad_id, moment.strftime("%Y-%m-%dT%H:%M")),
                "helipad_has_live_bookings",
                f"helipad {pad['code']} still has live booking {{clash}}",
            )
        window_common.update_status(conn, actor, "helipads", pad_id, status)
    return get_pad(conn, pad_id)


def book_slot(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pad_id: int,
    customer_id: int,
    aircraft_registration: str,
    aircraft_weight_kg: int,
    passengers: int,
    starts_at: str,
    duration_minutes: int,
) -> dict[str, object]:
    """Book a slot; the returned row carries the frozen quote."""
    registration = _normalise_registration(aircraft_registration)
    validate.require_positive(aircraft_weight_kg, "aircraft_weight_kg")
    validate.require_positive(passengers, "passengers")
    if passengers > MAX_PASSENGERS:
        raise ValidationError(
            "too_many_passengers", f"passengers must be at most {MAX_PASSENGERS}, got {passengers}"
        )
    validate.require_positive(duration_minutes, "duration_minutes")
    if duration_minutes > MAX_DURATION_MINUTES:
        raise ValidationError(
            "helipad_booking_too_long",
            f"duration_minutes must be at most {MAX_DURATION_MINUTES}, got {duration_minutes}",
        )
    start = parse_datetime(starts_at, "starts_at")
    end = start + timedelta(minutes=duration_minutes)
    start_text = start.strftime("%Y-%m-%dT%H:%M")
    end_text = end.strftime("%Y-%m-%dT%H:%M")
    with store.write_transaction(conn):
        pad = get_pad(conn, pad_id)
        store.require_state(pad, "available", "helipad_not_available", "helipad", pad_id)
        jobs_common.require_active_customer(conn, customer_id)
        capacity = store.as_int(pad["max_weight_kg"])
        if aircraft_weight_kg > capacity:
            raise StateError(
                "aircraft_too_heavy_for_helipad",
                f"aircraft {registration} weighs {aircraft_weight_kg}kg but helipad "
                f"{pad['code']} is rated {capacity}kg",
            )
        # Half-open overlap: a slot ending at 10:00 and the next
        # starting at 10:00 share the pad without clashing. Both
        # probes run inside the write transaction.
        window_common.require_no_overlap(
            conn,
            table="helipad_bookings",
            parent_key="pad_id",
            parent_id=pad_id,
            starts_at=start_text,
            ends_at=end_text,
            statuses=("booked", "landed"),
            code="helipad_slot_taken",
            message=f"helipad {pad['code']} already has booking {{clash}} in that slot",
        )
        store.require_no_clash(
            conn,
            "SELECT id FROM helipad_bookings WHERE aircraft_registration = ? "
            "AND status IN ('booked', 'landed') AND starts_at < ? AND ? < ends_at LIMIT 1",
            (registration, end_text, start_text),
            "aircraft_already_booked_helipad",
            f"aircraft {registration} already has booking {{clash}} in that slot",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO helipad_bookings (pad_id, customer_id, "
            "aircraft_registration, aircraft_weight_kg, passengers, starts_at, "
            "ends_at, duration_minutes, status, landing_cents, hourly_cents, "
            "invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, NULL, ?)",
            (
                pad_id,
                customer_id,
                registration,
                aircraft_weight_kg,
                passengers,
                start_text,
                end_text,
                duration_minutes,
                store.as_int(pad["landing_cents"]),
                store.as_int(pad["hourly_cents"]),
                store.utc_now(),
            ),
        )
        quote = store.as_int(pad["landing_cents"]) + (
            _started_hours(duration_minutes) * store.as_int(pad["hourly_cents"])
        )
        store.audit(
            conn,
            actor,
            "book",
            "helipad_booking",
            booking_id,
            f"{pad['code']} for {registration} ({aircraft_weight_kg}kg) "
            f"{start_text}..{end_text}, quote {quote} cents",
        )
    return get_booking(conn, booking_id)


def land_booking(
    conn: sqlite3.Connection,
    actor: str,
    booking_id: int,
    *,
    wind_knots: int,
    gust_knots: int,
    visibility_m: int,
    at: str = "",
) -> dict[str, object]:
    """Land a booked aircraft, unless the weather is outside limits.

    The gate re-reads the pad limits inside the write transaction;
    exactly at a limit still lands. The observed conditions are
    recorded on the booking either way the gate decides -- a refused
    landing writes nothing, so the record only ever shows weather an
    aircraft actually landed in.
    """
    _require_weather(wind_knots, gust_knots, visibility_m)
    moment = parse_datetime(at, "at") if at else datetime.now().replace(second=0, microsecond=0)
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "booked",
            "invalid_helipad_transition",
            "helipad_booking",
            booking_id,
            "landed",
        )
        pad = get_pad(conn, store.as_int(booking["pad_id"]))
        reasons = _weather_reasons(pad, wind_knots, gust_knots, visibility_m)
        if reasons:
            raise StateError(
                "helipad_weather_unsafe",
                f"booking {booking_id} cannot land on {pad['code']}: " + "; ".join(reasons),
            )
        jobs_common.update_status(
            conn,
            actor,
            "helipad_bookings",
            "helipad_booking",
            booking_id,
            "landed",
            "land",
            f"wind {wind_knots}kn gust {gust_knots}kn visibility {visibility_m}m",
            extra={
                "landed_at": moment.strftime("%Y-%m-%dT%H:%M"),
                "wind_knots": wind_knots,
                "gust_knots": gust_knots,
                "visibility_m": visibility_m,
            },
        )
    return get_booking(conn, booking_id)


def depart_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, *, at: str = ""
) -> dict[str, object]:
    """Depart a landed aircraft and price the actual stay."""
    moment = parse_datetime(at, "at") if at else datetime.now().replace(second=0, microsecond=0)
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking,
            "landed",
            "invalid_helipad_transition",
            "helipad_booking",
            booking_id,
            "departed",
        )
        landed = parse_datetime(str(booking["landed_at"]), "landed_at")
        if moment < landed:
            raise ValidationError(
                "departure_before_landing",
                f"departure {moment:%Y-%m-%dT%H:%M} is before landing {booking['landed_at']}",
            )
        stay_minutes = int((moment - landed).total_seconds()) // 60
        hours = _started_hours(stay_minutes)
        charge = store.as_int(booking["landing_cents"]) + (
            hours * store.as_int(booking["hourly_cents"])
        )
        ends = parse_datetime(str(booking["ends_at"]), "ends_at")
        overstay = max(0, int((moment - ends).total_seconds()) // 60)
        jobs_common.update_status(
            conn,
            actor,
            "helipad_bookings",
            "helipad_booking",
            booking_id,
            "departed",
            "depart",
            f"{hours}h parked, charge {charge} cents, overstay {overstay} minutes",
            extra={
                "departed_at": moment.strftime("%Y-%m-%dT%H:%M"),
                "parked_hours": hours,
                "overstay_minutes": overstay,
                "charge_cents": charge,
            },
        )
    return get_booking(conn, booking_id)


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    """Cancel a booked slot; a landed aircraft cannot cancel."""
    return jobs_common.transition(
        conn,
        actor,
        "helipad_bookings",
        "helipad_booking",
        booking_id,
        get_booking,
        "booked",
        "cancelled",
        "cancel",
        code="invalid_helipad_transition",
        detail="cancelled",
    )


def invoice_booking(
    conn: sqlite3.Connection, actor: str, booking_id: int, *, due_date: str
) -> dict[str, object]:
    """Invoice a departed booking once, landing and parking apart."""
    with jobs_common.invoicing(
        conn,
        "helipad_booking",
        booking_id,
        get_booking,
        due_date,
        "departed",
        "helipad_booking_not_departed",
    ) as booking:
        charge = store.as_int(booking["charge_cents"] or 0)
        jobs_common.require_charge(
            charge,
            "no_helipad_charge",
            f"helipad_booking {booking_id} was priced at zero; there is nothing to invoice",
        )
        lines: list[tuple[str, int, int]] = []
        if store.as_int(booking["landing_cents"]):
            lines.append(
                (
                    f"Helipad landing: {booking['pad_code']} for "
                    f"{booking['aircraft_registration']} on {booking['starts_at']}",
                    1,
                    store.as_int(booking["landing_cents"]),
                )
            )
        if store.as_int(booking["hourly_cents"]):
            lines.append(
                (
                    f"Helipad parking: {booking['parked_hours']}h on {booking['pad_code']}",
                    store.as_int(booking["parked_hours"] or 0),
                    store.as_int(booking["hourly_cents"]),
                )
            )
        invoice = jobs_common.link_invoice(
            conn,
            actor,
            "helipad_bookings",
            "helipad_booking",
            booking_id,
            store.as_int(booking["customer_id"]),
            due_date,
            lines,
            audit_detail=lambda invoice_id: f"invoice {invoice_id} for {charge} cents",
        )
    return invoice
