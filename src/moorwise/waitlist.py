"""Waitlist: vessels waiting for a berth that fits and is free."""

from __future__ import annotations

import sqlite3

from moorwise.bookings import occupancy_clashes, vessel_dimensions
from moorwise.errors import NotFoundError
from moorwise.registry import get_vessel
from moorwise.scheduling import berth_fits
from moorwise.store import audit, row_dict, utc_now, write_transaction
from moorwise.validate import parse_date, require_interval, require_positive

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
    row = conn.execute(
        "SELECT w.*, v.name AS vessel_name FROM waitlist w "
        "JOIN vessels v ON v.id = w.vessel_id WHERE w.id = ?",
        (entry_id,),
    ).fetchone()
    found = row_dict(row)
    if found is None:
        raise NotFoundError("waitlist_not_found", f"waitlist entry {entry_id} does not exist")
    return found


def waitlist_matches(conn: sqlite3.Connection, entry_id: int) -> list[dict[str, object]]:
    """Available berths that fit the vessel and are free for the whole window."""
    entry = get_waitlist_entry(conn, entry_id)
    vessel = get_vessel(conn, int(str(entry["vessel_id"])))
    start = parse_date(str(entry["desired_start"]), "desired_start")
    end = parse_date(str(entry["desired_end"]), "desired_end")
    matches: list[dict[str, object]] = []
    for berth in conn.execute(
        "SELECT * FROM berths WHERE status = 'available' "
        "AND (? = 0 OR has_power = 1) AND (? = 0 OR has_water = 1) ORDER BY code",
        (int(str(entry["needs_power"])), int(str(entry["needs_water"]))),
    ).fetchall():
        candidate = dict(berth)
        if not berth_fits(vessel_dimensions(vessel), vessel_dimensions(candidate)).fits:
            continue
        if occupancy_clashes(conn, int(str(candidate["id"])), start, end):
            continue
        matches.append(candidate)
    return matches
