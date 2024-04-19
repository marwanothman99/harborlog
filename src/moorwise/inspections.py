"""Safety inspections and their corrective actions.

An inspection is ``scheduled`` for an area on a date, with the next
cycle's due date computed from the interval at scheduling time so the
recurrence is visible before the inspection even happens. Checklist
items are recorded while the inspection is scheduled; completing it
freezes the verdict — ``failed`` if any item failed, otherwise
``passed`` (``na`` items neither pass nor fail the inspection).

A failed item must carry a corrective action and a due date: a failure
without an owner and a deadline is just a note. Corrective actions are
resolved individually, and one that is still unresolved after its due
date is overdue. Resolving every failure does not rewrite history —
the inspection stays ``failed``, because that is what was found.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import parse_date, require_choice, require_positive, require_text

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS inspections (
    id INTEGER PRIMARY KEY,
    area TEXT NOT NULL CHECK (area IN
        ('dock', 'fuel', 'yard', 'electrical', 'fire', 'water')),
    inspector TEXT NOT NULL,
    inspected_on TEXT NOT NULL,
    next_due_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'passed', 'failed')),
    created_at TEXT NOT NULL,
    CHECK (next_due_on > inspected_on)
);
CREATE TABLE IF NOT EXISTS inspection_items (
    id INTEGER PRIMARY KEY,
    inspection_id INTEGER NOT NULL REFERENCES inspections(id),
    item TEXT NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'na')),
    corrective_action TEXT NOT NULL DEFAULT '',
    due_on TEXT,
    resolved INTEGER NOT NULL DEFAULT 0 CHECK (resolved IN (0, 1)),
    created_at TEXT NOT NULL,
    CHECK ((result = 'fail') = (due_on IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS inspections_area_status
    ON inspections (area, status, inspected_on);
CREATE INDEX IF NOT EXISTS inspection_items_inspection
    ON inspection_items (inspection_id, result, resolved);
CREATE INDEX IF NOT EXISTS inspection_items_due
    ON inspection_items (result, resolved, due_on);
"""

AREAS = ("dock", "fuel", "yard", "electrical", "fire", "water")
STATUSES = ("scheduled", "passed", "failed")
RESULTS = ("pass", "fail", "na")


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("not_an_integer", f"{field} must be an integer")
    return require_positive(value, field)


def _item_dict(row: sqlite3.Row) -> dict[str, object]:
    item = dict(row)
    item["resolved"] = bool(item["resolved"])
    return item


def _items(conn: sqlite3.Connection, inspection_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT * FROM inspection_items WHERE inspection_id = ? ORDER BY id",
        (inspection_id,),
    ).fetchall()
    return [_item_dict(row) for row in rows]


def schedule_inspection(
    conn: sqlite3.Connection,
    actor: str,
    *,
    area: str,
    inspector: str,
    inspected_on: str,
    interval_days: int,
) -> dict[str, object]:
    """Schedule an inspection; the next due date is inspected + interval."""
    clean_area = require_choice(area, "area", AREAS)
    clean_inspector = require_text(inspector, "inspector")
    clean_date = parse_date(inspected_on, "inspected_on")
    clean_interval = _require_int(interval_days, "interval_days")
    next_due = clean_date + timedelta(days=clean_interval)
    with write_transaction(conn):
        cur = conn.execute(
            "INSERT INTO inspections (area, inspector, inspected_on, "
            "next_due_on, created_at) VALUES (?, ?, ?, ?, ?)",
            (clean_area, clean_inspector, clean_date.isoformat(), next_due.isoformat(), utc_now()),
        )
        inspection_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "schedule",
            "inspection",
            inspection_id,
            f"{clean_area} next due {next_due.isoformat()}",
        )
    return get_inspection(conn, inspection_id)


def get_inspection(conn: sqlite3.Connection, inspection_id: int) -> dict[str, object]:
    """One inspection with its items and result counts."""
    inspection = fetch_one(
        conn,
        "SELECT * FROM inspections WHERE id = ?",
        require_positive(inspection_id, "inspection_id"),
        "inspection",
    )
    items = _items(conn, inspection_id)
    inspection["items"] = items
    inspection["item_count"] = len(items)
    inspection["by_result"] = {
        result: sum(1 for item in items if item["result"] == result) for result in RESULTS
    }
    inspection["unresolved_failures"] = sum(
        1 for item in items if item["result"] == "fail" and not item["resolved"]
    )
    return inspection


def list_inspections(
    conn: sqlite3.Connection,
    *,
    area: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Inspections, earliest scheduled first."""
    require_positive(limit, "limit")
    clauses: list[str] = []
    params: list[object] = []
    if area:
        clauses.append("area = ?")
        params.append(require_choice(area, "area", AREAS))
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", STATUSES))
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    # Clauses are fixed strings chosen here; every value is a bound parameter.
    query = "SELECT * FROM inspections " + where + "ORDER BY inspected_on, id LIMIT ?"  # noqa: S608
    rows = conn.execute(query, (*params, limit)).fetchall()
    return rows_to_dicts(rows)


def record_item(
    conn: sqlite3.Connection,
    actor: str,
    inspection_id: int,
    *,
    item: str,
    result: str,
    corrective_action: str = "",
    due_on: str = "",
) -> dict[str, object]:
    """Record one checklist item on a scheduled inspection.

    A failure requires a corrective action and a due date on or after
    the inspection date; a pass or ``na`` must not carry either, so a
    corrective action can never hide on an item nobody will chase.
    """
    clean_item = require_text(item, "item")
    clean_result = require_choice(result, "result", RESULTS)
    if clean_result == "fail":
        clean_action = require_text(corrective_action, "corrective_action", max_length=2000)
        if not due_on:
            raise ValidationError(
                "corrective_due_required", "a failed item requires a corrective due date"
            )
        clean_due = parse_date(due_on, "due_on")
    else:
        if corrective_action.strip() or due_on:
            raise ValidationError(
                "corrective_action_not_applicable",
                "only a failed item carries a corrective action and due date",
            )
        clean_action = ""
        clean_due = None
    with write_transaction(conn):
        inspection = get_inspection(conn, inspection_id)
        if inspection["status"] != "scheduled":
            raise StateError(
                "inspection_not_scheduled",
                f"inspection {inspection_id} is {inspection['status']} and takes no items",
            )
        if clean_due is not None and clean_due < parse_date(
            str(inspection["inspected_on"]), "inspected_on"
        ):
            raise ValidationError(
                "corrective_due_before_inspection",
                "corrective due date must not precede the inspection date",
            )
        duplicate = conn.execute(
            "SELECT COUNT(*) AS n FROM inspection_items "
            "WHERE inspection_id = ? AND LOWER(item) = LOWER(?)",
            (inspection_id, clean_item),
        ).fetchone()
        if as_int(duplicate["n"]):
            raise ConflictError(
                "duplicate_inspection_item",
                f"inspection {inspection_id} already has an item {clean_item!r}",
            )
        cur = conn.execute(
            "INSERT INTO inspection_items (inspection_id, item, result, "
            "corrective_action, due_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                inspection_id,
                clean_item,
                clean_result,
                clean_action,
                clean_due.isoformat() if clean_due else None,
                utc_now(),
            ),
        )
        item_id = int(cur.lastrowid or 0)
        audit(conn, actor, "item", "inspection", inspection_id, f"item {item_id} {clean_result}")
        row = conn.execute("SELECT * FROM inspection_items WHERE id = ?", (item_id,)).fetchone()
    return _item_dict(row)


def list_items(conn: sqlite3.Connection, inspection_id: int) -> list[dict[str, object]]:
    fetch_one(
        conn,
        "SELECT id FROM inspections WHERE id = ?",
        require_positive(inspection_id, "inspection_id"),
        "inspection",
    )
    return _items(conn, inspection_id)


def complete_inspection(
    conn: sqlite3.Connection, actor: str, inspection_id: int
) -> dict[str, object]:
    """Freeze the verdict: failed if any item failed, otherwise passed."""
    with write_transaction(conn):
        inspection = get_inspection(conn, inspection_id)
        if inspection["status"] != "scheduled":
            raise StateError(
                "inspection_already_completed",
                f"inspection {inspection_id} is already {inspection['status']}",
            )
        counts = {
            str(row["result"]): as_int(row["n"])
            for row in conn.execute(
                "SELECT result, COUNT(*) AS n FROM inspection_items "
                "WHERE inspection_id = ? GROUP BY result",
                (inspection_id,),
            )
        }
        if not inspection["item_count"]:
            raise StateError(
                "inspection_has_no_items",
                f"inspection {inspection_id} has no items and cannot be completed",
            )
        verdict = "failed" if counts.get("fail") else "passed"
        conn.execute("UPDATE inspections SET status = ? WHERE id = ?", (verdict, inspection_id))
        audit(
            conn,
            actor,
            "complete",
            "inspection",
            inspection_id,
            f"{verdict}: {counts.get('pass', 0)} pass, "
            f"{counts.get('fail', 0)} fail, {counts.get('na', 0)} na",
        )
    return get_inspection(conn, inspection_id)


def resolve_item(conn: sqlite3.Connection, actor: str, item_id: int) -> dict[str, object]:
    """Mark a failed item's corrective action done."""
    with write_transaction(conn):
        item = fetch_one(
            conn,
            "SELECT * FROM inspection_items WHERE id = ?",
            require_positive(item_id, "item_id"),
            "inspection_item",
        )
        if item["result"] != "fail":
            raise StateError(
                "item_not_corrective",
                f"item {item_id} is {item['result']} and has no corrective action",
            )
        if item["resolved"]:
            raise StateError("item_already_resolved", f"item {item_id} is already resolved")
        conn.execute("UPDATE inspection_items SET resolved = 1 WHERE id = ?", (item_id,))
        audit(conn, actor, "resolve", "inspection_item", item_id, str(item["item"]))
        row = conn.execute("SELECT * FROM inspection_items WHERE id = ?", (item_id,)).fetchone()
    return _item_dict(row)


def overdue_corrective_actions(
    conn: sqlite3.Connection, today: date | None = None
) -> list[dict[str, object]]:
    """Unresolved failures whose due date is strictly before today."""
    reference = today or date.today()
    rows = conn.execute(
        "SELECT i.*, s.area, s.inspector, s.inspected_on "
        "FROM inspection_items i JOIN inspections s ON s.id = i.inspection_id "
        "WHERE i.result = 'fail' AND i.resolved = 0 AND i.due_on < ? "
        "ORDER BY i.due_on, i.id",
        (reference.isoformat(),),
    ).fetchall()
    overdue: list[dict[str, object]] = []
    for row in rows:
        item = _item_dict(row)
        item["days_overdue"] = (reference - parse_date(str(item["due_on"]), "due_on")).days
        overdue.append(item)
    return overdue


def due_inspections(
    conn: sqlite3.Connection,
    today: date | None = None,
    *,
    horizon_days: int = 30,
) -> list[dict[str, object]]:
    """Scheduled inspections due on or before today + horizon.

    Includes inspections whose date has already passed uncompleted;
    ``days_until_due`` is negative for those, and ``is_overdue`` says so
    plainly instead of leaving the reader to do the arithmetic.
    """
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or horizon_days < 0:
        raise ValidationError("invalid_horizon", "horizon_days must be a non-negative integer")
    reference = today or date.today()
    horizon = reference + timedelta(days=horizon_days)
    rows = conn.execute(
        "SELECT * FROM inspections WHERE status = 'scheduled' AND inspected_on <= ? "
        "ORDER BY inspected_on, id",
        (horizon.isoformat(),),
    ).fetchall()
    due: list[dict[str, object]] = []
    for row in rows:
        inspection = dict(row)
        days = (parse_date(str(inspection["inspected_on"]), "inspected_on") - reference).days
        inspection["days_until_due"] = days
        inspection["is_overdue"] = days < 0
        due.append(inspection)
    return due


def inspections_report(
    conn: sqlite3.Connection,
    today: date | None = None,
    *,
    horizon_days: int = 30,
) -> dict[str, object]:
    """Counts by status and area, due work, and compliance rates.

    Compliance is passed inspections over completed inspections, in
    floored basis points; item compliance is passes over pass+fail
    items of completed inspections (``na`` excluded). Both are ``None``
    when nothing has completed — a rate over zero inspections would be
    a fabricated number, not a measurement.
    """
    reference = today or date.today()
    by_status = {status: 0 for status in STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) AS n FROM inspections GROUP BY status"):
        by_status[str(row["status"])] = as_int(row["n"])
    by_area: dict[str, dict[str, int]] = {
        area: {"total": 0, "scheduled": 0, "passed": 0, "failed": 0} for area in AREAS
    }
    for row in conn.execute(
        "SELECT area, status, COUNT(*) AS n FROM inspections GROUP BY area, status"
    ):
        entry = by_area[str(row["area"])]
        entry["total"] += as_int(row["n"])
        entry[str(row["status"])] = as_int(row["n"])
    completed = by_status["passed"] + by_status["failed"]
    compliance = by_status["passed"] * 10000 // completed if completed else None
    item_row = conn.execute(
        "SELECT "
        "SUM(CASE WHEN i.result = 'pass' THEN 1 ELSE 0 END) AS passes, "
        "SUM(CASE WHEN i.result = 'fail' THEN 1 ELSE 0 END) AS fails, "
        "SUM(CASE WHEN i.result = 'na' THEN 1 ELSE 0 END) AS nas, "
        "SUM(CASE WHEN i.result = 'fail' AND i.resolved = 0 THEN 1 ELSE 0 END) "
        "AS unresolved "
        "FROM inspection_items i JOIN inspections s ON s.id = i.inspection_id "
        "WHERE s.status IN ('passed', 'failed')"
    ).fetchone()
    passes = as_int(item_row["passes"] or 0)
    fails = as_int(item_row["fails"] or 0)
    item_compliance = passes * 10000 // (passes + fails) if passes + fails else None
    due = due_inspections(conn, reference, horizon_days=horizon_days)
    overdue = overdue_corrective_actions(conn, reference)
    return {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "by_area": by_area,
        "completed": completed,
        "compliance_basis_points": compliance,
        "item_compliance_basis_points": item_compliance,
        "items_pass": passes,
        "items_fail": fails,
        "items_na": as_int(item_row["nas"] or 0),
        "unresolved_failures": as_int(item_row["unresolved"] or 0),
        "due_inspections": due,
        "due_count": len(due),
        "overdue_inspections": sum(1 for entry in due if entry["is_overdue"]),
        "overdue_corrective_actions": overdue,
        "overdue_corrective_count": len(overdue),
    }
