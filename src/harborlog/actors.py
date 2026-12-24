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
different actors. Authorization over a claimed name alone is not
authentication, so an actor may also be given a token
(``set_actor_token``): only its SHA-256 hash is stored, and while strict
mode is on an actor with a token must present it (``--actor-token-file`` or
``$MOORWISE_ACTOR_TOKEN``) before any command runs. A token may carry an
expiry date (valid through that date); setting a token again rotates it
and replaces the expiry, while ``clear_actor_token`` removes both.
Actors without a token keep the claimed-name behaviour, so tokens can be
rolled out one person at a time; ``SECURITY.md`` spells out the limits
(a token is a shared secret, not a signature, and the database file
still rules).
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from datetime import date

from harborlog import store, validate
from harborlog.errors import (
    ConflictError,
    EnvironmentProblem,
    NotFoundError,
    StateError,
    ValidationError,
)

ROLES = ("admin", "operator", "viewer")
ACTIONS = ("read", "write", "admin")

# Which actions each role may perform while strict mode is on.
_ROLE_ACTIONS: dict[str, tuple[str, ...]] = {
    "viewer": ("read",),
    "operator": ("read", "write"),
    "admin": ("read", "write", "admin"),
}

_STRICT_KEY = "strict_mode"

# Tokens are bearer secrets checked against a stored SHA-256 hash. The
# minimum length keeps an exported or leaked hash expensive to brute
# force; there is no composition rule, a passphrase is fine.
_MIN_TOKEN_LENGTH = 16
_MAX_TOKEN_LENGTH = 256


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _actor_row(conn: sqlite3.Connection, name: str) -> dict[str, object] | None:
    row = store.fetch_first(conn, "SELECT rowid AS row_id, * FROM actors WHERE name = ?", (name,))
    return store.row_dict(row)


def _public(row: dict[str, object]) -> dict[str, object]:
    # token_set says whether a token exists; the hash itself never leaves
    # this module.
    return {
        "name": row["name"],
        "role": row["role"],
        "active": bool(store.as_int(row["active"])),
        "token_set": bool(row.get("token_hash")),
        "token_expires_on": row.get("token_expires_on"),
        "created_at": row["created_at"],
    }


def _require_actor_row(conn: sqlite3.Connection, name: str) -> dict[str, object]:
    clean = validate.require_text(name, "name", max_length=80)
    row = _actor_row(conn, clean)
    if row is None:
        raise NotFoundError("actor_not_found", f"actor {clean} does not exist")
    return row


def _active_admins(conn: sqlite3.Connection) -> int:
    return store.fetch_count(
        conn, "SELECT COUNT(*) FROM actors WHERE role = 'admin' AND active = 1"
    )


def _guard_not_last_admin(conn: sqlite3.Connection, row: dict[str, object], verb: str) -> None:
    if row["role"] == "admin" and store.as_int(row["active"]) == 1 and _active_admins(conn) <= 1:
        raise StateError(
            "last_admin",
            f"cannot {verb} {row['name']}: the last active admin must remain",
        )


def register_actor(
    conn: sqlite3.Connection, actor: str, *, name: str, role: str
) -> dict[str, object]:
    clean_name = validate.require_text(name, "name", max_length=80)
    clean_role = validate.require_choice(role, "role", ROLES)
    with store.write_transaction(conn):
        if _actor_row(conn, clean_name) is not None:
            raise ConflictError("duplicate_actor", f"actor {clean_name} already exists")
        conn.execute(
            "INSERT INTO actors (name, role, active, created_at) VALUES (?, ?, 1, ?)",
            (clean_name, clean_role, store.utc_now()),
        )
        row = _require_actor_row(conn, clean_name)
        store.audit(conn, actor, "register", "actor", store.as_int(row["row_id"]), clean_name)
    return _public(row)


def get_actor(conn: sqlite3.Connection, name: str) -> dict[str, object]:
    return _public(_require_actor_row(conn, name))


def list_actors(
    conn: sqlite3.Connection, *, role: str = "", active_only: bool = False, limit: int = 500
) -> list[dict[str, object]]:
    store.require_list_options(limit, (role, "role", ROLES))
    rows = store.fetch_all(
        conn,
        "SELECT * FROM actors "
        "WHERE (? = '' OR role = ?) AND (? = 0 OR active = 1) "
        "ORDER BY name LIMIT ?",
        (role, role, 1 if active_only else 0, limit),
    )
    return [_public(row) for row in rows]


def set_actor_role(conn: sqlite3.Connection, actor: str, name: str, role: str) -> dict[str, object]:
    clean_role = validate.require_choice(role, "role", ROLES)
    with store.write_transaction(conn):
        row = _require_actor_row(conn, name)
        if clean_role != "admin":
            _guard_not_last_admin(conn, row, "demote")
        conn.execute("UPDATE actors SET role = ? WHERE name = ?", (clean_role, row["name"]))
        store.audit(
            conn,
            actor,
            "set_role",
            "actor",
            store.as_int(row["row_id"]),
            f"{row['name']}: {row['role']}->{clean_role}",
        )
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def deactivate_actor(conn: sqlite3.Connection, actor: str, name: str) -> dict[str, object]:
    with store.write_transaction(conn):
        row = _require_actor_row(conn, name)
        if store.as_int(row["active"]) == 0:
            raise StateError("actor_inactive", f"actor {row['name']} is already inactive")
        _guard_not_last_admin(conn, row, "deactivate")
        conn.execute("UPDATE actors SET active = 0 WHERE name = ?", (row["name"],))
        store.audit(
            conn, actor, "deactivate", "actor", store.as_int(row["row_id"]), str(row["name"])
        )
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def reactivate_actor(conn: sqlite3.Connection, actor: str, name: str) -> dict[str, object]:
    with store.write_transaction(conn):
        row = _require_actor_row(conn, name)
        if store.as_int(row["active"]) == 1:
            raise StateError("actor_active", f"actor {row['name']} is already active")
        conn.execute("UPDATE actors SET active = 1 WHERE name = ?", (row["name"],))
        store.audit(
            conn, actor, "reactivate", "actor", store.as_int(row["row_id"]), str(row["name"])
        )
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def set_actor_token(
    conn: sqlite3.Connection,
    actor: str,
    name: str,
    token: str,
    *,
    expires_on: str | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """Set or rotate an actor's token; only the SHA-256 hash is stored.

    The token itself is never audited, returned, or logged. Setting a
    token takes effect for the next command once strict mode is on; with
    strict mode off it is recorded but not yet required. ``expires_on``
    is the last date the token is valid (inclusive); rotating without
    one clears any previous expiry, so the new token does not silently
    inherit the old token's deadline. An expiry in the past is refused
    rather than storing a token that is already dead.
    """
    if not isinstance(token, str) or not _MIN_TOKEN_LENGTH <= len(token) <= _MAX_TOKEN_LENGTH:
        raise ValidationError(
            "invalid_token",
            f"token must be {_MIN_TOKEN_LENGTH}-{_MAX_TOKEN_LENGTH} characters",
        )
    expiry: date | None = None
    if expires_on is not None:
        expiry = validate.parse_date(expires_on, "expires_on")
        if expiry < (today or date.today()):
            raise ValidationError(
                "invalid_token_expiry",
                "expires_on must not be in the past",
            )
    with store.write_transaction(conn):
        row = _require_actor_row(conn, name)
        conn.execute(
            "UPDATE actors SET token_hash = ?, token_expires_on = ? WHERE name = ?",
            (
                _token_hash(token),
                expiry.isoformat() if expiry is not None else None,
                row["name"],
            ),
        )
        detail = str(row["name"])
        if expiry is not None:
            detail = f"{detail} expires_on={expiry.isoformat()}"
        store.audit(conn, actor, "set_token", "actor", store.as_int(row["row_id"]), detail)
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def clear_actor_token(conn: sqlite3.Connection, actor: str, name: str) -> dict[str, object]:
    """Remove an actor's token and expiry, returning to claimed-name mode.

    Clearing is refused when no token is set, so a mistyped name or a
    repeated clear is reported instead of silently succeeding. The
    actor can authenticate by claimed name again (in strict mode) as
    soon as this commits, so it is an admin action like ``set-token``.
    """
    with store.write_transaction(conn):
        row = _require_actor_row(conn, name)
        if not row.get("token_hash"):
            raise StateError(
                "actor_token_not_set",
                f"actor {row['name']} has no token to clear",
            )
        conn.execute(
            "UPDATE actors SET token_hash = NULL, token_expires_on = NULL WHERE name = ?",
            (row["name"],),
        )
        store.audit(
            conn, actor, "clear_token", "actor", store.as_int(row["row_id"]), str(row["name"])
        )
        updated = _require_actor_row(conn, str(row["name"]))
    return _public(updated)


def strict_mode(conn: sqlite3.Connection) -> bool:
    exists = store.fetch_first(
        conn,
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'actor_settings'",
    )
    if exists is None:
        return False
    row = store.fetch_first(conn, "SELECT value FROM actor_settings WHERE key = ?", (_STRICT_KEY,))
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
    caller = validate.require_actor(actor)
    with store.write_transaction(conn):
        if _active_admins(conn) > 0:
            row = _actor_row(conn, caller)
            if row is None or row["role"] != "admin" or store.as_int(row["active"]) == 0:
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
        store.audit(
            conn,
            caller,
            "strict_mode",
            "actor_settings",
            0,
            "enabled" if enabled else "disabled",
        )
    return {"strict_mode": enabled}


def authorize(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    token: str | None = None,
    *,
    today: date | None = None,
) -> dict[str, object]:
    """Return the authorization decision, or raise if it is refused.

    With strict mode off every action is allowed and the registered role
    (if any) is reported for information. With it on, the actor must be
    registered and active, present their token if one is set (actors
    without a token keep the claimed-name behaviour), and their role
    must cover the action. An expired token is refused with its own
    code, distinct from a missing or wrong token, so the operator knows
    to rotate it rather than retry. ``authenticated`` in the decision
    is True only when a token was actually verified.
    """
    caller = validate.require_actor(actor)
    clean_action = validate.require_choice(action, "action", ACTIONS)
    # An uninitialised or pre-actors database has no registry to consult;
    # strict mode cannot be on there, so nothing is refused. This keeps
    # read-only probes (health, doctor) answering instead of erroring.
    exists = store.fetch_first(
        conn,
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'actors'",
    )
    if exists is None:
        return {
            "actor": caller,
            "action": clean_action,
            "allowed": True,
            "strict_mode": False,
            "role": None,
            "authenticated": False,
        }
    row = _actor_row(conn, caller)
    role = str(row["role"]) if row is not None else None
    if not strict_mode(conn):
        return {
            "actor": caller,
            "action": clean_action,
            "allowed": True,
            "strict_mode": False,
            "role": role,
            "authenticated": False,
        }
    if row is None or store.as_int(row["active"]) == 0:
        raise StateError(
            "unknown_actor",
            f"actor {caller} is not a registered active actor",
        )
    stored_hash = row.get("token_hash")
    authenticated = False
    if stored_hash:
        expires_on = row.get("token_expires_on")
        if expires_on is not None:
            try:
                expiry = validate.parse_date(str(expires_on), "token_expires_on")
            except ValidationError:
                raise EnvironmentProblem(
                    "corrupt_token_expiry",
                    f"actor {caller} has a malformed token expiry: {expires_on!r}",
                ) from None
            if expiry < (today or date.today()):
                raise StateError(
                    "actor_token_expired",
                    f"token for actor {caller} expired on {expiry.isoformat()}; "
                    "an admin must rotate or clear it",
                )
        if not token:
            raise StateError(
                "actor_token_required",
                f"actor {caller} must present a token (--actor-token-file or "
                "$MOORWISE_ACTOR_TOKEN)",
            )
        if not hmac.compare_digest(_token_hash(token), str(stored_hash)):
            raise StateError(
                "actor_token_invalid",
                f"token presented for actor {caller} does not match",
            )
        authenticated = True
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
        "authenticated": authenticated,
    }


def actors_report(conn: sqlite3.Connection, *, today: date | None = None) -> dict[str, object]:
    rows = store.fetch_all(
        conn, "SELECT role, active, COUNT(*) AS total FROM actors GROUP BY role, active"
    )
    by_role: dict[str, dict[str, int]] = {
        role: {"active": 0, "inactive": 0, "total": 0} for role in ROLES
    }
    for row in rows:
        bucket = by_role[str(row["role"])]
        count = store.as_int(row["total"])
        bucket["active" if store.as_int(row["active"]) == 1 else "inactive"] += count
        bucket["total"] += count
    total = sum(bucket["total"] for bucket in by_role.values())
    active = sum(bucket["active"] for bucket in by_role.values())
    # A read-only pre-token database has no token columns yet; report
    # zeroes there instead of erroring, like the other probes.
    columns = {str(column[1]) for column in conn.execute("PRAGMA table_info(actors)")}
    tokens_set = (
        store.fetch_count(conn, "SELECT COUNT(*) FROM actors WHERE token_hash IS NOT NULL")
        if "token_hash" in columns
        else 0
    )
    tokens_expired = (
        store.fetch_count(
            conn,
            "SELECT COUNT(*) FROM actors "
            "WHERE token_hash IS NOT NULL AND token_expires_on IS NOT NULL "
            "AND token_expires_on < ?",
            ((today or date.today()).isoformat(),),
        )
        if "token_expires_on" in columns
        else 0
    )
    return {
        "strict_mode": strict_mode(conn),
        "total": total,
        "active": active,
        "inactive": total - active,
        "tokens_set": tokens_set,
        "tokens_expired": tokens_expired,
        "by_role": by_role,
    }
