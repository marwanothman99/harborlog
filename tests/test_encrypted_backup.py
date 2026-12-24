"""Encrypted backups: round trip, wrong passphrase, tamper, CLI env."""

import os
import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from harborlog.cli import main
from harborlog.encrypted_backup import MAGIC, _xor, is_encrypted_backup
from harborlog.errors import EnvironmentProblem
from harborlog.registry import create_customer, list_customers
from harborlog.store import connect
from harborlog.transfer import backup_database, restore_database
from tests.conftest import ACTOR

PASSPHRASE = "correct horse battery staple"  # noqa: S105 - test fixture


def _source(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "marina.db")
    create_customer(conn, ACTOR, name="Ada", email="ada@example.com")
    return conn


def test_encrypted_backup_round_trip(tmp_path: Path) -> None:
    conn = _source(tmp_path)
    backup = tmp_path / "backup.enc"
    result = backup_database(conn, backup, PASSPHRASE)
    conn.close()
    assert result["encrypted"] is True
    assert result["integrity"] == "ok"
    assert is_encrypted_backup(backup)
    assert backup.read_bytes().startswith(MAGIC)
    assert b"ada@example.com" not in backup.read_bytes()
    if sys.platform != "win32":
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    # No plaintext temp file is left behind.
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".harborlog")] == []

    restored = tmp_path / "restored.db"
    outcome = restore_database(backup, restored, PASSPHRASE)
    assert outcome["encrypted"] is True
    check = connect(restored)
    assert list_customers(check)[0]["name"] == "Ada"
    check.close()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".harborlog")] == []


def test_wrong_passphrase_is_typed_and_writes_nothing(tmp_path: Path) -> None:
    conn = _source(tmp_path)
    backup = tmp_path / "backup.enc"
    backup_database(conn, backup, PASSPHRASE)
    conn.close()
    restored = tmp_path / "restored.db"
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(backup, restored, "wrong passphrase entirely")
    assert exc.value.code == "backup_passphrase_invalid"
    assert exc.value.exit_status == 2
    assert not restored.exists()


def test_missing_and_short_passphrase_refused(tmp_path: Path) -> None:
    conn = _source(tmp_path)
    with pytest.raises(EnvironmentProblem) as exc:
        backup_database(conn, tmp_path / "a.enc", "")
    assert exc.value.code == "backup_passphrase_required"
    assert not (tmp_path / "a.enc").exists()
    with pytest.raises(EnvironmentProblem) as exc:
        backup_database(conn, tmp_path / "b.enc", "short")
    assert exc.value.code == "backup_passphrase_too_short"
    assert not (tmp_path / "b.enc").exists()

    backup = tmp_path / "backup.enc"
    backup_database(conn, backup, PASSPHRASE)
    conn.close()
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(backup, tmp_path / "restored.db")
    assert exc.value.code == "backup_passphrase_required"
    assert not (tmp_path / "restored.db").exists()


def test_tampered_ciphertext_refused(tmp_path: Path) -> None:
    conn = _source(tmp_path)
    backup = tmp_path / "backup.enc"
    backup_database(conn, backup, PASSPHRASE)
    conn.close()
    data = bytearray(backup.read_bytes())
    data[-40] ^= 0xFF  # inside the ciphertext, before the tag
    backup.write_bytes(bytes(data))
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(backup, tmp_path / "restored.db", PASSPHRASE)
    assert exc.value.code == "backup_passphrase_invalid"
    assert not (tmp_path / "restored.db").exists()


def test_truncated_encrypted_backup_is_corrupt(tmp_path: Path) -> None:
    conn = _source(tmp_path)
    backup = tmp_path / "backup.enc"
    backup_database(conn, backup, PASSPHRASE)
    conn.close()
    backup.write_bytes(backup.read_bytes()[:100])
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(backup, tmp_path / "restored.db", PASSPHRASE)
    assert exc.value.code == "backup_corrupt"


def test_plain_backup_still_plain(tmp_path: Path) -> None:
    conn = _source(tmp_path)
    backup = tmp_path / "backup.db"
    result = backup_database(conn, backup)
    conn.close()
    assert result["encrypted"] is False
    assert not is_encrypted_backup(backup)
    outcome = restore_database(backup, tmp_path / "restored.db")
    assert outcome["encrypted"] is False


def test_cli_encrypt_reads_passphrase_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    backup = tmp_path / "backup.enc"
    monkeypatch.delenv("MOORWISE_BACKUP_PASSPHRASE", raising=False)
    assert main(["--db", str(db), "backup", "--encrypt", str(backup)]) == 2
    assert not backup.exists()
    monkeypatch.setenv("MOORWISE_BACKUP_PASSPHRASE", PASSPHRASE)
    assert main(["--db", str(db), "backup", "--encrypt", str(backup)]) == 0
    assert is_encrypted_backup(backup)
    restored = tmp_path / "restored.db"
    assert main(["restore", str(backup), str(restored)]) == 0
    monkeypatch.setenv("MOORWISE_BACKUP_PASSPHRASE", "wrong passphrase entirely")
    assert main(["restore", str(backup), str(tmp_path / "other.db")]) == 2
    assert not (tmp_path / "other.db").exists()
    # The passphrase never appears in the backup file itself.
    assert PASSPHRASE.encode() not in backup.read_bytes()
    assert os.environ["MOORWISE_BACKUP_PASSPHRASE"] != PASSPHRASE


def test_xor_is_byte_exact_and_strict_about_length() -> None:
    assert _xor(b"", b"") == b""
    assert _xor(b"\x00\xff\x0f", b"\xff\x0f\xf0") == b"\xff\xf0\xff"
    with pytest.raises(ValueError, match="differ in length"):
        _xor(b"ab", b"a")
