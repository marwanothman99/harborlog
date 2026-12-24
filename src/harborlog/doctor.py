"""Deep, read-only operational checks behind the ``doctor`` command.

``health`` is the cheap liveness probe. ``doctor`` is the slower check an
operator runs when something looks wrong: full SQLite integrity, foreign
keys, migration state, the audit hash chain, actor-token expiry, strict
mode's admin invariant, and database-file permissions.

Backup recency is deliberately opt-in. Moorwise keeps no backup registry,
so it cannot honestly claim a backup is overdue unless the operator says
where backups live with ``--backup-dir``. Without that, the backup check
reports ``not_checked`` and a warning instead of a fabricated pass.

The report is a negative answer (exit 1 through the CLI) when any check
finds a problem. Warnings name things doctor could not cover; they do not
change the exit status.
"""

from __future__ import annotations

import os
import sqlite3
import stat
from datetime import date, datetime, timezone
from pathlib import Path

from harborlog.audit_chain import verify_audit_chain
from harborlog.errors import MoorwiseError
from harborlog.schema import MIGRATIONS
from harborlog.validate import parse_date, require_positive

__all__ = ["doctor"]

_SAMPLE_LIMIT = 20


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {
        str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


_COLUMN_TABLES = {"audit_log", "actors"}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    # PRAGMA cannot bind the table name, so it comes from a closed
    # allowlist, mirroring the SQL identifier discipline elsewhere.
    if table not in _COLUMN_TABLES:
        raise ValueError(f"no column check for {table}")
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _integrity_check(conn: sqlite3.Connection) -> dict[str, object]:
    try:
        messages = [str(row[0]) for row in conn.execute("PRAGMA integrity_check")]
    except sqlite3.Error as exc:
        return {"status": "problem", "messages": [str(exc)], "message_count": 1}
    if messages == ["ok"]:
        return {"status": "ok", "messages": [], "message_count": 0}
    return {
        "status": "problem",
        "messages": messages[:_SAMPLE_LIMIT],
        "message_count": len(messages),
    }


def _foreign_key_check(conn: sqlite3.Connection) -> dict[str, object]:
    violations = 0
    sample: list[dict[str, object]] = []
    try:
        for row in conn.execute("PRAGMA foreign_key_check"):
            violations += 1
            if len(sample) < _SAMPLE_LIMIT:
                sample.append(
                    {
                        "table": str(row[0]),
                        "rowid": row[1],
                        "parent_table": str(row[2]),
                        "foreign_key_index": row[3],
                    }
                )
    except sqlite3.Error as exc:
        return {
            "status": "problem",
            "violations": violations,
            "sample": sample,
            "error": str(exc),
        }
    return {
        "status": "ok" if violations == 0 else "problem",
        "violations": violations,
        "sample": sample,
    }


def _schema_check(conn: sqlite3.Connection, tables: set[str]) -> tuple[dict[str, object], int]:
    expected = len(MIGRATIONS)
    if "schema_migrations" not in tables:
        return (
            {
                "status": "problem",
                "version": 0,
                "expected_version": expected,
                "missing_versions": list(range(1, expected + 1)),
                "extra_versions": [],
                "invalid_versions": 0,
            },
            0,
        )
    applied: set[int] = set()
    invalid = 0
    for row in conn.execute("SELECT version FROM schema_migrations"):
        value = row[0]
        if isinstance(value, bool) or not isinstance(value, int):
            invalid += 1
        else:
            applied.add(value)
    wanted = set(range(1, expected + 1))
    missing = sorted(wanted - applied)
    extra = sorted(applied - wanted)
    version = max(applied, default=0)
    return (
        {
            "status": "ok" if not missing and not extra and invalid == 0 else "problem",
            "version": version,
            "expected_version": expected,
            "missing_versions": missing,
            "extra_versions": extra,
            "invalid_versions": invalid,
        },
        version,
    )


def _audit_check(conn: sqlite3.Connection, tables: set[str]) -> tuple[dict[str, object], bool]:
    """Return the audit check and whether it carries a legacy warning."""
    if "audit_log" not in tables:
        return {"status": "not_checked", "chain_status": "not_checked"}, False
    columns = _columns(conn, "audit_log")
    if not {"prev_hash", "entry_hash"} <= columns:
        # A pre-chain database: schema state already reports the gap, and
        # calling the chain verified would claim evidence it never had.
        return {"status": "not_checked", "chain_status": "not_checked"}, False
    try:
        report = verify_audit_chain(conn)
    except (sqlite3.Error, MoorwiseError, TypeError, ValueError) as exc:
        return (
            {"status": "problem", "chain_status": "failed", "error": str(exc)},
            False,
        )
    verified = report["status"] == "verified"
    check = {key: value for key, value in report.items() if key != "status"}
    check["status"] = "ok" if verified else "problem"
    check["chain_status"] = report["status"]
    legacy = report["legacy_entries"]
    return check, isinstance(legacy, int) and legacy > 0


def _actor_checks(
    conn: sqlite3.Connection, tables: set[str], today: date
) -> tuple[dict[str, object], dict[str, object]]:
    """Token expiry and the strict-mode admin invariant, counts only.

    Doctor answers without actor authorization (like ``health``), so it
    reports how many tokens expired, never whose.
    """
    if "actors" not in tables:
        return (
            {"status": "not_checked", "expired": 0, "malformed_expiry": 0},
            {"status": "not_checked", "enabled": False, "active_admins": 0},
        )
    columns = _columns(conn, "actors")
    if {"token_hash", "token_expires_on"} <= columns:
        expired = 0
        malformed = 0
        rows = conn.execute(
            "SELECT token_expires_on FROM actors "
            "WHERE token_hash IS NOT NULL AND token_expires_on IS NOT NULL"
        )
        for row in rows:
            try:
                expiry = parse_date(str(row[0]), "token_expires_on")
            except MoorwiseError:
                malformed += 1
            else:
                if expiry < today:
                    expired += 1
        tokens: dict[str, object] = {
            "status": "ok" if expired == 0 and malformed == 0 else "problem",
            "expired": expired,
            "malformed_expiry": malformed,
        }
    else:
        tokens = {"status": "not_checked", "expired": 0, "malformed_expiry": 0}

    enabled = False
    setting_valid = True
    if "actor_settings" in tables:
        row = conn.execute("SELECT value FROM actor_settings WHERE key = 'strict_mode'").fetchone()
        if row is not None:
            if row[0] in ("0", "1"):
                enabled = row[0] == "1"
            else:
                setting_valid = False
    active_admins = int(
        conn.execute("SELECT COUNT(*) FROM actors WHERE role = 'admin' AND active = 1").fetchone()[
            0
        ]
    )
    strict_ok = setting_valid and (not enabled or active_admins > 0)
    strict: dict[str, object] = {
        "status": "ok" if strict_ok else "problem",
        "enabled": enabled,
        "active_admins": active_admins,
    }
    if not setting_valid:
        strict["error"] = "strict_mode setting is not 0 or 1"
    return tokens, strict


def _permissions_check(database_path: str | Path | None) -> dict[str, object]:
    if database_path is None or str(database_path) == ":memory:" or os.name == "nt":
        return {"status": "not_checked", "mode": None}
    try:
        mode = stat.S_IMODE(Path(database_path).stat().st_mode)
    except OSError as exc:
        return {"status": "problem", "mode": None, "error": str(exc)}
    # The database holds customer and payment records; group/other access
    # is a finding even though doctor itself only reads.
    return {
        "status": "problem" if mode & 0o077 else "ok",
        "mode": f"{mode:04o}",
    }


def _backup_check(
    backup_dir: str | Path | None,
    *,
    max_age_days: int,
    now: datetime,
) -> tuple[dict[str, object], bool]:
    """Backup recency from file timestamps; second value flags a warning."""
    if backup_dir is None:
        return (
            {"status": "not_checked", "max_age_days": max_age_days},
            True,
        )
    directory = Path(backup_dir)
    base: dict[str, object] = {
        "directory": str(directory),
        "max_age_days": max_age_days,
    }
    if not directory.is_dir():
        return {**base, "status": "problem", "reason": "backup_directory_missing"}, False
    newest: Path | None = None
    newest_mtime = 0.0
    try:
        for entry in directory.iterdir():
            if entry.is_file():
                mtime = entry.stat().st_mtime
                if newest is None or mtime > newest_mtime:
                    newest, newest_mtime = entry, mtime
    except OSError as exc:
        return {**base, "status": "problem", "error": str(exc)}, False
    if newest is None:
        return {**base, "status": "problem", "reason": "no_backups_found"}, False
    age_seconds = now.timestamp() - newest_mtime
    check: dict[str, object] = {
        **base,
        "newest_backup": newest.name,
        "age_days": int(age_seconds // 86400) if age_seconds >= 0 else 0,
    }
    if age_seconds < 0:
        # A future timestamp cannot prove recency; say so, but clock skew
        # alone is a warning, not a failed check.
        return {**check, "status": "ok", "reason": "backup_timestamp_in_future"}, True
    overdue = age_seconds > max_age_days * 86400
    return {**check, "status": "problem" if overdue else "ok"}, False


def doctor(
    conn: sqlite3.Connection,
    *,
    database_path: str | Path | None = None,
    backup_dir: str | Path | None = None,
    max_backup_age_days: int = 7,
    today: date | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Run every deep check and return the report; never writes.

    A corrupt or uninitialised database is reported, not raised: the
    operator running doctor already suspects trouble and needs the full
    picture in one answer. Only unusable doctor input (a non-positive
    backup age limit) raises, through the typed contract.
    """
    require_positive(max_backup_age_days, "max_backup_age_days")
    checked_at = now or datetime.now(timezone.utc)
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=timezone.utc)

    try:
        tables = _tables(conn)
    except sqlite3.Error:
        tables = set()
    integrity = _integrity_check(conn)
    foreign_keys = _foreign_key_check(conn)
    try:
        schema, schema_version = _schema_check(conn, tables)
    except sqlite3.Error as exc:
        schema = {
            "status": "problem",
            "version": 0,
            "expected_version": len(MIGRATIONS),
            "error": str(exc),
        }
        schema_version = 0
    audit, audit_legacy = _audit_check(conn, tables)
    try:
        tokens, strict = _actor_checks(conn, tables, today or checked_at.date())
    except sqlite3.Error as exc:
        tokens = {"status": "problem", "expired": 0, "malformed_expiry": 0, "error": str(exc)}
        strict = {"status": "problem", "enabled": False, "active_admins": 0, "error": str(exc)}
    permissions = _permissions_check(database_path)
    backup, backup_warning = _backup_check(
        backup_dir, max_age_days=max_backup_age_days, now=checked_at
    )

    checks: dict[str, object] = {
        "integrity": integrity,
        "foreign_keys": foreign_keys,
        "schema": schema,
        "audit_chain": audit,
        "actor_tokens": tokens,
        "strict_mode": strict,
        "database_permissions": permissions,
        "backup": backup,
    }
    problem_codes = {
        "integrity": "integrity_failed",
        "foreign_keys": "foreign_key_violations",
        "schema": "schema_mismatch",
        "audit_chain": "audit_chain_broken",
        "actor_tokens": "actor_token_problems",
        "strict_mode": "strict_mode_problem",
        "database_permissions": "database_permissions_too_open",
        "backup": "backup_overdue_or_missing",
    }
    problems = [
        problem_codes[name]
        for name, check in checks.items()
        if isinstance(check, dict) and check.get("status") == "problem"
    ]
    warnings: list[str] = []
    if audit_legacy:
        warnings.append("audit_legacy_entries_not_covered")
    if backup_warning:
        warnings.append(
            "backup_not_checked" if backup_dir is None else "backup_timestamp_in_future"
        )
    if permissions["status"] == "not_checked":
        warnings.append("database_permissions_not_checked")

    return {
        "status": "problems" if problems else "ok",
        # Kept from the original doctor payload for existing scripts.
        "integrity": "ok" if integrity["status"] == "ok" else "failed",
        "tables": len(tables),
        "schema_version": schema_version,
        "expected_schema_version": len(MIGRATIONS),
        "checks": checks,
        "problems": problems,
        "warnings": warnings,
    }
