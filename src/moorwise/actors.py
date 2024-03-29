"""Actor registry, roles, and strict-mode authorization.

Every mutation in Moorwise is audited under a caller-supplied actor name.
By default that name is attribution only: anyone with the database file can
claim any name, and ``SECURITY.md`` says so. This module adds the opt-in
strict mode for offices that want segregation of duties on top: actors are
registered with a role (``admin``, ``operator``, or ``viewer``), and while
strict mode is on, ``authorize`` refuses unknown or deactivated actors,
limits viewers to reads, and reserves admin actions for admins.

Strict mode is off until explicitly enabled, so existing single-operator
databases keep working unchanged. Two guards keep an office from locking
itself out: the last active admin can neither be deactivated nor demoted,
and strict mode cannot be enabled until an active admin exists to
administer it. Toggling strict mode requires an active admin caller once
one exists; before that (bootstrap) any caller may set it, which is also
the recovery path if every admin row is somehow removed by hand.

Actor names match exactly, including case: ``Ada`` and ``ada`` are two
different actors. Authorization here is still not authentication -- it
checks the claimed name against the registry, it does not prove the caller
is that person -- but it stops accidental or casual role violations and
makes the audit trail mean something.
"""

from __future__ import annotations

import sqlite3

from moorwise.errors import (
    ConflictError,
    EnvironmentProblem,
    NotFoundError,
    StateError,
    ValidationError,
)
from moorwise.store import as_int, audit, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import require_actor, require_choice, require_positive, require_text

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS actors (
    name TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('admin', 'operator', 'viewer')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actor_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS actors_role_active
    ON actors (role, active);
"""

ROLES = ("admin", "operator", "viewer")
ACTIONS = ("read", "write", "admin")

# Which actions each role may perform while strict mode is on.
_ROLE_ACTIONS: dict[str, tuple[str, ...]] = {
    "viewer": ("read",),
    "operator": ("read", "write"),
    "admin": ("read", "write", "admin"),
}

_STRICT_KEY = "strict_mode"


def _actor_row(conn: sqlite3.Connection, name: str) -> dict[str, object] | None:
    row = conn.execute("SELECT rowid AS row_id, * FROM actors WHERE name = ?", (name,)).fetchone()
    return dict(row) if row is not None else None


def _public(row: dict[str, object]) -> dict[str, object]:
    return {
        "name": row["name"],
        "role": row["role"],
        "active": bool(as_int(row["active"])),
        "created_at": row["created_at"],
    }


def _require_actor_row(conn: sqlite3.Connection, name: str) -> dict[str, object]:
    clean = require_text(name, "name", max_length=80)
    row = _actor_row(conn, clean)
    if row is None:
        raise NotFoundError("actor_not_found", f"actor {clean} does not exist")
    return row


def _active_admins(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) FROM actors WHERE role = 'admin' AND active = 1").fetchone()
    return as_int(row[0]) if row is not None else 0


def _guard_not_last_admin(conn: sqlite3.Connection, row: dict[str, object], verb: str) -> None:
    if row["role"] == "admin" and as_int(row["active"]) == 1 and _active_admins(conn) <= 1:
        raise StateError(
            "last_admin",
            f"cannot {verb} {row['name']}: the last active admin must remain",
        )


def register_actor(
    conn: sqlite3.Connection, actor: str, *, name: str, role: str
) -> dict[str, object]:
    clean_name = require_text(name, "name", max_length=80)
    clean_role = require_choice(role, "role", ROLES)
    with write_transaction(conn):
        if _actor_row(conn, clean_name) is not None:
            raise ConflictError("duplicate_actor", f"actor {clean_name} already exists")
        conn.execute(
            "INSERT INTO actors (name, role, active, created_at) VALUES (?, ?, 1, ?)",
            (clean_name, clean_role, utc_now()),
        )
        row = _require_actor_row(conn, clean_name)
        audit(conn, actor, "register", "actor", as_int(row["row_id"]), clean_name)
    return _public(row)


def get_actor(conn: sqlite3.Connection, name: str) -> dict[str, object]:
    return _public(_require_actor_row(conn, name))


def list_actors(
    conn: sqlite3.Connection, *, role: str = "", active_only: bool = False, limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    if role:
        require_choice(role, "role", ROLES)
    rows = conn.execute(
        "SELECT * FROM actors "
        "WHERE (? = '' OR role = ?) AND (? = 0 OR active = 1) "
        "ORDER BY name LIMIT ?",
        (role, role, 1 if active_only else 0, limit),
    ).fetchall()
    return [_public(row) for row in rows_to_dicts(rows)]


def set_actor_role(conn: sqlite3.Connection, actor: str, name: str, role: str) -> dict[str, object]:
    clean_role = require_choice(role, "role", ROLES)
    with write_transaction(conn):
        row = _require_actor_row(conn, name)
        if clean_role != "admin":
            _guard_not_last_admin(conn, row, "demote")
        conn.execute("UPDATE actors SET role = ? WHERE name = ?", (clean_role, row["name"]))
        audit(
            conn,
            actor,
            "set_role",
            "actor",
            as_int(row["row_id"]),
            f"{row['name']}: {row['role']}->{clean_role}",
        )
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def deactivate_actor(conn: sqlite3.Connection, actor: str, name: str) -> dict[str, object]:
    with write_transaction(conn):
        row = _require_actor_row(conn, name)
        if as_int(row["active"]) == 0:
            raise StateError("actor_inactive", f"actor {row['name']} is already inactive")
        _guard_not_last_admin(conn, row, "deactivate")
        conn.execute("UPDATE actors SET active = 0 WHERE name = ?", (row["name"],))
        audit(conn, actor, "deactivate", "actor", as_int(row["row_id"]), str(row["name"]))
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def reactivate_actor(conn: sqlite3.Connection, actor: str, name: str) -> dict[str, object]:
    with write_transaction(conn):
        row = _require_actor_row(conn, name)
        if as_int(row["active"]) == 1:
            raise StateError("actor_active", f"actor {row['name']} is already active")
        conn.execute("UPDATE actors SET active = 1 WHERE name = ?", (row["name"],))
        audit(conn, actor, "reactivate", "actor", as_int(row["row_id"]), str(row["name"]))
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def strict_mode(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM actor_settings WHERE key = ?", (_STRICT_KEY,)).fetchone()
    if row is None:
        return False
    if row[0] not in ("0", "1"):
        raise EnvironmentProblem(
            "corrupt_setting", f"actor_settings {_STRICT_KEY} is not 0 or 1: {row[0]!r}"
        )
    return bool(row[0] == "1")


def set_strict_mode(conn: sqlite3.Connection, actor: str, enabled: bool) -> dict[str, object]:
    if not isinstance(enabled, bool):
        raise ValidationError("invalid_strict_mode", "enabled must be a boolean")
    caller = require_actor(actor)
    with write_transaction(conn):
        if _active_admins(conn) > 0:
            row = _actor_row(conn, caller)
            if row is None or row["role"] != "admin" or as_int(row["active"]) == 0:
                raise StateError(
                    "insufficient_role",
                    "only an active admin may change strict mode",
                )
        elif enabled:
            # Nobody could administer (or switch off) strict mode, and every
            # authorize call would refuse: refuse to enter that state.
            raise StateError(
                "no_active_admin",
                "register an active admin before enabling strict mode",
            )
        conn.execute(
            "INSERT INTO actor_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_STRICT_KEY, "1" if enabled else "0"),
        )
        audit(
            conn,
            caller,
            "strict_mode",
            "actor_settings",
            0,
            "enabled" if enabled else "disabled",
        )
    return {"strict_mode": enabled}


def authorize(conn: sqlite3.Connection, actor: str, action: str) -> dict[str, object]:
    """Return the authorization decision, or raise if it is refused.

    With strict mode off every action is allowed and the registered role
    (if any) is reported for information. With it on, the actor must be
    registered and active, and their role must cover the action.
    """
    caller = require_actor(actor)
    clean_action = require_choice(action, "action", ACTIONS)
    row = _actor_row(conn, caller)
    role = str(row["role"]) if row is not None else None
    if not strict_mode(conn):
        return {
            "actor": caller,
            "action": clean_action,
            "allowed": True,
            "strict_mode": False,
            "role": role,
        }
    if row is None or as_int(row["active"]) == 0:
        raise StateError(
            "unknown_actor",
            f"actor {caller} is not a registered active actor",
        )
    if clean_action not in _ROLE_ACTIONS[str(row["role"])]:
        raise StateError(
            "insufficient_role",
            f"actor {caller} ({row['role']}) may not perform {clean_action} actions",
        )
    return {
        "actor": caller,
        "action": clean_action,
        "allowed": True,
        "strict_mode": True,
        "role": role,
    }


def actors_report(conn: sqlite3.Connection) -> dict[str, object]:
    rows = conn.execute(
        "SELECT role, active, COUNT(*) AS total FROM actors GROUP BY role, active"
    ).fetchall()
    by_role: dict[str, dict[str, int]] = {
        role: {"active": 0, "inactive": 0, "total": 0} for role in ROLES
    }
    for row in rows:
        bucket = by_role[str(row["role"])]
        count = as_int(row["total"])
        bucket["active" if as_int(row["active"]) == 1 else "inactive"] += count
        bucket["total"] += count
    total = sum(bucket["total"] for bucket in by_role.values())
    active = sum(bucket["active"] for bucket in by_role.values())
    return {
        "strict_mode": strict_mode(conn),
        "total": total,
        "active": active,
        "inactive": total - active,
        "by_role": by_role,
    }
