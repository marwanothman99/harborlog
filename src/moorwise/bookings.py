"""Reservations, long-term contracts, and the waitlist.

A berth-night can be promised once. Reservations and active contracts share
one occupancy check, run inside the write transaction so two operators
cannot both pass the check and then both insert.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.errors import ConflictError, StateError
from moorwise.pricing import deposit_due
from moorwise.registry import get_berth, get_vessel
from moorwise.scheduling import Booking, Dimensions, berth_fits, next_available
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.tariffs import seasonal_quote
from moorwise.validate import (
    parse_date,
    require_choice,
    require_interval,
    require_positive,
)

RESERVATION_STATUSES = ("booked", "checked_in", "completed", "cancelled", "no_show")
ACTIVE_RESERVATIONS = ("booked", "checked_in")
DEPOSIT_PERCENT = 20


def vessel_dimensions(record: dict[str, object]) -> Dimensions:
    return Dimensions(
        length_cm=as_int(record["length_cm"]),
        beam_cm=as_int(record["beam_cm"]),
        draft_cm=as_int(record["draft_cm"]),
    )


def check_fit(vessel: dict[str, object], berth: dict[str, object]) -> None:
    result = berth_fits(vessel_dimensions(vessel), vessel_dimensions(berth))
    if not result.fits:
        raise ConflictError(
            "vessel_does_not_fit",
            f"vessel {vessel['id']} does not fit berth {berth['code']}: "
            + "; ".join(result.reasons),
        )


def occupancy_clashes(
    conn: sqlite3.Connection,
    berth_id: int,
    start: date,
    end: date,
    *,
    exclude_reservation: int = 0,
    exclude_contract: int = 0,
) -> list[str]:
    """Human-readable clashes with active reservations and contracts."""
    clashes: list[str] = []
    rows = conn.execute(
        "SELECT id, start_date, end_date FROM reservations WHERE berth_id = ? "
        "AND status IN ('booked', 'checked_in') AND id != ? "
        "AND start_date < ? AND ? < end_date ORDER BY start_date, id",
        (berth_id, exclude_reservation, end.isoformat(), start.isoformat()),
    ).fetchall()
    clashes += [f"reservation {r['id']} ({r['start_date']} to {r['end_date']})" for r in rows]
    rows = conn.execute(
        "SELECT id, start_date, end_date FROM contracts WHERE berth_id = ? "
        "AND status = 'active' AND id != ? "
        "AND start_date < ? AND ? < end_date ORDER BY start_date, id",
        (berth_id, exclude_contract, end.isoformat(), start.isoformat()),
    ).fetchall()
    clashes += [f"contract {r['id']} ({r['start_date']} to {r['end_date']})" for r in rows]
    return clashes


def require_free(
    conn: sqlite3.Connection,
    berth: dict[str, object],
    start: date,
    end: date,
    **exclude: int,
) -> None:
    clashes = occupancy_clashes(conn, as_int(berth["id"]), start, end, **exclude)
    if clashes:
        raise ConflictError(
            "berth_occupied",
            f"berth {berth['code']} is already promised: " + "; ".join(clashes),
        )


def check_bookable(vessel: dict[str, object], berth: dict[str, object], end_date: date) -> None:
    """Shared vessel/berth/insurance gate for reservations and contracts."""
    if vessel["status"] != "active":
        raise StateError("vessel_not_active", f"vessel {vessel['id']} is {vessel['status']}")
    if berth["status"] != "available":
        raise StateError("berth_not_available", f"berth {berth['code']} is {berth['status']}")
    insurance = vessel["insurance_expiry"]
    if insurance and str(insurance) < end_date.isoformat():
        raise StateError(
            "insurance_expires_during_stay",
            f"vessel insurance expires {insurance}, before {end_date.isoformat()}",
        )


def book_reservation(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    berth_id: int,
    start: str,
    end: str,
) -> dict[str, object]:
    start_date = parse_date(start, "start")
    end_date = parse_date(end, "end")
    require_interval(start_date, end_date)
    with write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        berth = get_berth(conn, berth_id)
        check_bookable(vessel, berth, end_date)
        check_fit(vessel, berth)
        require_free(conn, berth, start_date, end_date)
        quote = seasonal_quote(
            conn,
            nightly_cents=as_int(berth["nightly_cents"]),
            start=start_date,
            end=end_date,
        )
        total_cents = as_int(quote["total_cents"])
        deposit = deposit_due(total_cents, DEPOSIT_PERCENT)
        cur = conn.execute(
            "INSERT INTO reservations (vessel_id, berth_id, start_date, end_date, "
            "status, quoted_cents, deposit_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?, ?)",
            (
                vessel_id,
                berth_id,
                start_date.isoformat(),
                end_date.isoformat(),
                total_cents,
                deposit,
                utc_now(),
            ),
        )
        reservation_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "book",
            "reservation",
            reservation_id,
            f"berth {berth['code']} {start}..{end} quoted {total_cents} cents",
        )
    return get_reservation(conn, reservation_id)


def get_reservation(conn: sqlite3.Connection, reservation_id: int) -> dict[str, object]:
    require_positive(reservation_id, "reservation_id")
    return fetch_one(
        conn,
        "SELECT r.*, b.code AS berth_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM reservations r "
        "JOIN berths b ON b.id = r.berth_id JOIN vessels v ON v.id = r.vessel_id "
        "WHERE r.id = ?",
        reservation_id,
        "reservation",
    )


def list_reservations(
    conn: sqlite3.Connection,
    *,
    berth_id: int = 0,
    status: str = "",
    from_date: str = "",
    to_date: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", RESERVATION_STATUSES)
    if from_date:
        parse_date(from_date, "from_date")
    if to_date:
        parse_date(to_date, "to_date")
    rows = conn.execute(
        "SELECT r.*, b.code AS berth_code, v.name AS vessel_name FROM reservations r "
        "JOIN berths b ON b.id = r.berth_id JOIN vessels v ON v.id = r.vessel_id "
        "WHERE (? = 0 OR r.berth_id = ?) AND (? = '' OR r.status = ?) "
        "AND (? = '' OR r.end_date > ?) AND (? = '' OR r.start_date < ?) "
        "ORDER BY r.start_date, r.id LIMIT ?",
        (berth_id, berth_id, status, status, from_date, from_date, to_date, to_date, limit),
    ).fetchall()
    return rows_to_dicts(rows)


_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "checked_in": ("booked",),
    "completed": ("checked_in",),
    "cancelled": ("booked",),
    "no_show": ("booked",),
}


def transition_reservation(
    conn: sqlite3.Connection, actor: str, reservation_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", tuple(_TRANSITIONS))
    with write_transaction(conn):
        current = get_reservation(conn, reservation_id)
        if current["status"] not in _TRANSITIONS[target]:
            raise StateError(
                "invalid_reservation_transition",
                f"reservation {reservation_id} is {current['status']}; " f"cannot become {target}",
            )
        conn.execute("UPDATE reservations SET status = ? WHERE id = ?", (target, reservation_id))
        audit(conn, actor, target, "reservation", reservation_id)
    return get_reservation(conn, reservation_id)


def berth_availability(
    conn: sqlite3.Connection, berth_id: int, earliest: str, nights: int
) -> dict[str, object]:
    """First free window of ``nights`` nights on a berth, from ``earliest``."""
    berth = get_berth(conn, berth_id)
    start = parse_date(earliest, "earliest")
    require_positive(nights, "nights")
    bookings: list[Booking] = []
    for row in conn.execute(
        "SELECT id, start_date, end_date FROM reservations WHERE berth_id = ? "
        "AND status IN ('booked', 'checked_in')",
        (berth_id,),
    ).fetchall():
        bookings.append(
            Booking(
                booking_id=int(row[0]),
                berth_id=berth_id,
                start=parse_date(str(row[1]), "start_date"),
                end=parse_date(str(row[2]), "end_date"),
            )
        )
    for row in conn.execute(
        "SELECT id, start_date, end_date FROM contracts WHERE berth_id = ? "
        "AND status = 'active'",
        (berth_id,),
    ).fetchall():
        bookings.append(
            Booking(
                booking_id=1_000_000_000 + int(row[0]),
                berth_id=berth_id,
                start=parse_date(str(row[1]), "start_date"),
                end=parse_date(str(row[2]), "end_date"),
            )
        )
    first = next_available(bookings, berth_id, start, nights)
    return {
        "berth_id": berth_id,
        "berth_code": berth["code"],
        "earliest": earliest,
        "nights": nights,
        "first_available": first.isoformat() if first else None,
    }
