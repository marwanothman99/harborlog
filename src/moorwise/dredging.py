"""Dredging projects: planned volumes, daily logs, and budget variance.

A project plans to remove a volume of silt from an area for a budget.
Work is recorded as dated logs, each adding removed volume and cost to
the project's running totals in the same transaction, so the totals can
never drift from the logs they summarise. Logs are only accepted while
the project is in progress: dredging recorded against a planned,
completed, or cancelled project is a bookkeeping error, not work.

Completion normally requires the planned volume to have been removed.
``force`` exists for the real case where a survey shows the channel is
deep enough before the nominal volume is reached; it is recorded in the
audit detail rather than silently waiving the rule. Progress is
reported in basis points of the planned volume, uncapped: removing
more than planned is a fact worth seeing, not a number to clamp.
"""

from __future__ import annotations

import sqlite3

from moorwise import store, validate
from moorwise.errors import StateError, ValidationError

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dredging_projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    area TEXT NOT NULL,
    planned_volume_m3 INTEGER NOT NULL CHECK (planned_volume_m3 > 0),
    removed_volume_m3 INTEGER NOT NULL DEFAULT 0
        CHECK (removed_volume_m3 >= 0),
    budget_cents INTEGER NOT NULL CHECK (budget_cents >= 0),
    spent_cents INTEGER NOT NULL DEFAULT 0 CHECK (spent_cents >= 0),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled')),
    starts_on TEXT NOT NULL,
    ends_on TEXT,
    created_at TEXT NOT NULL,
    CHECK (ends_on IS NULL OR ends_on >= starts_on)
);
CREATE TABLE IF NOT EXISTS dredging_logs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES dredging_projects(id),
    logged_on TEXT NOT NULL,
    volume_m3 INTEGER NOT NULL CHECK (volume_m3 > 0),
    cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dredging_projects_status
    ON dredging_projects (status, starts_on);
CREATE INDEX IF NOT EXISTS dredging_logs_project_date
    ON dredging_logs (project_id, logged_on, id);
"""

STATUSES = ("planned", "in_progress", "completed", "cancelled")


def _require_int(value: int, field: str) -> int:
    # bool is an int subclass and floats slip past comparison checks;
    # volumes and cents are whole units or they are refused.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("invalid_integer", f"{field} must be an integer")
    return value


def _decorate(project: dict[str, object]) -> dict[str, object]:
    planned = store.as_int(project["planned_volume_m3"])
    removed = store.as_int(project["removed_volume_m3"])
    budget = store.as_int(project["budget_cents"])
    spent = store.as_int(project["spent_cents"])
    project["progress_basis_points"] = removed * 10000 // planned
    project["remaining_volume_m3"] = max(planned - removed, 0)
    project["budget_variance_cents"] = budget - spent
    project["budget_used_basis_points"] = spent * 10000 // budget if budget else None
    return project


def create_project(
    conn: sqlite3.Connection,
    actor: str,
    *,
    name: str,
    area: str,
    planned_volume_m3: int,
    budget_cents: int,
    starts_on: str,
    ends_on: str = "",
) -> dict[str, object]:
    """Plan a dredging project; ``ends_on`` is the planned finish."""
    checked_name = validate.require_text(name, "name")
    checked_area = validate.require_text(area, "area")
    planned = validate.require_positive(
        _require_int(planned_volume_m3, "planned_volume_m3"), "planned_volume_m3"
    )
    budget = validate.require_non_negative(
        _require_int(budget_cents, "budget_cents"), "budget_cents"
    )
    start = validate.parse_date(starts_on, "starts_on")
    end = validate.parse_date(ends_on, "ends_on") if ends_on else None
    if end is not None and end < start:
        raise ValidationError("invalid_interval", "ends_on cannot be before starts_on")
    with store.write_transaction(conn):
        project_id = store.insert_row(
            conn,
            "INSERT INTO dredging_projects (name, area, planned_volume_m3, "
            "budget_cents, starts_on, ends_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                checked_name,
                checked_area,
                planned,
                budget,
                start.isoformat(),
                end.isoformat() if end else None,
                store.utc_now(),
            ),
        )
        store.audit(conn, actor, "create", "dredging_project", project_id, checked_area)
    return get_project(conn, project_id)


def get_project(conn: sqlite3.Connection, project_id: int) -> dict[str, object]:
    """One project with progress and budget variance computed."""
    return _decorate(
        store.fetch_by_id(
            conn,
            "SELECT * FROM dredging_projects WHERE id = ?",
            project_id,
            "project_id",
            "dredging_project",
        )
    )


def list_projects(
    conn: sqlite3.Connection, *, status: str = "", limit: int = 500
) -> list[dict[str, object]]:
    """Projects earliest start first, optionally filtered by status."""
    store.require_list_options(limit, (status, "status", STATUSES))
    rows = store.fetch_all(
        conn,
        "SELECT * FROM dredging_projects WHERE (? = '' OR status = ?) "
        "ORDER BY starts_on, id LIMIT ?",
        (status, status, limit),
    )
    return [_decorate(row) for row in rows]


def _transition(
    conn: sqlite3.Connection,
    actor: str,
    project_id: int,
    *,
    allowed: tuple[str, ...],
    target: str,
    action: str,
    detail: str = "",
    ends_on: str = "",
) -> dict[str, object]:
    # dredging_projects is not in store.set_status's closed allowlist,
    # so the status write and its audit are spelled out here.
    with store.write_transaction(conn):
        project = get_project(conn, project_id)
        store.require_state(
            project,
            allowed,
            "invalid_dredging_project_transition",
            "dredging_project",
            project_id,
            target,
        )
        if ends_on:
            end = validate.parse_date(ends_on, "ends_on")
            start = validate.parse_date(str(project["starts_on"]), "starts_on")
            if end < start:
                raise ValidationError("invalid_interval", "ends_on cannot be before starts_on")
            conn.execute(
                "UPDATE dredging_projects SET status = ?, ends_on = ? WHERE id = ?",
                (target, end.isoformat(), project_id),
            )
        else:
            conn.execute(
                "UPDATE dredging_projects SET status = ? WHERE id = ?",
                (target, project_id),
            )
        store.audit(conn, actor, action, "dredging_project", project_id, detail or target)
    return get_project(conn, project_id)


def start_project(conn: sqlite3.Connection, actor: str, project_id: int) -> dict[str, object]:
    """Move a planned project to in progress, unlocking logs."""
    return _transition(
        conn, actor, project_id, allowed=("planned",), target="in_progress", action="start"
    )


def cancel_project(conn: sqlite3.Connection, actor: str, project_id: int) -> dict[str, object]:
    """Cancel a planned or in-progress project; its logs stay on record."""
    return _transition(
        conn,
        actor,
        project_id,
        allowed=("planned", "in_progress"),
        target="cancelled",
        action="cancel",
    )


def complete_project(
    conn: sqlite3.Connection,
    actor: str,
    project_id: int,
    *,
    force: bool = False,
    ends_on: str = "",
) -> dict[str, object]:
    """Complete an in-progress project.

    The planned volume must have been removed unless ``force`` is set,
    in which case the shortfall is named in the audit detail.
    ``ends_on`` optionally records the actual finish date.
    """
    if not isinstance(force, bool):
        raise ValidationError("invalid_force", "force must be a boolean")
    with store.write_transaction(conn):
        project = get_project(conn, project_id)
        store.require_state(
            project,
            "in_progress",
            "invalid_dredging_project_transition",
            "dredging_project",
            project_id,
            "completed",
        )
        planned = store.as_int(project["planned_volume_m3"])
        removed = store.as_int(project["removed_volume_m3"])
        if removed < planned and not force:
            raise StateError(
                "dredging_project_incomplete",
                f"dredging_project {project_id} has removed {removed} of "
                f"{planned} m3; pass force to complete anyway",
            )
        detail = f"forced at {removed} of {planned} m3" if removed < planned else ""
        return _transition(
            conn,
            actor,
            project_id,
            allowed=("in_progress",),
            target="completed",
            action="complete",
            detail=detail,
            ends_on=ends_on,
        )


def log_dredging(
    conn: sqlite3.Connection,
    actor: str,
    *,
    project_id: int,
    logged_on: str,
    volume_m3: int,
    cost_cents: int = 0,
) -> dict[str, object]:
    """Record one day's dredging against an in-progress project.

    The log row and the project's removed-volume and spent totals are
    written in one transaction, re-reading the project under the lock
    so a concurrent completion cannot slip a log in after the fact.
    """
    day = validate.parse_date(logged_on, "logged_on")
    volume = validate.require_positive(_require_int(volume_m3, "volume_m3"), "volume_m3")
    cost = validate.require_non_negative(_require_int(cost_cents, "cost_cents"), "cost_cents")
    with store.write_transaction(conn):
        project = get_project(conn, project_id)
        store.require_state(
            project,
            "in_progress",
            "dredging_project_not_in_progress",
            "dredging_project",
            project_id,
        )
        if day.isoformat() < str(project["starts_on"]):
            raise ValidationError(
                "log_before_start",
                f"logged_on {day.isoformat()} is before the project start "
                f"{project['starts_on']}",
            )
        log_id = store.insert_row(
            conn,
            "INSERT INTO dredging_logs (project_id, logged_on, volume_m3, "
            "cost_cents, created_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, day.isoformat(), volume, cost, store.utc_now()),
        )
        conn.execute(
            "UPDATE dredging_projects SET removed_volume_m3 = removed_volume_m3 + ?, "
            "spent_cents = spent_cents + ? WHERE id = ?",
            (volume, cost, project_id),
        )
        store.audit(
            conn,
            actor,
            "log",
            "dredging_log",
            log_id,
            f"project {project_id} {volume}m3 {cost}c",
        )
    return get_log(conn, log_id)


def get_log(conn: sqlite3.Connection, log_id: int) -> dict[str, object]:
    """One dredging log by id."""
    return store.fetch_by_id(
        conn, "SELECT * FROM dredging_logs WHERE id = ?", log_id, "log_id", "dredging_log"
    )


def list_logs(
    conn: sqlite3.Connection, *, project_id: int = 0, limit: int = 500
) -> list[dict[str, object]]:
    """Logs oldest first, optionally for one project."""
    store.require_list_options(limit)
    if project_id:
        validate.require_positive(_require_int(project_id, "project_id"), "project_id")
        get_project(conn, project_id)
    return store.fetch_all(
        conn,
        "SELECT * FROM dredging_logs WHERE (? = 0 OR project_id = ?) "
        "ORDER BY logged_on, id LIMIT ?",
        (project_id, project_id, limit),
    )


def dredging_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Portfolio totals: progress, budget variance, and overruns.

    Overall progress is total removed over total planned across every
    project; with no projects it is ``None`` rather than a fabricated
    zero. Budget variance is budget minus spent, so a negative figure
    is an overrun, counted separately in ``over_budget_count``.
    """
    by_status = store.grouped_counts(
        conn, "SELECT status, COUNT(*) FROM dredging_projects GROUP BY status", STATUSES
    )
    totals = store.fetch_all(
        conn,
        "SELECT COUNT(*) AS project_count, "
        "COALESCE(SUM(planned_volume_m3), 0) AS planned_volume_m3, "
        "COALESCE(SUM(removed_volume_m3), 0) AS removed_volume_m3, "
        "COALESCE(SUM(budget_cents), 0) AS budget_cents, "
        "COALESCE(SUM(spent_cents), 0) AS spent_cents, "
        "COALESCE(SUM(spent_cents > budget_cents), 0) AS over_budget_count "
        "FROM dredging_projects",
    )[0]
    planned = store.as_int(totals["planned_volume_m3"])
    removed = store.as_int(totals["removed_volume_m3"])
    budget = store.as_int(totals["budget_cents"])
    spent = store.as_int(totals["spent_cents"])
    return {
        "project_count": totals["project_count"],
        "by_status": by_status,
        "planned_volume_m3": planned,
        "removed_volume_m3": removed,
        "progress_basis_points": removed * 10000 // planned if planned else None,
        "budget_cents": budget,
        "spent_cents": spent,
        "budget_variance_cents": budget - spent,
        "over_budget_count": totals["over_budget_count"],
        "log_count": store.fetch_count(conn, "SELECT COUNT(*) FROM dredging_logs"),
    }
