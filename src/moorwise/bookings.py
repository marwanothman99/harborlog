"""Reservations, long-term contracts, and the waitlist.

A berth-night can be promised once. Reservations and active contracts share
one occupancy check, run inside the write transaction so two operators
cannot both pass the check and then both insert.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.errors import ConflictError, NotFoundError, StateError
from moorwise.pricing import deposit_due, quote_stay
from moorwise.registry import get_berth, get_vessel
from moorwise.scheduling import Booking, Dimensions, berth_fits, next_available
from moorwise.store import audit, row_dict, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_interval,
    require_non_negative,
    require_positive,
)

RESERVATION_STATUSES = ("booked", "checked_in", "completed", "cancelled", "no_show")
ACTIVE_RESERVATIONS = ("booked", "checked_in")
CONTRACT_STATUSES = ("draft", "active", "ended", "terminated")
DEPOSIT_PERCENT = 20


def vessel_dimensions(record: dict[str, object]) -> Dimensions:
    return Dimensions(
        length_cm=int(str(record["length_cm"])),
        beam_cm=int(str(record["beam_cm"])),
        draft_cm=int(str(record["draft_cm"])),
    )


def _check_fit(vessel: dict[str, object], berth: dict[str, object]) -> None:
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


def _require_free(
    conn: sqlite3.Connection,
    berth: dict[str, object],
    start: date,
    end: date,
    **exclude: int,
) -> None:
    clashes = occupancy_clashes(conn, int(str(berth["id"])), start, end, **exclude)
    if clashes:
        raise ConflictError(
            "berth_occupied",
            f"berth {berth['code']} is already promised: " + "; ".join(clashes),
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
        if vessel["status"] != "active":
            raise StateError("vessel_not_active", f"vessel {vessel_id} is {vessel['status']}")
        if berth["status"] != "available":
            raise StateError("berth_not_available", f"berth {berth['code']} is {berth['status']}")
        insurance = vessel["insurance_expiry"]
        if insurance and str(insurance) < end_date.isoformat():
            raise StateError(
                "insurance_expires_during_stay",
                f"vessel insurance expires {insurance}, before checkout {end}",
            )
        _check_fit(vessel, berth)
        _require_free(conn, berth, start_date, end_date)
        quote = quote_stay(int(str(berth["nightly_cents"])), start_date, end_date)
        deposit = deposit_due(quote.total_cents, DEPOSIT_PERCENT)
        cur = conn.execute(
            "INSERT INTO reservations (vessel_id, berth_id, start_date, end_date, "
            "status, quoted_cents, deposit_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'booked', ?, ?, ?)",
            (
                vessel_id,
                berth_id,
                start_date.isoformat(),
                end_date.isoformat(),
                quote.total_cents,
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
            f"berth {berth['code']} {start}..{end} quoted {quote.total_cents} cents",
        )
    return get_reservation(conn, reservation_id)


def get_reservation(conn: sqlite3.Connection, reservation_id: int) -> dict[str, object]:
    require_positive(reservation_id, "reservation_id")
    row = conn.execute(
        "SELECT r.*, b.code AS berth_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM reservations r "
        "JOIN berths b ON b.id = r.berth_id JOIN vessels v ON v.id = r.vessel_id "
        "WHERE r.id = ?",
        (reservation_id,),
    ).fetchone()
    found = row_dict(row)
    if found is None:
        raise NotFoundError("reservation_not_found", f"reservation {reservation_id} does not exist")
    return found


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
    return [dict(row) for row in rows]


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


def create_contract(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    berth_id: int,
    start: str,
    end: str,
    monthly_cents: int,
    deposit_cents: int = 0,
    activate: bool = False,
) -> dict[str, object]:
    start_date = parse_date(start, "start")
    end_date = parse_date(end, "end")
    require_interval(start_date, end_date)
    require_non_negative(monthly_cents, "monthly_cents")
    require_non_negative(deposit_cents, "deposit_cents")
    with write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        berth = get_berth(conn, berth_id)
        _check_fit(vessel, berth)
        if activate:
            _require_free(conn, berth, start_date, end_date)
        status = "active" if activate else "draft"
        cur = conn.execute(
            "INSERT INTO contracts (vessel_id, berth_id, start_date, end_date, "
            "monthly_cents, deposit_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                vessel_id,
                berth_id,
                start_date.isoformat(),
                end_date.isoformat(),
                monthly_cents,
                deposit_cents,
                status,
                utc_now(),
            ),
        )
        contract_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "contract", contract_id, status)
    return get_contract(conn, contract_id)


def get_contract(conn: sqlite3.Connection, contract_id: int) -> dict[str, object]:
    require_positive(contract_id, "contract_id")
    row = conn.execute(
        "SELECT c.*, b.code AS berth_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM contracts c "
        "JOIN berths b ON b.id = c.berth_id JOIN vessels v ON v.id = c.vessel_id "
        "WHERE c.id = ?",
        (contract_id,),
    ).fetchone()
    found = row_dict(row)
    if found is None:
        raise NotFoundError("contract_not_found", f"contract {contract_id} does not exist")
    return found


def transition_contract(
    conn: sqlite3.Connection, actor: str, contract_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", ("active", "ended", "terminated"))
    with write_transaction(conn):
        current = get_contract(conn, contract_id)
        allowed = {
            "active": ("draft",),
            "ended": ("active",),
            "terminated": ("draft", "active"),
        }[target]
        if current["status"] not in allowed:
            raise StateError(
                "invalid_contract_transition",
                f"contract {contract_id} is {current['status']}; cannot become {target}",
            )
        if target == "active":
            berth = get_berth(conn, int(str(current["berth_id"])))
            _require_free(
                conn,
                berth,
                parse_date(str(current["start_date"]), "start"),
                parse_date(str(current["end_date"]), "end"),
                exclude_contract=contract_id,
            )
        conn.execute("UPDATE contracts SET status = ? WHERE id = ?", (target, contract_id))
        audit(conn, actor, target, "contract", contract_id)
    return get_contract(conn, contract_id)


def list_contracts(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", CONTRACT_STATUSES)
    rows = conn.execute(
        "SELECT c.*, b.code AS berth_code, v.name AS vessel_name FROM contracts c "
        "JOIN berths b ON b.id = c.berth_id JOIN vessels v ON v.id = c.vessel_id "
        "WHERE (? = '' OR c.status = ?) ORDER BY c.start_date, c.id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return [dict(row) for row in rows]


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
