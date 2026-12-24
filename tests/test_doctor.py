"""Deep doctor checks: every problem is named, warnings stay exit 0."""

import json
import os
import sqlite3
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from harborlog.actors import register_actor, set_actor_token, set_strict_mode
from harborlog.cli import main
from harborlog.doctor import doctor
from harborlog.errors import ValidationError
from harborlog.registry import create_customer
from harborlog.schema import MIGRATIONS
from harborlog.store import connect
from tests.conftest import ACTOR

TODAY = date(2026, 12, 22)
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def _initialised(tmp_path: Path) -> Path:
    db = tmp_path / "marina.db"
    conn = connect(db)
    create_customer(conn, ACTOR, name="Ada", email="ada@example.com")
    conn.close()
    return db


def _checks(payload: dict[str, object]) -> dict[str, dict[str, object]]:
    checks = payload["checks"]
    assert isinstance(checks, dict)
    return checks


def test_doctor_healthy_database_warns_backup_not_checked(tmp_path: Path) -> None:
    db = _initialised(tmp_path)
    conn = connect(db, read_only=True)
    payload = doctor(conn, database_path=db, today=TODAY, now=NOW)
    conn.close()
    assert payload["status"] == "ok"
    assert payload["integrity"] == "ok"
    assert payload["problems"] == []
    assert payload["warnings"] == ["backup_not_checked"]
    assert payload["schema_version"] == len(MIGRATIONS)
    checks = _checks(payload)
    assert checks["foreign_keys"] == {"status": "ok", "violations": 0, "sample": []}
    assert checks["audit_chain"]["chain_status"] == "verified"
    assert checks["actor_tokens"]["expired"] == 0
    assert checks["backup"]["status"] == "not_checked"
    assert checks["database_permissions"] == {"status": "ok", "mode": "0600"}


def test_doctor_cli_exit_codes_and_text(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = _initialised(tmp_path)
    assert main(["--db", str(db), "--json", "doctor"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"
    assert main(["--db", str(db), "doctor"]) == 0
    text = capsys.readouterr().out
    assert "status: ok" in text
    assert "backup_not_checked" in text
    # Unusable doctor input is exit 2, never a silent default.
    assert main(["--db", str(db), "--json", "doctor", "--max-backup-age-days", "0"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "not_positive"
    # Missing database stays exit 2 and is not created by the probe.
    missing = tmp_path / "missing.db"
    assert main(["--db", str(missing), "--json", "doctor"]) == 2
    assert not missing.exists()


def test_doctor_uninitialised_and_schema_behind_are_problems(tmp_path: Path) -> None:
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    os.chmod(empty, 0o600)
    conn = connect(empty, read_only=True)
    payload = doctor(conn, database_path=empty, today=TODAY, now=NOW)
    conn.close()
    assert payload["status"] == "problems"
    assert payload["problems"] == ["schema_mismatch"]
    assert _checks(payload)["audit_chain"]["status"] == "not_checked"

    db = _initialised(tmp_path)
    raw = sqlite3.connect(db)
    raw.execute("DELETE FROM schema_migrations WHERE version = ?", (len(MIGRATIONS),))
    raw.commit()
    raw.close()
    conn = connect(db, read_only=True)
    payload = doctor(conn, database_path=db, today=TODAY, now=NOW)
    conn.close()
    schema = _checks(payload)["schema"]
    assert schema["status"] == "problem"
    assert schema["missing_versions"] == [len(MIGRATIONS)]


def test_doctor_foreign_key_violation_is_named(tmp_path: Path) -> None:
    db = _initialised(tmp_path)
    raw = sqlite3.connect(db)
    raw.execute("PRAGMA foreign_keys = OFF")
    raw.execute(
        "INSERT INTO vessels (customer_id, name, registration, vessel_type, "
        "length_cm, beam_cm, draft_cm, status, created_at) "
        "VALUES (999, 'Ghost', 'REG-999', 'sail', 1000, 300, 100, 'active', "
        "'2026-12-22T00:00:00Z')"
    )
    raw.commit()
    raw.close()
    conn = connect(db, read_only=True)
    payload = doctor(conn, database_path=db, today=TODAY, now=NOW)
    conn.close()
    assert payload["problems"] == ["foreign_key_violations"]
    foreign_keys = _checks(payload)["foreign_keys"]
    assert foreign_keys["violations"] == 1
    sample = foreign_keys["sample"]
    assert isinstance(sample, list) and sample[0]["table"] == "vessels"
    assert sample[0]["parent_table"] == "customers"


def test_doctor_broken_audit_chain_and_expired_token(tmp_path: Path) -> None:
    db = _initialised(tmp_path)
    conn = connect(db)
    register_actor(conn, ACTOR, name="op", role="operator")
    set_actor_token(conn, ACTOR, "op", "a-long-enough-token", today=TODAY)
    conn.close()
    raw = sqlite3.connect(db)
    raw.execute("UPDATE actors SET token_expires_on = '2026-12-21' WHERE name = 'op'")
    raw.execute("UPDATE audit_log SET detail = 'tampered' WHERE id = 1")
    raw.commit()
    raw.close()
    conn = connect(db, read_only=True)
    payload = doctor(conn, database_path=db, today=TODAY, now=NOW)
    conn.close()
    assert payload["problems"] == ["audit_chain_broken", "actor_token_problems"]
    checks = _checks(payload)
    assert checks["audit_chain"]["first_broken_id"] == 1
    assert checks["audit_chain"]["reason"] == "entry_hash_mismatch"
    # Counts only: doctor answers without authorization, so no actor names.
    assert checks["actor_tokens"]["expired"] == 1
    assert "op" not in json.dumps(checks["actor_tokens"])


def test_doctor_strict_mode_without_active_admin(tmp_path: Path) -> None:
    db = _initialised(tmp_path)
    conn = connect(db)
    register_actor(conn, ACTOR, name="root", role="admin")
    set_strict_mode(conn, "root", True)
    conn.close()
    raw = sqlite3.connect(db)
    raw.execute("UPDATE actors SET active = 0 WHERE name = 'root'")
    raw.commit()
    raw.close()
    conn = connect(db, read_only=True)
    payload = doctor(conn, database_path=db, today=TODAY, now=NOW)
    conn.close()
    assert payload["problems"] == ["strict_mode_problem"]
    strict = _checks(payload)["strict_mode"]
    assert strict["enabled"] is True
    assert strict["active_admins"] == 0


def test_doctor_backup_recency(tmp_path: Path) -> None:
    db = _initialised(tmp_path)
    backups = tmp_path / "backups"
    backups.mkdir()
    conn = connect(db, read_only=True)
    try:
        payload = doctor(conn, database_path=db, backup_dir=backups, today=TODAY, now=NOW)
        assert _checks(payload)["backup"]["reason"] == "no_backups_found"
        assert payload["problems"] == ["backup_overdue_or_missing"]

        fresh = backups / "marina.db"
        fresh.write_bytes(b"backup")
        os.utime(fresh, (NOW.timestamp() - 3600, NOW.timestamp() - 3600))
        payload = doctor(conn, database_path=db, backup_dir=backups, today=TODAY, now=NOW)
        assert payload["status"] == "ok"
        assert payload["warnings"] == []
        assert _checks(payload)["backup"]["newest_backup"] == "marina.db"

        old = NOW.timestamp() - 8 * 86400
        os.utime(fresh, (old, old))
        payload = doctor(
            conn,
            database_path=db,
            backup_dir=backups,
            max_backup_age_days=7,
            today=TODAY,
            now=NOW,
        )
        backup = _checks(payload)["backup"]
        assert backup["status"] == "problem"
        assert backup["age_days"] == 8

        payload = doctor(conn, database_path=db, backup_dir=tmp_path / "nope", today=TODAY, now=NOW)
        assert _checks(payload)["backup"]["reason"] == "backup_directory_missing"
    finally:
        conn.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")
def test_doctor_backup_cli_and_permissions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = _initialised(tmp_path)
    backups = tmp_path / "backups"
    backups.mkdir()
    backup = backups / "marina.db"
    backup.write_bytes(b"backup")
    now = time.time()
    os.utime(backup, (now, now))
    assert main(["--db", str(db), "--json", "doctor", "--backup-dir", str(backups)]) == 0
    assert json.loads(capsys.readouterr().out)["warnings"] == []

    os.chmod(db, 0o644)
    assert main(["--db", str(db), "--json", "doctor", "--backup-dir", str(backups)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["problems"] == ["database_permissions_too_open"]
    assert _checks(payload)["database_permissions"]["mode"] == "0644"


def test_doctor_rejects_non_positive_backup_age(tmp_path: Path) -> None:
    conn = connect(_initialised(tmp_path), read_only=True)
    with pytest.raises(ValidationError) as exc:
        doctor(conn, max_backup_age_days=0)
    conn.close()
    assert exc.value.code == "not_positive"
    assert exc.value.exit_status == 2
