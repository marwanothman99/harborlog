"""Utility billing runs: turn meter readings into one invoice per berth."""

from __future__ import annotations

import sqlite3

from moorwise.billing import UTILITY_RATE_CENTS, create_invoice, utility_charge_cents
from moorwise.errors import StateError
from moorwise.registry import get_berth, get_customer
from moorwise.store import as_int, audit, write_transaction
from moorwise.validate import parse_date


def unbilled_consumption(conn: sqlite3.Connection, berth_id: int) -> list[dict[str, object]]:
    """Readings not yet invoiced, each with consumption vs its predecessor."""
    rows = conn.execute(
        "SELECT m.id, m.utility, m.reading, m.reading_date, "
        "(SELECT p.reading FROM meter_readings p WHERE p.berth_id = m.berth_id "
        "AND p.utility = m.utility AND p.reading_date < m.reading_date "
        "ORDER BY p.reading_date DESC LIMIT 1) AS previous_reading "
        "FROM meter_readings m WHERE m.berth_id = ? "
        "AND m.invoiced_invoice_id IS NULL ORDER BY m.reading_date, m.id",
        (berth_id,),
    ).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        previous = row["previous_reading"]
        consumption = None if previous is None else int(row["reading"]) - int(previous)
        charge = (
            None if consumption is None else utility_charge_cents(str(row["utility"]), consumption)
        )
        result.append(
            {
                "reading_id": int(row["id"]),
                "utility": row["utility"],
                "reading": int(row["reading"]),
                "reading_date": row["reading_date"],
                "consumption": consumption,
                "charge_cents": charge,
            }
        )
    return result


def bill_berth_utilities(
    conn: sqlite3.Connection,
    actor: str,
    *,
    berth_id: int,
    customer_id: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice every unbilled reading with known consumption for one berth.

    The first reading of a meter has no predecessor, so its consumption is
    unknown: it stays unbilled and is reported, never guessed.
    """
    parse_date(due_date, "due_date")
    with write_transaction(conn):
        berth = get_berth(conn, berth_id)
        get_customer(conn, customer_id)
        pending = unbilled_consumption(conn, berth_id)
        billable = [row for row in pending if row["consumption"] is not None]
        skipped = [row for row in pending if row["consumption"] is None]
        if not billable:
            raise StateError(
                "nothing_to_bill",
                f"berth {berth['code']} has no unbilled consumption",
            )
        lines = [
            (
                f"{row['utility']} at berth {berth['code']} "
                f"to {row['reading_date']}: {row['consumption']} units",
                1,
                as_int(row["charge_cents"]),
            )
            for row in billable
        ]
        invoice = create_invoice(
            conn, actor, customer_id=customer_id, due_date=due_date, lines=lines
        )
        for row in billable:
            conn.execute(
                "UPDATE meter_readings SET invoiced_invoice_id = ? WHERE id = ?",
                (as_int(invoice["id"]), as_int(row["reading_id"])),
            )
        audit(conn, actor, "bill_utilities", "berth", berth_id)
    return {"invoice": invoice, "billed_readings": billable, "skipped_readings": skipped}
