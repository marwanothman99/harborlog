"""Haul-out and boatyard: yard spaces, lifts, launches, and storage billing.

A haul-out occupies its yard space over the half-open interval
``[lift_on, launch_on)``: the launch day frees the space for the next
vessel, mirroring the reservation convention. A haul-out with no launch
date yet blocks its space indefinitely until one is set, because ashore
storage has no promised end until the vessel goes back in the water.
Draft is irrelevant ashore, so the fit check passes the vessel's own
draft as the space draft and only length and beam (plus clearance) bind.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.bookings import vessel_dimensions
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_vessel
from moorwise.scheduling import Dimensions, berth_fits
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_non_negative,
    require_positive,
)

SPACE_STATUSES = ("available", "maintenance", "closed")
HAUL_OUT_STATUSES = ("scheduled", "in_yard", "launched", "cancelled")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS yard_spaces (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS haul_outs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    space_id INTEGER NOT NULL REFERENCES yard_spaces(id),
    lift_on TEXT NOT NULL,
    launch_on TEXT,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'in_yard', 'launched', 'cancelled')),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (launch_on IS NULL OR launch_on > lift_on)
);
CREATE INDEX IF NOT EXISTS haul_outs_space_status
    ON haul_outs (space_id, status, lift_on);
"""


def create_space(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    length_cm: int,
    beam_cm: int,
) -> dict[str, object]:
    clean_code = require_code(code, "code")
    require_positive(length_cm, "length_cm")
    require_positive(beam_cm, "beam_cm")
    with write_transaction(conn):
        clash = conn.execute("SELECT id FROM yard_spaces WHERE code = ?", (clean_code,)).fetchone()
        if clash:
            raise ConflictError("duplicate_yard_space_code", f"yard space code {clean_code} exists")
        cur = conn.execute(
            "INSERT INTO yard_spaces (code, length_cm, beam_cm, status, created_at) "
            "VALUES (?, ?, ?, 'available', ?)",
            (clean_code, length_cm, beam_cm, utc_now()),
        )
        space_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "yard_space", space_id, clean_code)
    return get_space(conn, space_id)


def get_space(conn: sqlite3.Connection, space_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT * FROM yard_spaces WHERE id = ?",
        require_positive(space_id, "space_id"),
        "yard_space",
    )


def list_spaces(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", SPACE_STATUSES)
    rows = conn.execute(
        "SELECT * FROM yard_spaces WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def set_space_status(
    conn: sqlite3.Connection, actor: str, space_id: int, status: str
) -> dict[str, object]:
    require_choice(status, "status", SPACE_STATUSES)
    with write_transaction(conn):
        get_space(conn, space_id)
        if status != "available":
            active = conn.execute(
                "SELECT COUNT(*) FROM haul_outs WHERE space_id = ? "
                "AND status IN ('scheduled', 'in_yard')",
                (space_id,),
            ).fetchone()[0]
            if active:
                raise StateError(
                    "yard_space_has_haul_outs",
                    f"yard space {space_id} has {active} scheduled/in-yard "
                    "haul-out(s); launch or cancel them first",
                )
        conn.execute("UPDATE yard_spaces SET status = ? WHERE id = ?", (status, space_id))
        audit(conn, actor, status, "yard_space", space_id)
    return get_space(conn, space_id)


def _check_space_fit(vessel: dict[str, object], space: dict[str, object]) -> None:
    vessel_dims = vessel_dimensions(vessel)
    space_dims = Dimensions(
        length_cm=as_int(space["length_cm"]),
        beam_cm=as_int(space["beam_cm"]),
        # Draft does not bind ashore; the vessel's own draft always fits.
        draft_cm=vessel_dims.draft_cm,
    )
    result = berth_fits(vessel_dims, space_dims)
    if not result.fits:
        raise ConflictError(
            "vessel_does_not_fit",
            f"vessel {vessel['id']} does not fit yard space {space['code']}: "
            + "; ".join(result.reasons),
        )


def _require_space_free(
    conn: sqlite3.Connection,
    space: dict[str, object],
    lift: date,
    launch: date | None,
    *,
    exclude_haul_out: int = 0,
) -> None:
    """Refuse when a scheduled/in-yard haul-out overlaps [lift, launch).

    A null launch on either side is open-ended: an existing open-ended
    haul-out blocks every later lift, and a new open-ended haul-out
    clashes with anything scheduled after its lift.
    """
    rows = conn.execute(
        "SELECT id, lift_on, launch_on FROM haul_outs WHERE space_id = ? "
        "AND status IN ('scheduled', 'in_yard') AND id != ? "
        "AND (launch_on IS NULL OR ? < launch_on) "
        "AND (? IS NULL OR lift_on < ?) ORDER BY lift_on, id",
        (
            as_int(space["id"]),
            exclude_haul_out,
            lift.isoformat(),
            launch.isoformat() if launch else None,
            launch.isoformat() if launch else None,
        ),
    ).fetchall()
    if rows:
        clashes = ", ".join(
            f"haul-out {row['id']} ({row['lift_on']} to {row['launch_on'] or 'open'})"
            for row in rows
        )
        raise ConflictError(
            "yard_space_occupied",
            f"yard space {space['code']} is occupied: {clashes}",
        )


def schedule_haul_out(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    space_id: int,
    lift_on: str,
    launch_on: str = "",
    daily_cents: int,
) -> dict[str, object]:
    lift = parse_date(lift_on, "lift_on")
    launch = parse_date(launch_on, "launch_on") if launch_on else None
    if launch is not None and launch <= lift:
        raise StateError(
            "invalid_haul_out_interval",
            f"launch_on {launch_on} must be after lift_on {lift_on}",
        )
    require_non_negative(daily_cents, "daily_cents")
    with write_transaction(conn):
        vessel = get_vessel(conn, vessel_id)
        space = get_space(conn, space_id)
        if space["status"] != "available":
            raise StateError(
                "yard_space_unavailable",
                f"yard space {space['code']} is {space['status']}",
            )
        _check_space_fit(vessel, space)
        _require_space_free(conn, space, lift, launch)
        cur = conn.execute(
            "INSERT INTO haul_outs (vessel_id, space_id, lift_on, launch_on, "
            "status, daily_cents, created_at) "
            "VALUES (?, ?, ?, ?, 'scheduled', ?, ?)",
            (
                vessel_id,
                space_id,
                lift.isoformat(),
                launch.isoformat() if launch else None,
                daily_cents,
                utc_now(),
            ),
        )
        haul_id = int(cur.lastrowid or 0)
        audit(conn, actor, "schedule", "haul_out", haul_id, str(space["code"]))
    return get_haul_out(conn, haul_id)


def get_haul_out(conn: sqlite3.Connection, haul_id: int) -> dict[str, object]:
    return fetch_one(
        conn,
        "SELECT h.*, s.code AS space_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM haul_outs h "
        "JOIN yard_spaces s ON s.id = h.space_id "
        "JOIN vessels v ON v.id = h.vessel_id WHERE h.id = ?",
        require_positive(haul_id, "haul_id"),
        "haul_out",
    )


def list_haul_outs(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", HAUL_OUT_STATUSES)
    rows = conn.execute(
        "SELECT h.*, s.code AS space_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM haul_outs h "
        "JOIN yard_spaces s ON s.id = h.space_id "
        "JOIN vessels v ON v.id = h.vessel_id "
        "WHERE (? = '' OR h.status = ?) ORDER BY h.lift_on, h.id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_yard": ("scheduled",),
    "launched": ("in_yard",),
    "cancelled": ("scheduled", "in_yard"),
}


def transition_haul_out(
    conn: sqlite3.Connection,
    actor: str,
    haul_id: int,
    target: str,
    *,
    launch_on: str = "",
) -> dict[str, object]:
    require_choice(target, "status", HAUL_OUT_STATUSES)
    launch = parse_date(launch_on, "launch_on") if launch_on else None
    with write_transaction(conn):
        current = get_haul_out(conn, haul_id)
        if current["status"] not in _TRANSITIONS.get(target, ()):
            raise StateError(
                "invalid_haul_out_transition",
                f"haul-out {haul_id} is {current['status']}; cannot become {target}",
            )
        lift = parse_date(str(current["lift_on"]), "lift_on")
        if target == "launched":
            effective = launch
            if effective is None and current["launch_on"]:
                effective = parse_date(str(current["launch_on"]), "launch_on")
            if effective is None:
                raise StateError(
                    "launch_date_required",
                    f"haul-out {haul_id} has no launch date; pass launch_on",
                )
            if effective <= lift:
                raise StateError(
                    "invalid_haul_out_interval",
                    f"launch_on {effective.isoformat()} must be after "
                    f"lift_on {lift.isoformat()}",
                )
            conn.execute(
                "UPDATE haul_outs SET status = 'launched', launch_on = ? WHERE id = ?",
                (effective.isoformat(), haul_id),
            )
        else:
            conn.execute("UPDATE haul_outs SET status = ? WHERE id = ?", (target, haul_id))
        audit(conn, actor, target, "haul_out", haul_id)
    return get_haul_out(conn, haul_id)


def invoice_haul_out(
    conn: sqlite3.Connection,
    actor: str,
    *,
    haul_id: int,
    due_date: str,
) -> dict[str, object]:
    """Draft invoice for the days ashore, billed to the vessel's customer."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        haul = get_haul_out(conn, haul_id)
        if haul["status"] != "launched":
            raise StateError(
                "haul_out_not_launched",
                f"haul-out {haul_id} is {haul['status']}; only launched "
                "haul-outs can be invoiced",
            )
        if haul["invoiced_invoice_id"] is not None:
            raise StateError(
                "haul_out_already_invoiced",
                f"haul-out {haul_id} was already invoiced as "
                f"invoice {haul['invoiced_invoice_id']}",
            )
        lift = parse_date(str(haul["lift_on"]), "lift_on")
        launch = parse_date(str(haul["launch_on"]), "launch_on")
        days = (launch - lift).days
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(haul["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Haul-out {haul_id} yard space {haul['space_code']} "
                    f"{haul['lift_on']}..{haul['launch_on']} ({days} days ashore)",
                    days,
                    as_int(haul["daily_cents"]),
                )
            ],
        )
        conn.execute(
            "UPDATE haul_outs SET invoiced_invoice_id = ? WHERE id = ?",
            (as_int(invoice["id"]), haul_id),
        )
        audit(conn, actor, "invoice", "haul_out", haul_id)
        return invoice


def yard_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Space occupancy now, plus every vessel ashore and its days in the yard."""
    spaces = list_spaces(conn)
    occupied_ids = {
        int(row[0])
        for row in conn.execute(
            "SELECT DISTINCT space_id FROM haul_outs WHERE status = 'in_yard'"
        ).fetchall()
    }
    in_yard: list[dict[str, object]] = []
    for haul in list_haul_outs(conn, status="in_yard"):
        lift = parse_date(str(haul["lift_on"]), "lift_on")
        in_yard.append(
            {
                "haul_out_id": haul["id"],
                "vessel_id": haul["vessel_id"],
                "vessel_name": haul["vessel_name"],
                "space_id": haul["space_id"],
                "space_code": haul["space_code"],
                "lift_on": haul["lift_on"],
                "launch_on": haul["launch_on"],
                "days_ashore": (today - lift).days,
                "daily_cents": haul["daily_cents"],
            }
        )
    return {
        "as_of": today.isoformat(),
        "spaces_total": len(spaces),
        "spaces_occupied": len(occupied_ids),
        "spaces_free": sum(
            1
            for space in spaces
            if space["status"] == "available" and as_int(space["id"]) not in occupied_ids
        ),
        "in_yard": in_yard,
    }
