"""Regattas: race entries, results, and entry-fee invoicing.

Entries are taken only while a regatta is open and strictly before race
day. Capacity counts every entry that has not withdrawn, so a boat that
finishes or does not finish still holds its place on the start line;
withdrawing frees the place but not the sail number, which stays unique
within the regatta for the record.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise.billing import create_invoice
from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.registry import get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

REGATTA_STATUSES = ("open", "closed", "finished", "cancelled")
ENTRY_STATUSES = ("entered", "withdrawn", "finished", "dnf")
# Entries holding a place against max_entries: everyone but withdrawals.
ACTIVE_ENTRY_STATUSES = ("entered", "finished", "dnf")

_REGATTA_TRANSITIONS = {
    "open": ("closed", "cancelled"),
    "closed": ("finished", "cancelled"),
    "finished": (),
    "cancelled": (),
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS regattas (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    race_date TEXT NOT NULL,
    entry_fee_cents INTEGER NOT NULL CHECK (entry_fee_cents >= 0),
    max_entries INTEGER NOT NULL CHECK (max_entries > 0),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'closed', 'finished', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS regatta_entries (
    id INTEGER PRIMARY KEY,
    regatta_id INTEGER NOT NULL REFERENCES regattas(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    sail_number TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'entered'
        CHECK (status IN ('entered', 'withdrawn', 'finished', 'dnf')),
    finish_seconds INTEGER CHECK (finish_seconds IS NULL OR finish_seconds > 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    UNIQUE (regatta_id, sail_number)
);
CREATE INDEX IF NOT EXISTS regatta_entries_regatta_status
    ON regatta_entries (regatta_id, status);
"""

_ENTRY_SELECT = (
    "SELECT e.*, v.name AS vessel_name, v.customer_id AS customer_id, "
    "r.name AS regatta_name, r.race_date AS race_date, "
    "r.entry_fee_cents AS entry_fee_cents "
    "FROM regatta_entries e JOIN vessels v ON v.id = e.vessel_id "
    "JOIN regattas r ON r.id = e.regatta_id"
)


def _normalise_sail_number(sail_number: str) -> str:
    normalised = "".join(sail_number.split()).upper()
    if not normalised:
        raise ValidationError("blank_field", "sail_number must not be blank")
    if len(normalised) > 16:
        raise ValidationError("field_too_long", "sail_number must be at most 16 characters")
    return normalised


def create_regatta(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    race_date: str,
    entry_fee_cents: int,
    max_entries: int,
) -> dict[str, object]:
    clean_name = require_text(name, "name")
    day = parse_date(race_date, "race_date")
    require_non_negative(entry_fee_cents, "entry_fee_cents")
    require_positive(max_entries, "max_entries")
    with write_transaction(conn):
        cur = conn.execute(
            "INSERT INTO regattas (name, race_date, entry_fee_cents, "
            "max_entries, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
            (clean_name, day.isoformat(), entry_fee_cents, max_entries, utc_now()),
        )
        regatta_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "regatta", regatta_id, clean_name)
    return get_regatta(conn, regatta_id)


def get_regatta(conn: sqlite3.Connection, regatta_id: int) -> dict[str, object]:
    require_positive(regatta_id, "regatta_id")
    return fetch_one(conn, "SELECT * FROM regattas WHERE id = ?", regatta_id, "regatta")


def list_regattas(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", REGATTA_STATUSES)
    rows = conn.execute(
        "SELECT * FROM regattas WHERE (? = '' OR status = ?) " "ORDER BY race_date, id LIMIT ?",
        (status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def transition_regatta(
    conn: sqlite3.Connection, actor: str, regatta_id: int, target: str
) -> dict[str, object]:
    require_choice(target, "status", REGATTA_STATUSES)
    with write_transaction(conn):
        current = get_regatta(conn, regatta_id)
        allowed = _REGATTA_TRANSITIONS[str(current["status"])]
        if target not in allowed:
            raise StateError(
                "invalid_regatta_transition",
                f"regatta {regatta_id} is {current['status']}; " f"it cannot become {target}",
            )
        conn.execute("UPDATE regattas SET status = ? WHERE id = ?", (target, regatta_id))
        audit(conn, actor, target, "regatta", regatta_id)
    return get_regatta(conn, regatta_id)


def enter_regatta(
    conn: sqlite3.Connection,
    actor: str,
    *,
    regatta_id: int,
    vessel_id: int,
    sail_number: str,
    today: date | None = None,
) -> dict[str, object]:
    """Enter one vessel; entries close on race day, not after it."""
    clean_sail = _normalise_sail_number(sail_number)
    entered_on = today or date.today()
    with write_transaction(conn):
        # Re-read inside the lock so the capacity, vessel, and sail-number
        # checks below cannot race another entry for the last place.
        regatta = get_regatta(conn, regatta_id)
        if regatta["status"] != "open":
            raise StateError(
                "regatta_not_open",
                f"regatta {regatta_id} is {regatta['status']}; "
                "entries are taken only while it is open",
            )
        race_day = parse_date(str(regatta["race_date"]), "race_date")
        if entered_on >= race_day:
            raise StateError(
                "entries_closed",
                f"entries for regatta {regatta_id} closed before race day "
                f"{race_day.isoformat()}",
            )
        vessel = get_vessel(conn, vessel_id)
        if vessel["status"] != "active":
            raise StateError(
                "vessel_not_active",
                f"vessel {vessel_id} is {vessel['status']}; " "only active vessels can be entered",
            )
        duplicate_vessel = conn.execute(
            "SELECT id FROM regatta_entries WHERE regatta_id = ? AND vessel_id = ? "
            "AND status IN ('entered', 'finished', 'dnf')",
            (regatta_id, vessel_id),
        ).fetchone()
        if duplicate_vessel:
            raise ConflictError(
                "vessel_already_entered",
                f"vessel {vessel_id} already has entry {duplicate_vessel[0]} "
                f"in regatta {regatta_id}",
            )
        duplicate_sail = conn.execute(
            "SELECT id FROM regatta_entries WHERE regatta_id = ? AND sail_number = ?",
            (regatta_id, clean_sail),
        ).fetchone()
        if duplicate_sail:
            raise ConflictError(
                "sail_number_taken",
                f"sail number {clean_sail} is already used in regatta "
                f"{regatta_id} (entry {duplicate_sail[0]})",
            )
        taken = int(
            conn.execute(
                "SELECT COUNT(*) FROM regatta_entries WHERE regatta_id = ? "
                "AND status IN ('entered', 'finished', 'dnf')",
                (regatta_id,),
            ).fetchone()[0]
        )
        if taken >= as_int(regatta["max_entries"]):
            raise ConflictError(
                "regatta_full",
                f"regatta {regatta_id} already has {taken} entries; "
                f"the limit is {regatta['max_entries']}",
            )
        cur = conn.execute(
            "INSERT INTO regatta_entries (regatta_id, vessel_id, sail_number, "
            "status, created_at) VALUES (?, ?, ?, 'entered', ?)",
            (regatta_id, vessel_id, clean_sail, utc_now()),
        )
        entry_id = int(cur.lastrowid or 0)
        audit(conn, actor, "enter", "regatta_entry", entry_id, clean_sail)
    return get_entry(conn, entry_id)


def get_entry(conn: sqlite3.Connection, entry_id: int) -> dict[str, object]:
    require_positive(entry_id, "entry_id")
    return fetch_one(conn, _ENTRY_SELECT + " WHERE e.id = ?", entry_id, "regatta_entry")


def list_entries(
    conn: sqlite3.Connection,
    *,
    regatta_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if status:
        require_choice(status, "status", ENTRY_STATUSES)
    rows = conn.execute(
        _ENTRY_SELECT + " WHERE (? = 0 OR e.regatta_id = ?) AND (? = '' OR e.status = ?) "
        "ORDER BY e.regatta_id, e.id LIMIT ?",
        (regatta_id, regatta_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def withdraw_entry(conn: sqlite3.Connection, actor: str, entry_id: int) -> dict[str, object]:
    with write_transaction(conn):
        entry = get_entry(conn, entry_id)
        if entry["status"] != "entered":
            raise StateError(
                "invalid_entry_transition",
                f"entry {entry_id} is {entry['status']}; " "only an entered boat can withdraw",
            )
        conn.execute("UPDATE regatta_entries SET status = 'withdrawn' WHERE id = ?", (entry_id,))
        audit(conn, actor, "withdrawn", "regatta_entry", entry_id)
    return get_entry(conn, entry_id)


def record_result(
    conn: sqlite3.Connection, actor: str, entry_id: int, finish_seconds: int
) -> dict[str, object]:
    """Record (or correct) a finishing time; the boat becomes finished."""
    require_positive(finish_seconds, "finish_seconds")
    with write_transaction(conn):
        entry = get_entry(conn, entry_id)
        if entry["status"] not in ("entered", "finished"):
            raise StateError(
                "invalid_entry_transition",
                f"entry {entry_id} is {entry['status']}; "
                "only an entered or finished boat can record a result",
            )
        conn.execute(
            "UPDATE regatta_entries SET status = 'finished', finish_seconds = ? " "WHERE id = ?",
            (finish_seconds, entry_id),
        )
        audit(conn, actor, "finished", "regatta_entry", entry_id, str(finish_seconds))
    return get_entry(conn, entry_id)


def mark_dnf(conn: sqlite3.Connection, actor: str, entry_id: int) -> dict[str, object]:
    """Mark an entered boat did-not-finish; it keeps its place and no time."""
    with write_transaction(conn):
        entry = get_entry(conn, entry_id)
        if entry["status"] != "entered":
            raise StateError(
                "invalid_entry_transition",
                f"entry {entry_id} is {entry['status']}; " "only an entered boat can be marked dnf",
            )
        conn.execute(
            "UPDATE regatta_entries SET status = 'dnf', finish_seconds = NULL " "WHERE id = ?",
            (entry_id,),
        )
        audit(conn, actor, "dnf", "regatta_entry", entry_id)
    return get_entry(conn, entry_id)


def invoice_entry_fee(
    conn: sqlite3.Connection, actor: str, *, entry_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for one entry fee, exactly once, to the vessel owner."""
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        entry = get_entry(conn, entry_id)
        if entry["status"] == "withdrawn":
            raise StateError(
                "entry_withdrawn",
                f"entry {entry_id} withdrew; there is no fee to invoice",
            )
        fee = as_int(entry["entry_fee_cents"])
        if fee == 0:
            raise StateError(
                "no_entry_fee",
                f"regatta {entry['regatta_id']} charges no entry fee",
            )
        if entry["invoiced_invoice_id"] is not None:
            raise StateError(
                "entry_already_invoiced",
                f"entry {entry_id} was already invoiced as "
                f"invoice {entry['invoiced_invoice_id']}",
            )
        invoice = create_invoice(
            conn,
            actor,
            customer_id=as_int(entry["customer_id"]),
            due_date=due_date,
            lines=[
                (
                    f"Entry fee for {entry['regatta_name']} " f"({entry['sail_number']})",
                    1,
                    fee,
                )
            ],
        )
        conn.execute(
            "UPDATE regatta_entries SET invoiced_invoice_id = ? WHERE id = ?",
            (as_int(invoice["id"]), entry_id),
        )
        audit(conn, actor, "invoice", "regatta_entry", entry_id)
    return invoice


def regatta_results(conn: sqlite3.Connection, regatta_id: int) -> list[dict[str, object]]:
    """Entries fastest first; boats without a time sort last, by entry."""
    get_regatta(conn, regatta_id)
    rows = conn.execute(
        _ENTRY_SELECT + " WHERE e.regatta_id = ? "
        "ORDER BY e.finish_seconds IS NULL, e.finish_seconds, e.id",
        (regatta_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def regattas_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Per-regatta entry counts and invoiced entry fees, with totals."""
    rows = rows_to_dicts(
        conn.execute(
            "SELECT r.id AS regatta_id, r.name AS name, r.race_date AS race_date, "
            "r.status AS status, r.entry_fee_cents AS entry_fee_cents, "
            "r.max_entries AS max_entries, "
            "SUM(CASE WHEN e.status IN ('entered', 'finished', 'dnf') "
            "THEN 1 ELSE 0 END) AS entries, "
            "SUM(CASE WHEN e.status = 'withdrawn' THEN 1 ELSE 0 END) AS withdrawn, "
            "SUM(CASE WHEN e.invoiced_invoice_id IS NOT NULL "
            "THEN r.entry_fee_cents ELSE 0 END) AS fees_invoiced_cents "
            "FROM regattas r LEFT JOIN regatta_entries e ON e.regatta_id = r.id "
            "GROUP BY r.id ORDER BY r.race_date, r.id"
        ).fetchall()
    )
    for row in rows:
        # SUM over the empty side of the LEFT JOIN yields NULL, not zero.
        for field in ("entries", "withdrawn", "fees_invoiced_cents"):
            if row[field] is None:
                row[field] = 0
    return {
        "regattas": rows,
        "total_entries": sum(as_int(row["entries"]) for row in rows),
        "total_fees_invoiced_cents": sum(as_int(row["fees_invoiced_cents"]) for row in rows),
    }
