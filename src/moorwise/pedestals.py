"""Shore-power pedestals: rated supply points assigned to vessels by the day.

A pedestal is a physical socket on a pontoon, optionally tied to the berth
it serves. Its amp rating is a hard ceiling: a vessel needing more current
than the pedestal can supply is refused at assignment time, never silently
plugged in anyway. Assignments are half-open ``[starts_on, ends_on)`` like
berth reservations, so the departure day is free for the next vessel, and
only ``active`` assignments hold the socket — ended or cancelled ones free
their window. Billing is one draft invoice per assignment, for the whole
window at the daily rate agreed when it was made.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import storage_catalog, storage_common, store, validate
from moorwise.errors import ValidationError
from moorwise.registry import get_berth, get_vessel

PEDESTAL_AMPS = (16, 32, 63)
PEDESTAL_STATUSES = ("available", "maintenance", "closed")
ASSIGNMENT_STATUSES = ("active", "ended", "cancelled")


def _require_amps(amps: int, field: str) -> int:
    if isinstance(amps, bool) or amps not in PEDESTAL_AMPS:
        allowed = ", ".join(str(rating) for rating in PEDESTAL_AMPS)
        raise ValidationError("invalid_amps", f"{field} must be one of: {allowed}")
    return amps


def create_pedestal(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    amps: int,
    berth_id: int = 0,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    _require_amps(amps, "amps")
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.PEDESTALS,
        clean_code,
        "duplicate_pedestal_code",
        ("code", "berth_id", "amps"),
        (clean_code, berth_id or None, amps),
        get_pedestal,
        audit_detail=f"{clean_code} {amps}A",
        before_unique=(lambda: get_berth(conn, berth_id)) if berth_id else None,
    )


def get_pedestal(conn: sqlite3.Connection, pedestal_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(
        conn, storage_common.PEDESTALS, pedestal_id, join_berth=True
    )


def list_pedestals(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    amps: int = 0,
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", PEDESTAL_STATUSES))
    if amps:
        _require_amps(amps, "amps")
    return storage_catalog.list_resources(
        conn,
        storage_common.PEDESTALS,
        limit,
        [("status", status, ""), ("amps", amps, 0)],
        join_berth=True,
    )


def set_pedestal_status(
    conn: sqlite3.Connection,
    actor: str,
    pedestal_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.PEDESTALS, pedestal_id, status, get_pedestal, today
    )


def assign_pedestal(
    conn: sqlite3.Connection,
    actor: str,
    *,
    pedestal_id: int,
    vessel_id: int,
    vessel_amps: int,
    starts_on: str,
    ends_on: str,
    daily_cents: int,
) -> dict[str, object]:
    start, end = storage_common.parse_window(starts_on, ends_on)
    validate.require_positive(vessel_amps, "vessel_amps")
    validate.require_non_negative(daily_cents, "daily_cents")
    with store.write_transaction(conn):
        pedestal = get_pedestal(conn, pedestal_id)
        vessel = get_vessel(conn, vessel_id)
        store.require_state(vessel, "active", "vessel_not_active", "vessel", vessel_id)
        store.require_state(
            pedestal, "available", "pedestal_not_available", "pedestal", pedestal_id
        )
        if vessel_amps > store.as_int(pedestal["amps"]):
            raise ValidationError(
                "insufficient_amps",
                f"vessel needs {vessel_amps}A; pedestal {pedestal['code']} "
                f"supplies {pedestal['amps']}A",
            )
        storage_common.require_window_free(
            conn,
            storage_common.PEDESTALS,
            pedestal_id,
            start,
            end,
            "pedestal_occupied",
            f"pedestal {pedestal['code']} is already assigned for that window",
            limit_one=True,
        )
        assignment_id = store.insert_row(
            conn,
            "INSERT INTO pedestal_assignments (pedestal_id, vessel_id, "
            "starts_on, ends_on, daily_cents, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                pedestal_id,
                vessel_id,
                start.isoformat(),
                end.isoformat(),
                daily_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "assign",
            "pedestal_assignment",
            assignment_id,
            f"pedestal {pedestal['code']} {starts_on}..{ends_on} " f"at {daily_cents} cents/day",
        )
    return get_assignment(conn, assignment_id)


_ASSIGNMENT_SELECT = (
    "SELECT a.*, p.code AS pedestal_code, p.amps AS amps, "
    "v.name AS vessel_name, v.customer_id AS customer_id "
    "FROM pedestal_assignments a "
    "JOIN pedestals p ON p.id = a.pedestal_id "
    "JOIN vessels v ON v.id = a.vessel_id "
)
_ASSIGNMENT_LIST_SELECT = (
    "SELECT a.*, p.code AS pedestal_code, p.amps AS amps, "
    "v.name AS vessel_name "
    "FROM pedestal_assignments a "
    "JOIN pedestals p ON p.id = a.pedestal_id "
    "JOIN vessels v ON v.id = a.vessel_id "
)


def get_assignment(conn: sqlite3.Connection, assignment_id: int) -> dict[str, object]:
    return storage_catalog.get_booking(
        conn,
        _ASSIGNMENT_SELECT,
        "a",
        assignment_id,
        "assignment_id",
        "pedestal_assignment",
    )


def list_assignments(
    conn: sqlite3.Connection,
    *,
    pedestal_id: int = 0,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", ASSIGNMENT_STATUSES))
    return storage_catalog.list_bookings(
        conn,
        _ASSIGNMENT_LIST_SELECT,
        [("a.pedestal_id", pedestal_id), ("a.vessel_id", vessel_id), ("a.status", status)],
        "a.starts_on, a.id",
        limit,
    )


def _transition_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int, target: str
) -> dict[str, object]:
    return storage_common.transition(
        conn,
        actor,
        "pedestal_assignments",
        assignment_id,
        target,
        get_assignment,
        ("active",),
        "invalid_assignment_transition",
        "pedestal assignment",
    )


def end_assignment(conn: sqlite3.Connection, actor: str, assignment_id: int) -> dict[str, object]:
    return _transition_assignment(conn, actor, assignment_id, "ended")


def cancel_assignment(
    conn: sqlite3.Connection, actor: str, assignment_id: int
) -> dict[str, object]:
    return _transition_assignment(conn, actor, assignment_id, "cancelled")


def invoice_assignment(
    conn: sqlite3.Connection, actor: str, *, assignment_id: int, due_date: str
) -> dict[str, object]:
    """Draft invoice for the whole window, exactly once; cancelled never bills."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        assignment = get_assignment(conn, assignment_id)
        return storage_common.invoice_once(
            conn,
            actor,
            table="pedestal_assignments",
            record=assignment,
            record_id=assignment_id,
            due_date=due_date,
            customer_id=store.as_int(assignment["customer_id"]),
            cancelled_code="assignment_cancelled",
            cancelled_message=(
                f"pedestal assignment {assignment_id} was cancelled; " "there is nothing to invoice"
            ),
            already_code="assignment_already_invoiced",
            label="pedestal assignment",
            make_lines=lambda days: [
                (
                    f"Shore power {assignment['pedestal_code']} "
                    f"({assignment['amps']}A) {assignment['starts_on']}"
                    f"..{assignment['ends_on']}",
                    days,
                    store.as_int(assignment["daily_cents"]),
                )
            ],
        )


def pedestals_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    """Utilisation today per amp rating, plus invoiced shore-power revenue."""
    by_amps: list[dict[str, object]] = []
    for amps in PEDESTAL_AMPS:
        counts = conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN p.status != 'available' THEN 1 ELSE 0 END) "
            "AS out_of_service, "
            "COUNT(DISTINCT CASE WHEN a.id IS NOT NULL THEN p.id END) AS in_use "
            "FROM pedestals p LEFT JOIN pedestal_assignments a "
            "ON a.pedestal_id = p.id AND a.status = 'active' "
            "AND a.starts_on <= ? AND ? < a.ends_on WHERE p.amps = ?",
            (today.isoformat(), today.isoformat(), amps),
        ).fetchone()
        total = int(counts[0])
        out_of_service = int(counts[1] or 0)
        in_use = int(counts[2])
        revenue = store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(l.quantity * l.unit_cents), 0) "
            "FROM pedestal_assignments a "
            "JOIN pedestals p ON p.id = a.pedestal_id "
            "JOIN invoice_lines l ON l.invoice_id = a.invoiced_invoice_id "
            "WHERE p.amps = ?",
            (amps,),
        )
        by_amps.append(
            {
                "amps": amps,
                "pedestals": total,
                "in_use_today": in_use,
                "free_today": total - out_of_service - in_use,
                "out_of_service": out_of_service,
                "utilisation_basis_points": in_use * 10_000 // total if total else 0,
                "invoiced_revenue_cents": revenue,
            }
        )
    return {
        "as_of": today.isoformat(),
        "by_amps": by_amps,
        "pedestals_total": sum(store.as_int(row["pedestals"]) for row in by_amps),
        "in_use_today": sum(store.as_int(row["in_use_today"]) for row in by_amps),
        "invoiced_revenue_cents": sum(
            store.as_int(row["invoiced_revenue_cents"]) for row in by_amps
        ),
    }
