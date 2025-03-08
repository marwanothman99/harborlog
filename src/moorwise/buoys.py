"""Navigation buoy servicing: inspections, defects and work.

A buoy is a harbour asset, not a customer booking: nothing here is
invoiced, and costs are recorded in integer USD cents so the harbour
can report what keeping the channel marked actually costs. An
inspection states the condition found on the day and fixes the next
due date from the buoy's own interval; a defect is a named fault
that stays open until work resolves it, and completing repair work
linked to a defect resolves that defect in the same transaction.
A buoy cannot be removed while defects are open or work is still
scheduled against it, so faults cannot be hidden by retiring the
asset they belong to.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from moorwise import store, validate
from moorwise.errors import ConflictError, StateError, ValidationError

BUOY_KINDS = ("channel", "port", "starboard", "cardinal", "special", "wreck")
BUOY_STATUSES = ("active", "maintenance", "removed")
CONDITIONS = ("good", "fair", "poor", "critical")
SEVERITIES = ("low", "medium", "high", "critical")
WORK_KINDS = ("inspection", "repair", "replacement", "cleaning", "battery")
OPEN_DEFECT_STATUSES = ("open", "in_progress")


def _require_int(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _require_range(value: int, field: str, low: int, high: int, code: str) -> int:
    checked = _require_int(value, field)
    if not low <= checked <= high:
        raise ValidationError(code, f"{field} must be between {low} and {high}")
    return checked


def _today(today: date | None) -> date:
    return date.today() if today is None else today


def _require_not_future(value: date, field: str, today: date) -> None:
    if value > today:
        raise ValidationError("date_in_future", f"{field} cannot be after {today.isoformat()}")


def get_buoy(conn: sqlite3.Connection, buoy_id: int) -> dict[str, object]:
    """One buoy, with its latest inspection and open-defect count."""
    buoy = store.fetch_by_id(conn, "SELECT * FROM buoys WHERE id = ?", buoy_id, "buoy_id", "buoy")
    latest = store.fetch_first(
        conn,
        "SELECT inspected_on, condition, next_due_on FROM buoy_inspections "
        "WHERE buoy_id = ? ORDER BY inspected_on DESC, id DESC LIMIT 1",
        (buoy_id,),
    )
    buoy["last_inspected_on"] = latest["inspected_on"] if latest else None
    buoy["last_condition"] = latest["condition"] if latest else None
    if latest is not None:
        buoy["next_inspection_due_on"] = latest["next_due_on"]
    else:
        installed = validate.parse_date(str(buoy["installed_on"]), "installed_on")
        interval = store.as_int(buoy["inspection_interval_days"])
        buoy["next_inspection_due_on"] = (installed + timedelta(days=interval)).isoformat()
    buoy["open_defects"] = store.fetch_count(
        conn,
        "SELECT COUNT(*) FROM buoy_defects WHERE buoy_id = ? "
        "AND status IN ('open', 'in_progress')",
        (buoy_id,),
    )
    return buoy


def _require_buoy(conn: sqlite3.Connection, buoy_id: int) -> dict[str, object]:
    return store.fetch_by_id(conn, "SELECT * FROM buoys WHERE id = ?", buoy_id, "buoy_id", "buoy")


def _require_serviceable(buoy: dict[str, object], buoy_id: int) -> None:
    if buoy["status"] == "removed":
        raise StateError("buoy_removed", f"buoy {buoy_id} has been removed")


def create_buoy(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    latitude_e6: int,
    longitude_e6: int,
    light_characteristic: str = "",
    inspection_interval_days: int = 180,
    installed_on: str = "",
    today: date | None = None,
) -> dict[str, object]:
    """Register a buoy; codes are unique ignoring case."""
    clean_code = validate.require_code(code, "code").upper()
    clean_name = validate.require_text(name, "name", max_length=120)
    clean_kind = validate.require_choice(kind, "kind", BUOY_KINDS)
    latitude = _require_range(
        latitude_e6, "latitude_e6", -90_000_000, 90_000_000, "invalid_latitude"
    )
    longitude = _require_range(
        longitude_e6, "longitude_e6", -180_000_000, 180_000_000, "invalid_longitude"
    )
    interval = validate.require_positive(
        _require_int(inspection_interval_days, "inspection_interval_days"),
        "inspection_interval_days",
    )
    installed = validate.parse_date(installed_on, "installed_on") if installed_on else _today(today)
    _require_not_future(installed, "installed_on", _today(today))
    with store.write_transaction(conn):
        clash = store.fetch_first(conn, "SELECT id FROM buoys WHERE upper(code) = ?", (clean_code,))
        if clash is not None:
            raise ConflictError("buoy_code_exists", f"buoy code {clean_code} is already registered")
        buoy_id = store.insert_row(
            conn,
            "INSERT INTO buoys (code, name, kind, latitude_e6, longitude_e6, "
            "light_characteristic, inspection_interval_days, installed_on, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                latitude,
                longitude,
                light_characteristic.strip(),
                interval,
                installed.isoformat(),
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "buoy", buoy_id, f"{clean_code} {clean_kind}")
    return get_buoy(conn, buoy_id)


def list_buoys(
    conn: sqlite3.Connection, *, status: str = "", kind: str = "", limit: int = 500
) -> list[dict[str, object]]:
    """Buoys by code, optionally filtered by status and kind."""
    store.require_list_options(limit, (status, "status", BUOY_STATUSES), (kind, "kind", BUOY_KINDS))
    rows = store.fetch_all(
        conn,
        "SELECT id FROM buoys WHERE (? = '' OR status = ?) AND (? = '' OR kind = ?) "
        "ORDER BY code LIMIT ?",
        (status, status, kind, kind, limit),
    )
    return [get_buoy(conn, store.as_int(row["id"])) for row in rows]


def set_buoy_status(
    conn: sqlite3.Connection, actor: str, buoy_id: int, status: str
) -> dict[str, object]:
    """Move a buoy between active, maintenance and removed.

    Removal is refused while defects are open or work is scheduled:
    resolve or cancel those first, in the open.
    """
    clean = validate.require_choice(status, "status", BUOY_STATUSES)
    with store.write_transaction(conn):
        buoy = _require_buoy(conn, buoy_id)
        if buoy["status"] == "removed" and clean != "removed":
            raise StateError("buoy_removed", f"buoy {buoy_id} has been removed")
        if clean == "removed":
            open_defects = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM buoy_defects WHERE buoy_id = ? "
                "AND status IN ('open', 'in_progress')",
                (buoy_id,),
            )
            pending_work = store.fetch_count(
                conn,
                "SELECT COUNT(*) FROM buoy_work WHERE buoy_id = ? "
                "AND status IN ('scheduled', 'in_progress')",
                (buoy_id,),
            )
            if open_defects or pending_work:
                raise StateError(
                    "buoy_has_open_items",
                    f"buoy {buoy_id} has {open_defects} open defect(s) and "
                    f"{pending_work} pending work item(s); clear them before removal",
                )
        conn.execute("UPDATE buoys SET status = ? WHERE id = ?", (clean, buoy_id))
        store.audit(conn, actor, "status", "buoy", buoy_id, clean)
    return get_buoy(conn, buoy_id)


def record_inspection(
    conn: sqlite3.Connection,
    actor: str,
    *,
    buoy_id: int,
    inspected_on: str,
    inspector: str,
    condition: str,
    light_out: bool = False,
    off_position: bool = False,
    notes: str = "",
    defect_severity: str = "",
    defect_description: str = "",
    today: date | None = None,
) -> dict[str, object]:
    """Record an inspection, optionally raising a defect from it.

    The next due date is the inspection date plus the buoy's own
    interval. A defect severity without a description (or the
    reverse) is refused whole: half a fault report helps nobody.
    """
    inspected = validate.parse_date(inspected_on, "inspected_on")
    _require_not_future(inspected, "inspected_on", _today(today))
    clean_inspector = validate.require_text(inspector, "inspector", max_length=120)
    clean_condition = validate.require_choice(condition, "condition", CONDITIONS)
    if bool(defect_severity) != bool(defect_description.strip()):
        raise ValidationError(
            "incomplete_defect",
            "defect_severity and defect_description must be given together",
        )
    severity = (
        validate.require_choice(defect_severity, "defect_severity", SEVERITIES)
        if defect_severity
        else ""
    )
    with store.write_transaction(conn):
        buoy = _require_buoy(conn, buoy_id)
        _require_serviceable(buoy, buoy_id)
        installed = validate.parse_date(str(buoy["installed_on"]), "installed_on")
        if inspected < installed:
            raise ValidationError(
                "inspection_before_installation",
                f"buoy {buoy_id} was installed on {installed.isoformat()}",
            )
        interval = store.as_int(buoy["inspection_interval_days"])
        next_due = inspected + timedelta(days=interval)
        inspection_id = store.insert_row(
            conn,
            "INSERT INTO buoy_inspections (buoy_id, inspected_on, inspector, "
            "condition, light_working, position_ok, notes, next_due_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                buoy_id,
                inspected.isoformat(),
                clean_inspector,
                clean_condition,
                int(not light_out),
                int(not off_position),
                notes.strip(),
                next_due.isoformat(),
                store.utc_now(),
            ),
        )
        store.audit(
            conn, actor, "inspect", "buoy", buoy_id, f"{inspected.isoformat()} {clean_condition}"
        )
        defect_id: int | None = None
        if severity:
            defect_id = _insert_defect(
                conn,
                buoy_id=buoy_id,
                inspection_id=inspection_id,
                reported_on=inspected,
                severity=severity,
                description=defect_description,
            )
            store.audit(conn, actor, "defect", "buoy_defect", defect_id, severity)
    result = get_inspection(conn, inspection_id)
    result["defect_id"] = defect_id
    return result


def _insert_defect(
    conn: sqlite3.Connection,
    *,
    buoy_id: int,
    inspection_id: int | None,
    reported_on: date,
    severity: str,
    description: str,
) -> int:
    return store.insert_row(
        conn,
        "INSERT INTO buoy_defects (buoy_id, inspection_id, reported_on, severity, "
        "description, status, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?)",
        (
            buoy_id,
            inspection_id,
            reported_on.isoformat(),
            severity,
            validate.require_text(description, "description", max_length=500),
            store.utc_now(),
        ),
    )


def get_inspection(conn: sqlite3.Connection, inspection_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn,
        "SELECT * FROM buoy_inspections WHERE id = ?",
        inspection_id,
        "inspection_id",
        "buoy_inspection",
    )


def list_inspections(
    conn: sqlite3.Connection, *, buoy_id: int = 0, limit: int = 500
) -> list[dict[str, object]]:
    """Inspections newest first, optionally for one buoy."""
    store.require_list_options(limit)
    return store.fetch_all(
        conn,
        "SELECT * FROM buoy_inspections WHERE (? = 0 OR buoy_id = ?) "
        "ORDER BY inspected_on DESC, id DESC LIMIT ?",
        (buoy_id, buoy_id, limit),
    )


def report_defect(
    conn: sqlite3.Connection,
    actor: str,
    *,
    buoy_id: int,
    reported_on: str,
    severity: str,
    description: str,
    today: date | None = None,
) -> dict[str, object]:
    """Report a defect outside an inspection (a passing vessel, say)."""
    reported = validate.parse_date(reported_on, "reported_on")
    _require_not_future(reported, "reported_on", _today(today))
    clean_severity = validate.require_choice(severity, "severity", SEVERITIES)
    with store.write_transaction(conn):
        buoy = _require_buoy(conn, buoy_id)
        _require_serviceable(buoy, buoy_id)
        defect_id = _insert_defect(
            conn,
            buoy_id=buoy_id,
            inspection_id=None,
            reported_on=reported,
            severity=clean_severity,
            description=description,
        )
        store.audit(conn, actor, "defect", "buoy_defect", defect_id, clean_severity)
    return get_defect(conn, defect_id)


def get_defect(conn: sqlite3.Connection, defect_id: int) -> dict[str, object]:
    return store.fetch_by_id(
        conn, "SELECT * FROM buoy_defects WHERE id = ?", defect_id, "defect_id", "buoy_defect"
    )


def list_defects(
    conn: sqlite3.Connection, *, buoy_id: int = 0, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    """Defects oldest first so the longest-open fault leads."""
    store.require_list_options(limit, (status, "status", ("open", "in_progress", "resolved")))
    return store.fetch_all(
        conn,
        "SELECT * FROM buoy_defects WHERE (? = 0 OR buoy_id = ?) "
        "AND (? = '' OR status = ?) ORDER BY reported_on, id LIMIT ?",
        (buoy_id, buoy_id, status, status, limit),
    )


def resolve_defect(
    conn: sqlite3.Connection,
    actor: str,
    defect_id: int,
    *,
    resolved_on: str = "",
    resolution: str = "",
    today: date | None = None,
) -> dict[str, object]:
    """Resolve a defect directly, with the date and what was done."""
    resolved = validate.parse_date(resolved_on, "resolved_on") if resolved_on else _today(today)
    _require_not_future(resolved, "resolved_on", _today(today))
    with store.write_transaction(conn):
        defect = get_defect(conn, defect_id)
        store.require_state(
            defect, OPEN_DEFECT_STATUSES, "defect_not_open", "buoy defect", defect_id, "resolved"
        )
        reported = validate.parse_date(str(defect["reported_on"]), "reported_on")
        if resolved < reported:
            raise ValidationError(
                "resolved_before_reported",
                f"defect {defect_id} was reported on {reported.isoformat()}",
            )
        conn.execute(
            "UPDATE buoy_defects SET status = 'resolved', resolved_on = ?, "
            "resolution = ? WHERE id = ?",
            (resolved.isoformat(), resolution.strip(), defect_id),
        )
        store.audit(conn, actor, "resolve", "buoy_defect", defect_id, resolved.isoformat())
    return get_defect(conn, defect_id)
