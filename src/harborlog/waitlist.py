"""Waitlist: vessels waiting for a berth that fits and is free."""

from __future__ import annotations

import sqlite3

from harborlog.bookings import vessel_dimensions
from harborlog.errors import StateError
from harborlog.registry import get_vessel
from harborlog.scheduling import berth_fits
from harborlog.store import as_int, audit, fetch_one, utc_now, write_transaction
from harborlog.validate import (
    parse_date,
    require_choice,
    require_interval,
    require_positive,
)

WAITLIST_STATUSES = ("waiting", "offered", "placed", "withdrawn")


def join_waitlist(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    desired_start: str,
    desired_end: str,
    needs_power: bool = False,
    needs_water: bool = False,
) -> dict[str, object]:
    start = parse_date(desired_start, "desired_start")
    end = parse_date(desired_end, "desired_end")
    require_interval(start, end, start_field="desired_start")
    with write_transaction(conn):
        get_vessel(conn, vessel_id)
        cur = conn.execute(
            "INSERT INTO waitlist (vessel_id, desired_start, desired_end, "
            "needs_power, needs_water, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'waiting', ?)",
            (vessel_id, desired_start, desired_end, int(needs_power), int(needs_water), utc_now()),
        )
        entry_id = int(cur.lastrowid or 0)
        audit(conn, actor, "join", "waitlist", entry_id)
    return get_waitlist_entry(conn, entry_id)


def get_waitlist_entry(conn: sqlite3.Connection, entry_id: int) -> dict[str, object]:
    require_positive(entry_id, "waitlist_id")
    return fetch_one(
        conn,
        "SELECT w.*, v.name AS vessel_name FROM waitlist w "
        "JOIN vessels v ON v.id = w.vessel_id WHERE w.id = ?",
        entry_id,
        "waitlist",
    )


def waitlist_matches(conn: sqlite3.Connection, entry_id: int) -> list[dict[str, object]]:
    """Available berths that fit the vessel and are free for the whole window.

    Occupancy for every candidate berth is fetched in one batched query;
    the per-berth work after that is pure interval arithmetic.
    """
    entry = get_waitlist_entry(conn, entry_id)
    vessel = get_vessel(conn, as_int(entry["vessel_id"]))
    start = parse_date(str(entry["desired_start"]), "desired_start")
    end = parse_date(str(entry["desired_end"]), "desired_end")
    candidates = [
        dict(berth)
        for berth in conn.execute(
            "SELECT * FROM berths WHERE status = 'available' "
            "AND (? = 0 OR has_power = 1) AND (? = 0 OR has_water = 1) ORDER BY code",
            (as_int(entry["needs_power"]), as_int(entry["needs_water"])),
        ).fetchall()
        if berth_fits(vessel_dimensions(vessel), vessel_dimensions(dict(berth))).fits
    ]
    if not candidates:
        return []
    busy: set[int] = set()
    for row in conn.execute(
        "SELECT berth_id FROM reservations WHERE status IN ('booked', 'checked_in') "
        "AND start_date < ? AND ? < end_date "
        "UNION SELECT berth_id FROM contracts WHERE status = 'active' "
        "AND start_date < ? AND ? < end_date",
        (end.isoformat(), start.isoformat(), end.isoformat(), start.isoformat()),
    ).fetchall():
        busy.add(int(row[0]))
    return [c for c in candidates if as_int(c["id"]) not in busy]


def transition_waitlist(
    conn: sqlite3.Connection, actor: str, entry_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", WAITLIST_STATUSES)
    allowed: dict[str, tuple[str, ...]] = {
        "offered": ("waiting",),
        "placed": ("waiting", "offered"),
        "withdrawn": ("waiting", "offered"),
        "waiting": (),
    }
    with write_transaction(conn):
        entry = get_waitlist_entry(conn, entry_id)
        if entry["status"] not in allowed[target]:
            raise StateError(
                "invalid_waitlist_transition",
                f"waitlist entry {entry_id} is {entry['status']}; cannot become {target}",
            )
        conn.execute("UPDATE waitlist SET status = ? WHERE id = ?", (target, entry_id))
        audit(conn, actor, target, "waitlist", entry_id)
    return get_waitlist_entry(conn, entry_id)
