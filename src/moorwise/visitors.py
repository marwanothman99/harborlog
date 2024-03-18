"""Visiting vessels: guest berthing for boats that are not customers yet.

A visitor is registered before arrival, assigned a berth for a planned
window, checked in on arrival, and billed per night after departure.
Berth assignment shares the reservation/contract occupancy check, so a
guest can never be promised a berth-night that a member already holds;
other guests assigned to the same berth block it from their arrival
until they depart. Invoicing needs a customer record (the office creates
one for the owner at payment time), exactly like every other invoice.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.bookings import occupancy_clashes
from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_berth
from moorwise.scheduling import Dimensions, berth_fits
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_interval,
    require_non_negative,
    require_positive,
    require_text,
)

VISITOR_STATUSES = ("expected", "arrived", "departed", "cancelled")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS visitors (
    id INTEGER PRIMARY KEY,
    vessel_name TEXT NOT NULL,
    registration TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
    draft_cm INTEGER NOT NULL CHECK (draft_cm > 0),
    arrived_on TEXT NOT NULL,
    departed_on TEXT,
    berth_id INTEGER REFERENCES berths(id),
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'expected'
        CHECK (status IN ('expected', 'arrived', 'departed', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (departed_on IS NULL OR departed_on > arrived_on)
);
CREATE INDEX IF NOT EXISTS visitors_status_arrival
    ON visitors (status, arrived_on);
CREATE INDEX IF NOT EXISTS visitors_berth_status
    ON visitors (berth_id, status);
"""


def _nights(visitor: dict[str, object]) -> int | None:
    departed = visitor["departed_on"]
    if departed is None:
        return None
    arrived = date.fromisoformat(str(visitor["arrived_on"]))
    return (date.fromisoformat(str(departed)) - arrived).days


def _with_totals(visitor: dict[str, object]) -> dict[str, object]:
    nights = _nights(visitor)
    visitor["nights"] = nights
    visitor["amount_cents"] = None if nights is None else nights * as_int(visitor["nightly_cents"])
    return visitor


def register_visitor(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_name: str,
    registration: str,
    owner_name: str,
    length_cm: int,
    beam_cm: int,
    draft_cm: int,
    arrived_on: str,
    nightly_cents: int,
) -> dict[str, object]:
    """Register an expected guest vessel; ``arrived_on`` is the planned arrival."""
    clean_name = require_text(vessel_name, "vessel_name")
    clean_reg = require_code(registration, "registration")
    clean_owner = require_text(owner_name, "owner_name")
    for field, value in (
        ("length_cm", length_cm),
        ("beam_cm", beam_cm),
        ("draft_cm", draft_cm),
    ):
        require_positive(value, field)
    require_non_negative(nightly_cents, "nightly_cents")
    arrival = parse_date(arrived_on, "arrived_on")
    with write_transaction(conn):
        clash = conn.execute(
            "SELECT id, status FROM visitors WHERE registration = ? "
            "AND status IN ('expected', 'arrived') LIMIT 1",
            (clean_reg,),
        ).fetchone()
        if clash:
            raise ConflictError(
                "visitor_already_registered",
                f"registration {clean_reg} is already {clash['status']} "
                f"as visitor {clash['id']}",
            )
        cur = conn.execute(
            "INSERT INTO visitors (vessel_name, registration, owner_name, "
            "length_cm, beam_cm, draft_cm, arrived_on, departed_on, berth_id, "
            "nightly_cents, status, invoiced_invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, 'expected', NULL, ?)",
            (
                clean_name,
                clean_reg,
                clean_owner,
                length_cm,
                beam_cm,
                draft_cm,
                arrival.isoformat(),
                nightly_cents,
                utc_now(),
            ),
        )
        visitor_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "register",
            "visitor",
            visitor_id,
            f"{clean_name} ({clean_reg}) expected {arrival.isoformat()}",
        )
    return get_visitor(conn, visitor_id)


def get_visitor(conn: sqlite3.Connection, visitor_id: int) -> dict[str, object]:
    require_positive(visitor_id, "visitor_id")
    found = fetch_one(
        conn,
        "SELECT v.*, b.code AS berth_code FROM visitors v "
        "LEFT JOIN berths b ON b.id = v.berth_id WHERE v.id = ?",
        visitor_id,
        "visitor",
    )
    return _with_totals(found)


def list_visitors(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", VISITOR_STATUSES)
    rows = conn.execute(
        "SELECT v.*, b.code AS berth_code FROM visitors v "
        "LEFT JOIN berths b ON b.id = v.berth_id "
        "WHERE (? = '' OR v.status = ?) ORDER BY v.arrived_on, v.id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return [_with_totals(row) for row in rows_to_dicts(rows)]


def assign_berth(
    conn: sqlite3.Connection,
    actor: str,
    visitor_id: int,
    berth_id: int,
    *,
    departs_on: str,
) -> dict[str, object]:
    """Assign a berth for the planned window ``[arrived_on, departs_on)``.

    The planned departure is used for the occupancy check only; the actual
    departure is recorded by :func:`depart`. Reassignment while expected or
    arrived is allowed and re-checks fit and occupancy from scratch.
    """
    departure = parse_date(departs_on, "departs_on")
    with write_transaction(conn):
        visitor = get_visitor(conn, visitor_id)
        if visitor["status"] not in ("expected", "arrived"):
            raise StateError(
                "visitor_not_assignable",
                f"visitor {visitor_id} is {visitor['status']}; "
                "only expected or arrived visitors can be assigned a berth",
            )
        arrival = date.fromisoformat(str(visitor["arrived_on"]))
        require_interval(arrival, departure, start_field="arrived_on")
        berth = get_berth(conn, berth_id)
        if berth["status"] != "available":
            raise StateError("berth_not_available", f"berth {berth['code']} is {berth['status']}")
        result = berth_fits(
            Dimensions(
                length_cm=as_int(visitor["length_cm"]),
                beam_cm=as_int(visitor["beam_cm"]),
                draft_cm=as_int(visitor["draft_cm"]),
            ),
            Dimensions(
                length_cm=as_int(berth["length_cm"]),
                beam_cm=as_int(berth["beam_cm"]),
                draft_cm=as_int(berth["draft_cm"]),
            ),
        )
        if not result.fits:
            raise ConflictError(
                "vessel_does_not_fit",
                f"visitor {visitor['vessel_name']} does not fit berth "
                f"{berth['code']}: " + "; ".join(result.reasons),
            )
        clashes = occupancy_clashes(conn, berth_id, arrival, departure)
        # Other guests hold their berth from arrival until they depart, so
        # any expected/arrived guest arriving before this one leaves clashes.
        guests = conn.execute(
            "SELECT id, vessel_name, arrived_on FROM visitors "
            "WHERE berth_id = ? AND id != ? "
            "AND status IN ('expected', 'arrived') AND arrived_on < ? "
            "ORDER BY arrived_on, id",
            (berth_id, visitor_id, departure.isoformat()),
        ).fetchall()
        clashes += [
            f"visitor {g['id']} {g['vessel_name']} (from {g['arrived_on']})" for g in guests
        ]
        if clashes:
            raise ConflictError(
                "berth_occupied",
                f"berth {berth['code']} is already promised: " + "; ".join(clashes),
            )
        conn.execute("UPDATE visitors SET berth_id = ? WHERE id = ?", (berth_id, visitor_id))
        audit(
            conn,
            actor,
            "assign",
            "visitor",
            visitor_id,
            f"berth {berth['code']} {arrival.isoformat()}..{departure.isoformat()}",
        )
    return get_visitor(conn, visitor_id)


def arrive(
    conn: sqlite3.Connection, actor: str, visitor_id: int, arrived_on: str = ""
) -> dict[str, object]:
    """Check an expected visitor in, optionally correcting the arrival date."""
    actual = parse_date(arrived_on, "arrived_on") if arrived_on else None
    with write_transaction(conn):
        visitor = get_visitor(conn, visitor_id)
        if visitor["status"] != "expected":
            raise StateError(
                "invalid_visitor_transition",
                f"visitor {visitor_id} is {visitor['status']}; cannot arrive",
            )
        when = actual or date.fromisoformat(str(visitor["arrived_on"]))
        conn.execute(
            "UPDATE visitors SET status = 'arrived', arrived_on = ? WHERE id = ?",
            (when.isoformat(), visitor_id),
        )
        audit(conn, actor, "arrive", "visitor", visitor_id, when.isoformat())
    return get_visitor(conn, visitor_id)


def depart(
    conn: sqlite3.Connection, actor: str, visitor_id: int, departed_on: str
) -> dict[str, object]:
    """Check an arrived visitor out; nights and amount due are computed."""
    departure = parse_date(departed_on, "departed_on")
    with write_transaction(conn):
        visitor = get_visitor(conn, visitor_id)
        if visitor["status"] != "arrived":
            raise StateError(
                "invalid_visitor_transition",
                f"visitor {visitor_id} is {visitor['status']}; cannot depart",
            )
        arrival = date.fromisoformat(str(visitor["arrived_on"]))
        require_interval(arrival, departure, start_field="arrived_on")
        conn.execute(
            "UPDATE visitors SET status = 'departed', departed_on = ? WHERE id = ?",
            (departure.isoformat(), visitor_id),
        )
        nights = (departure - arrival).days
        amount = nights * as_int(visitor["nightly_cents"])
        audit(
            conn,
            actor,
            "depart",
            "visitor",
            visitor_id,
            f"{departure.isoformat()} after {nights} night(s), {amount} cents due",
        )
    return get_visitor(conn, visitor_id)


def cancel_visitor(conn: sqlite3.Connection, actor: str, visitor_id: int) -> dict[str, object]:
    with write_transaction(conn):
        visitor = get_visitor(conn, visitor_id)
        if visitor["status"] != "expected":
            raise StateError(
                "invalid_visitor_transition",
                f"visitor {visitor_id} is {visitor['status']}; cannot cancel",
            )
        conn.execute("UPDATE visitors SET status = 'cancelled' WHERE id = ?", (visitor_id,))
        audit(conn, actor, "cancel", "visitor", visitor_id)
    return get_visitor(conn, visitor_id)


def invoice_visitor(
    conn: sqlite3.Connection,
    actor: str,
    visitor_id: int,
    *,
    customer_id: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice a departed visitor once: nights x nightly rate, as a draft."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        visitor = get_visitor(conn, visitor_id)
        if visitor["status"] != "departed":
            raise StateError(
                "visitor_not_departed",
                f"visitor {visitor_id} is {visitor['status']}; "
                "only departed visitors can be invoiced",
            )
        if visitor["invoiced_invoice_id"] is not None:
            raise StateError(
                "visitor_already_invoiced",
                f"visitor {visitor_id} was already invoiced on "
                f"invoice {visitor['invoiced_invoice_id']}",
            )
        nights = _nights(visitor)
        if nights is None:  # departed status guarantees departed_on; stay loud
            raise StateError("visitor_not_departed", f"visitor {visitor_id} has no departure date")
        if as_int(visitor["nightly_cents"]) == 0:
            raise StateError(
                "no_visitor_charge",
                f"visitor {visitor_id} stayed at a zero nightly rate; "
                "there is nothing to invoice",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=customer_id,
            due_date=due_date,
            lines=[
                (
                    f"Guest berthing {visitor['vessel_name']} "
                    f"({visitor['registration']}) "
                    f"{visitor['arrived_on']} to {visitor['departed_on']}",
                    nights,
                    as_int(visitor["nightly_cents"]),
                )
            ],
        )
        invoice_id = as_int(invoice["id"])
        conn.execute(
            "UPDATE visitors SET invoiced_invoice_id = ? WHERE id = ?",
            (invoice_id, visitor_id),
        )
        audit(
            conn,
            actor,
            "invoice",
            "visitor",
            visitor_id,
            f"invoice {invoice_id} for {nights} night(s)",
        )
    return invoice


def visitors_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Arrivals by month, invoiced guest revenue, and who is in port now."""
    arrivals = conn.execute(
        "SELECT substr(arrived_on, 1, 7) AS month, COUNT(*) AS arrivals "
        "FROM visitors WHERE status IN ('arrived', 'departed') "
        "GROUP BY month ORDER BY month"
    ).fetchall()
    revenue = int(
        conn.execute(
            "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) "
            "FROM visitors v JOIN invoice_lines l "
            "ON l.invoice_id = v.invoiced_invoice_id"
        ).fetchone()[0]
    )
    counts = {
        str(row["status"]): int(row["n"])
        for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM visitors GROUP BY status"
        ).fetchall()
    }
    return {
        "arrivals_by_month": [
            {"month": row["month"], "arrivals": int(row["arrivals"])} for row in arrivals
        ],
        "invoiced_revenue_cents": revenue,
        "in_port": counts.get("arrived", 0),
        "expected": counts.get("expected", 0),
        "departed": counts.get("departed", 0),
        "cancelled": counts.get("cancelled", 0),
    }
