"""Buoy servicing work: scheduling, completion, overdue and reports.

Split from buoys.py, which owns the buoy, inspection and defect
records themselves. Completing work linked to a defect resolves
that defect in the same transaction; cancelling returns it to
plain open so the fault is never lost with the work order.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import store, validate
from moorwise.buoys import (
    BUOY_KINDS,
    BUOY_STATUSES,
    OPEN_DEFECT_STATUSES,
    SEVERITIES,
    WORK_KINDS,
    _require_buoy,
    _require_int,
    _require_not_future,
    _require_serviceable,
    _today,
    get_defect,
)
from moorwise.errors import ConflictError, ValidationError


def schedule_work(
    conn: sqlite3.Connection,
    actor: str,
    *,
    buoy_id: int,
    kind: str,
    scheduled_on: str,
    defect_id: int = 0,
    estimated_cents: int = 0,
    notes: str = "",
) -> dict[str, object]:
    """Schedule servicing work, optionally against an open defect."""
    clean_kind = validate.require_choice(kind, "kind", WORK_KINDS)
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    estimated = validate.require_non_negative(
        _require_int(estimated_cents, "estimated_cents"), "estimated_cents"
    )
    with store.write_transaction(conn):
        buoy = _require_buoy(conn, buoy_id)
        _require_serviceable(buoy, buoy_id)
        if defect_id:
            defect = get_defect(conn, defect_id)
            if store.as_int(defect["buoy_id"]) != buoy_id:
                raise ValidationError(
                    "defect_buoy_mismatch",
                    f"defect {defect_id} belongs to buoy {defect['buoy_id']}, not {buoy_id}",
                )
            store.require_state(
                defect, OPEN_DEFECT_STATUSES, "defect_not_open", "buoy defect", defect_id
            )
        clash = store.fetch_first(
            conn,
            "SELECT id FROM buoy_work WHERE buoy_id = ? AND kind = ? "
            "AND scheduled_on = ? AND status IN ('scheduled', 'in_progress')",
            (buoy_id, clean_kind, scheduled.isoformat()),
        )
        if clash is not None:
            raise ConflictError(
                "buoy_work_exists",
                f"{clean_kind} work is already scheduled for buoy {buoy_id} "
                f"on {scheduled.isoformat()}",
            )
        work_id = store.insert_row(
            conn,
            "INSERT INTO buoy_work (buoy_id, defect_id, kind, scheduled_on, status, "
            "estimated_cents, notes, created_at) "
            "VALUES (?, ?, ?, ?, 'scheduled', ?, ?, ?)",
            (
                buoy_id,
                defect_id or None,
                clean_kind,
                scheduled.isoformat(),
                estimated,
                notes.strip(),
                store.utc_now(),
            ),
        )
        if defect_id:
            conn.execute(
                "UPDATE buoy_defects SET status = 'in_progress' WHERE id = ?", (defect_id,)
            )
        store.audit(conn, actor, "schedule", "buoy_work", work_id, clean_kind)
    return get_work(conn, work_id)


def get_work(conn: sqlite3.Connection, work_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM buoy_work WHERE id = ?", work_id, "work_id", "buoy_work"
    )


def list_work(
    conn: sqlite3.Connection, *, buoy_id: int = 0, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(
        limit, (status, "status", ("scheduled", "in_progress", "completed", "cancelled"))
    )
    return store.fetch_all(
        conn,
        "SELECT * FROM buoy_work WHERE (? = 0 OR buoy_id = ?) "
        "AND (? = '' OR status = ?) ORDER BY scheduled_on, id LIMIT ?",
        (buoy_id, buoy_id, status, status, limit),
    )


def start_work(conn: sqlite3.Connection, actor: str, work_id: int) -> dict[str, object]:
    with store.write_transaction(conn):
        work = get_work(conn, work_id)
        store.require_state(
            work, "scheduled", "work_not_scheduled", "buoy work", work_id, "in_progress"
        )
        conn.execute("UPDATE buoy_work SET status = 'in_progress' WHERE id = ?", (work_id,))
        store.audit(conn, actor, "start", "buoy_work", work_id)
    return get_work(conn, work_id)


def complete_work(
    conn: sqlite3.Connection,
    actor: str,
    work_id: int,
    *,
    completed_on: str = "",
    actual_cents: int = 0,
    today: date | None = None,
) -> dict[str, object]:
    """Complete work at its actual cost; a linked defect resolves too."""
    completed = validate.parse_date(completed_on, "completed_on") if completed_on else _today(today)
    _require_not_future(completed, "completed_on", _today(today))
    actual = validate.require_non_negative(
        _require_int(actual_cents, "actual_cents"), "actual_cents"
    )
    with store.write_transaction(conn):
        work = get_work(conn, work_id)
        store.require_state(
            work, ("scheduled", "in_progress"), "work_not_open", "buoy work", work_id, "completed"
        )
        conn.execute(
            "UPDATE buoy_work SET status = 'completed', completed_on = ?, "
            "actual_cents = ? WHERE id = ?",
            (completed.isoformat(), actual, work_id),
        )
        store.audit(conn, actor, "complete", "buoy_work", work_id, str(actual))
        defect_id = work["defect_id"]
        if defect_id is not None:
            defect = get_defect(conn, store.as_int(defect_id))
            if defect["status"] in OPEN_DEFECT_STATUSES:
                conn.execute(
                    "UPDATE buoy_defects SET status = 'resolved', resolved_on = ?, "
                    "resolution = ? WHERE id = ?",
                    (completed.isoformat(), f"resolved by work {work_id}", defect_id),
                )
                store.audit(
                    conn, actor, "resolve", "buoy_defect", store.as_int(defect_id), str(work_id)
                )
    return get_work(conn, work_id)


def cancel_work(conn: sqlite3.Connection, actor: str, work_id: int) -> dict[str, object]:
    """Cancel open work; a linked defect goes back to plain open."""
    with store.write_transaction(conn):
        work = get_work(conn, work_id)
        store.require_state(
            work, ("scheduled", "in_progress"), "work_not_open", "buoy work", work_id, "cancelled"
        )
        conn.execute("UPDATE buoy_work SET status = 'cancelled' WHERE id = ?", (work_id,))
        store.audit(conn, actor, "cancel", "buoy_work", work_id)
        defect_id = work["defect_id"]
        if defect_id is not None:
            conn.execute(
                "UPDATE buoy_defects SET status = 'open' WHERE id = ? "
                "AND status = 'in_progress'",
                (defect_id,),
            )
    return get_work(conn, work_id)


def overdue(
    conn: sqlite3.Connection, *, as_of: str = "", today: date | None = None
) -> dict[str, object]:
    """Buoys past their inspection due date and work past its date.

    A never-inspected buoy is due one interval after installation.
    Due today is not overdue; strictly before ``as_of`` is.
    """
    moment = validate.parse_date(as_of, "as_of") if as_of else _today(today)
    stamp = moment.isoformat()
    buoys = store.fetch_all(
        conn,
        "SELECT b.id, b.code, b.status, "
        "COALESCE((SELECT MAX(i.next_due_on) FROM buoy_inspections i "
        "WHERE i.buoy_id = b.id), "
        "date(b.installed_on, '+' || b.inspection_interval_days || ' days')) "
        "AS due_on FROM buoys b WHERE b.status != 'removed' "
        "AND due_on < ? ORDER BY due_on, b.code",
        (stamp,),
    )
    for row in buoys:
        due = validate.parse_date(str(row["due_on"]), "due_on")
        row["days_overdue"] = (moment - due).days
    work = store.fetch_all(
        conn,
        "SELECT * FROM buoy_work WHERE status IN ('scheduled', 'in_progress') "
        "AND scheduled_on < ? ORDER BY scheduled_on, id",
        (stamp,),
    )
    for row in work:
        scheduled = validate.parse_date(str(row["scheduled_on"]), "scheduled_on")
        row["days_overdue"] = (moment - scheduled).days
    return {"as_of": stamp, "buoys": buoys, "work": work}


def buoys_report(
    conn: sqlite3.Connection, *, as_of: str = "", today: date | None = None
) -> dict[str, object]:
    """Counts by status and kind, open defects, and servicing cost."""
    moment = validate.parse_date(as_of, "as_of") if as_of else _today(today)
    by_status = {
        str(row["status"]): store.as_int(row["n"])
        for row in store.fetch_all(conn, "SELECT status, COUNT(*) AS n FROM buoys GROUP BY status")
    }
    by_kind = {
        str(row["kind"]): store.as_int(row["n"])
        for row in store.fetch_all(conn, "SELECT kind, COUNT(*) AS n FROM buoys GROUP BY kind")
    }
    open_by_severity = {severity: 0 for severity in SEVERITIES}
    for row in store.fetch_all(
        conn,
        "SELECT severity, COUNT(*) AS n FROM buoy_defects "
        "WHERE status IN ('open', 'in_progress') GROUP BY severity",
    ):
        open_by_severity[str(row["severity"])] = store.as_int(row["n"])
    late = overdue(conn, as_of=moment.isoformat())
    late_buoys = late["buoys"]
    late_work = late["work"]
    return {
        "as_of": moment.isoformat(),
        "buoys": sum(by_status.values()),
        "by_status": {status: by_status.get(status, 0) for status in BUOY_STATUSES},
        "by_kind": {kind: by_kind.get(kind, 0) for kind in BUOY_KINDS},
        "inspections": store.fetch_count(conn, "SELECT COUNT(*) FROM buoy_inspections"),
        "open_defects": sum(open_by_severity.values()),
        "open_defects_by_severity": open_by_severity,
        "overdue_buoys": len(late_buoys) if isinstance(late_buoys, list) else 0,
        "overdue_work": len(late_work) if isinstance(late_work, list) else 0,
        "completed_work": store.fetch_count(
            conn, "SELECT COUNT(*) FROM buoy_work WHERE status = 'completed'"
        ),
        "completed_cost_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(actual_cents), 0) FROM buoy_work WHERE status = 'completed'",
        ),
        "estimated_open_cost_cents": store.fetch_count(
            conn,
            "SELECT COALESCE(SUM(estimated_cents), 0) FROM buoy_work "
            "WHERE status IN ('scheduled', 'in_progress')",
        ),
    }
