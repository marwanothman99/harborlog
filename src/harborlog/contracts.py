"""Long-term berth contracts, sharing the reservation occupancy rules."""

from __future__ import annotations

import sqlite3

from harborlog.bookings import check_bookable, check_fit, require_free
from harborlog.errors import StateError
from harborlog.registry import get_berth, get_vessel
from harborlog.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from harborlog.validate import (
    parse_date,
    require_choice,
    require_interval,
    require_non_negative,
    require_positive,
)

CONTRACT_STATUSES = ("draft", "active", "ended", "terminated")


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
        check_bookable(vessel, berth, end_date)
        check_fit(vessel, berth)
        if activate:
            require_free(conn, berth, start_date, end_date)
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
    return fetch_one(
        conn,
        "SELECT c.*, b.code AS berth_code, v.name AS vessel_name, "
        "v.customer_id AS customer_id FROM contracts c "
        "JOIN berths b ON b.id = c.berth_id JOIN vessels v ON v.id = c.vessel_id "
        "WHERE c.id = ?",
        contract_id,
        "contract",
    )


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
            vessel = get_vessel(conn, as_int(current["vessel_id"]))
            berth = get_berth(conn, as_int(current["berth_id"]))
            check_bookable(vessel, berth, parse_date(str(current["end_date"]), "end"))
            check_fit(vessel, berth)
            require_free(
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
    return rows_to_dicts(rows)
