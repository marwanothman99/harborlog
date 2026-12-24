"""Tamper-evident audit hash chain: linking, verification, legacy rows."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from harborlog.cli import main
from harborlog.store import AUDIT_GENESIS_HASH, audit, connect, verify_audit_chain, write_transaction
from harborlog.transfer import export_data, import_data
from tests.conftest import ACTOR


def _three_entries(conn: sqlite3.Connection) -> None:
    audit(conn, ACTOR, "create", "customer", 1, "Ada")
    audit(conn, ACTOR, "create", "vessel", 1, "Analytical")
    audit(conn, ACTOR, "status", "customer", 1, "suspended")


def test_chain_links_to_genesis_and_verifies(conn: sqlite3.Connection) -> None:
    _three_entries(conn)
    rows = conn.execute("SELECT prev_hash, entry_hash FROM audit_log ORDER BY id").fetchall()
    assert rows[0][0] == AUDIT_GENESIS_HASH
    assert rows[1][0] == rows[0][1]
    assert rows[2][0] == rows[1][1]
    assert all(len(str(row[1])) == 64 for row in rows)
    result = verify_audit_chain(conn)
    assert result == {
        "status": "verified",
        "entries": 3,
        "legacy_entries": 0,
        "verified_entries": 3,
        "first_broken_id": None,
        "reason": None,
        "chain_head": rows[2][1],
    }


def test_empty_and_legacy_only_logs_verify_honestly(conn: sqlite3.Connection) -> None:
    empty = verify_audit_chain(conn)
    assert empty["status"] == "verified"
    assert empty["entries"] == 0
    assert empty["chain_head"] is None

    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) "
        "VALUES ('ada', 'create', 'customer', 1, '', '2026-01-01T00:00:00Z')"
    )
    legacy = verify_audit_chain(conn)
    assert legacy["status"] == "verified"
    assert legacy["legacy_entries"] == 1
    assert legacy["verified_entries"] == 0
    assert legacy["chain_head"] is None


def test_legacy_prefix_then_chain_starts_at_genesis(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) "
        "VALUES ('ada', 'create', 'customer', 1, '', '2026-01-01T00:00:00Z')"
    )
    audit(conn, ACTOR, "create", "vessel", 1)
    row = conn.execute("SELECT prev_hash FROM audit_log WHERE entry_hash IS NOT NULL").fetchone()
    assert row[0] == AUDIT_GENESIS_HASH
    result = verify_audit_chain(conn)
    assert result["status"] == "verified"
    assert result["legacy_entries"] == 1
    assert result["verified_entries"] == 1


def test_edited_entry_breaks_its_hash(conn: sqlite3.Connection) -> None:
    _three_entries(conn)
    conn.execute("UPDATE audit_log SET detail = 'forged' WHERE id = 2")
    result = verify_audit_chain(conn)
    assert result["status"] == "broken"
    assert result["first_broken_id"] == 2
    assert result["reason"] == "entry_hash_mismatch"
    assert result["verified_entries"] == 1


def test_edited_actor_breaks_its_hash(conn: sqlite3.Connection) -> None:
    _three_entries(conn)
    conn.execute("UPDATE audit_log SET actor = 'mallory' WHERE id = 1")
    result = verify_audit_chain(conn)
    assert result["status"] == "broken"
    assert result["first_broken_id"] == 1
    assert result["reason"] == "entry_hash_mismatch"
    assert result["chain_head"] is None


def test_deleted_middle_entry_breaks_next_link(conn: sqlite3.Connection) -> None:
    _three_entries(conn)
    conn.execute("DELETE FROM audit_log WHERE id = 2")
    result = verify_audit_chain(conn)
    assert result["status"] == "broken"
    assert result["first_broken_id"] == 3
    assert result["reason"] == "prev_hash_mismatch"
    assert result["verified_entries"] == 1


def test_stripped_hashes_after_chain_start_are_broken(conn: sqlite3.Connection) -> None:
    _three_entries(conn)
    conn.execute("UPDATE audit_log SET prev_hash = NULL, entry_hash = NULL WHERE id = 2")
    result = verify_audit_chain(conn)
    assert result["status"] == "broken"
    assert result["first_broken_id"] == 2
    assert result["reason"] == "legacy_after_chain_start"


def test_half_stripped_and_malformed_hashes_are_broken(conn: sqlite3.Connection) -> None:
    _three_entries(conn)
    conn.execute("UPDATE audit_log SET entry_hash = NULL WHERE id = 2")
    result = verify_audit_chain(conn)
    assert result["first_broken_id"] == 2
    assert result["reason"] == "missing_hash"

    conn.execute("UPDATE audit_log SET entry_hash = ? WHERE id = 2", ("z" * 64,))
    result = verify_audit_chain(conn)
    assert result["first_broken_id"] == 2
    assert result["reason"] == "invalid_hash_format"


def test_rolled_back_audit_leaves_no_fork(conn: sqlite3.Connection) -> None:
    audit(conn, ACTOR, "create", "customer", 1)
    with pytest.raises(RuntimeError), write_transaction(conn):
        audit(conn, ACTOR, "create", "vessel", 1)
        raise RuntimeError("crash mid-write")
    audit(conn, ACTOR, "create", "berth", 1)
    result = verify_audit_chain(conn)
    assert result["status"] == "verified"
    assert result["entries"] == 2


def test_export_import_preserves_chain(seeded: sqlite3.Connection) -> None:
    payload = export_data(seeded)
    fresh = connect(":memory:")
    import_data(fresh, ACTOR, payload)
    result = verify_audit_chain(fresh)
    assert result["status"] == "verified"
    assert result["legacy_entries"] == 0
    # Seeded entries plus the import entry chained onto the imported head.
    assert result["verified_entries"] == result["entries"] == 4


def test_pre_chain_export_imports_as_legacy(seeded: sqlite3.Connection) -> None:
    payload = export_data(seeded)
    tables = payload["tables"]
    assert isinstance(tables, dict)
    for row in tables["audit_log"]:
        del row["prev_hash"]
        del row["entry_hash"]
    fresh = connect(":memory:")
    import_data(fresh, ACTOR, payload)
    result = verify_audit_chain(fresh)
    assert result["status"] == "verified"
    assert result["legacy_entries"] == 3
    assert result["verified_entries"] == 1


def test_cli_verify_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    conn = connect(db)
    _three_entries(conn)
    conn.close()

    assert main(["--db", str(db), "--json", "audit", "verify"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "verified"
    assert payload["verified_entries"] == 3

    conn = connect(db)
    conn.execute("UPDATE audit_log SET detail = 'forged' WHERE id = 2")
    conn.close()
    assert main(["--db", str(db), "--json", "audit", "verify"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "broken"
    assert payload["first_broken_id"] == 2
    assert payload["reason"] == "entry_hash_mismatch"
