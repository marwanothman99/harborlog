"""Error paths: corrupt databases, bad imports, backup/restore failures.

These pin the typed-error contract where the environment is at fault:
a garbage file, a hand-edited export, a missing directory. Nothing here
may surface as a raw sqlite3 exception or a traceback.
"""

import json
import sqlite3
from pathlib import Path

import pytest

from harborlog.cli import main
from harborlog.errors import EnvironmentProblem, ValidationError
from harborlog.registry import create_customer
from harborlog.store import (
    as_int,
    connect,
    health,
    integrity_ok,
    mark_invoiced,
    migrate,
    require_unique,
    set_status,
)
from harborlog.transfer import (
    backup_database,
    export_data,
    import_data,
    import_json,
    list_audit,
    restore_database,
)
from tests.conftest import ACTOR


def _corrupt(tmp_path: Path) -> Path:
    path = tmp_path / "corrupt.db"
    path.write_bytes(b"this is not a sqlite database" * 64)
    return path


def test_connect_corrupt_database_is_typed(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem) as exc:
        connect(_corrupt(tmp_path))
    assert exc.value.code == "db_unusable"
    assert exc.value.exit_status == 2


def test_integrity_and_health_on_corrupt_database(tmp_path: Path) -> None:
    conn = connect(_corrupt(tmp_path), read_only=True)
    assert integrity_ok(conn) is False
    payload = health(conn)
    conn.close()
    assert payload["status"] == "unhealthy"
    assert payload["database"] == "unreachable"
    assert payload["integrity"] == "failed"
    assert payload["schema_version"] == 0
    assert payload["tables"] == 0


def test_health_and_doctor_cli_on_corrupt_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = _corrupt(tmp_path)
    # The probe answers "unhealthy" (exit 1) instead of crashing, even
    # though the actor registry cannot be read from a corrupt file.
    assert main(["--db", str(db), "--json", "health"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "unhealthy"
    # Doctor reports the full problem list as a negative answer.
    assert main(["--db", str(db), "--json", "doctor"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "problems"
    assert payload["integrity"] == "failed"
    assert payload["tables"] == 0
    assert "integrity_failed" in payload["problems"]
    # A real command on the same file is unusable input: exit 2, typed.
    assert main(["--db", str(db), "--json", "customer", "list"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "db_error"


def test_truncated_database_is_typed(tmp_path: Path) -> None:
    path = tmp_path / "marina.db"
    conn = connect(path)
    create_customer(conn, ACTOR, name="Ada", email="ada@example.com")
    conn.close()
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 3])
    with pytest.raises(EnvironmentProblem) as exc:
        connect(path)
    assert exc.value.code == "db_unusable"


def test_restore_corrupt_backup_is_typed_and_writes_nothing(tmp_path: Path) -> None:
    dest = tmp_path / "restored.db"
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(_corrupt(tmp_path), dest)
    assert exc.value.code == "backup_corrupt"
    assert not dest.exists()


def test_restore_missing_backup_and_existing_target(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(tmp_path / "nope.db", tmp_path / "out.db")
    assert exc.value.code == "backup_not_found"
    source = tmp_path / "marina.db"
    connect(source).close()
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(source, source)
    assert exc.value.code == "restore_target_exists"


def test_backup_missing_directory_and_existing_destination(tmp_path: Path) -> None:
    conn = connect(":memory:")
    with pytest.raises(EnvironmentProblem) as exc:
        backup_database(conn, tmp_path / "nope" / "backup.db")
    assert exc.value.code == "backup_directory_missing"
    existing = tmp_path / "backup.db"
    existing.write_bytes(b"occupied")
    with pytest.raises(EnvironmentProblem) as exc:
        backup_database(conn, existing)
    assert exc.value.code == "backup_exists"
    assert existing.read_bytes() == b"occupied"


def test_backup_from_corrupt_source_leaves_no_partial_file(tmp_path: Path) -> None:
    conn = connect(_corrupt(tmp_path), read_only=True)
    dest = tmp_path / "backup.db"
    with pytest.raises(EnvironmentProblem) as exc:
        backup_database(conn, dest)
    conn.close()
    assert exc.value.code in {"backup_failed", "backup_corrupt"}
    assert not dest.exists()


def test_import_duplicate_key_names_the_row(seeded: sqlite3.Connection) -> None:
    payload = export_data(seeded)
    tables = payload["tables"]
    assert isinstance(tables, dict)
    tables["customers"].append(dict(tables["customers"][0]))
    fresh = connect(":memory:")
    with pytest.raises(ValidationError) as exc:
        import_data(fresh, ACTOR, payload)
    assert exc.value.code == "invalid_export_row"
    assert exc.value.message.startswith("customers row 1:")
    assert fresh.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_import_check_constraint_names_the_row(seeded: sqlite3.Connection) -> None:
    payload = export_data(seeded)
    tables = payload["tables"]
    assert isinstance(tables, dict)
    tables["berths"][0]["nightly_cents"] = -5
    fresh = connect(":memory:")
    with pytest.raises(ValidationError) as exc:
        import_data(fresh, ACTOR, payload)
    assert exc.value.code == "invalid_export_row"
    assert exc.value.message.startswith("berths row 0:")


def test_import_format_variants(seeded: sqlite3.Connection) -> None:
    fresh = connect(":memory:")
    with pytest.raises(ValidationError) as exc:
        import_json(fresh, ACTOR, "{not json")
    assert exc.value.code == "invalid_json"
    for payload, code in [
        ("nope", "invalid_export_format"),
        ({"format": "other", "tables": {}}, "invalid_export_format"),
        ({"format": "harborlog-export"}, "invalid_export_format"),
        ({"format": "harborlog-export", "tables": {"customers": "x"}}, "invalid_export_format"),
        ({"format": "harborlog-export", "tables": {"customers": ["x"]}}, "invalid_export_row"),
    ]:
        with pytest.raises(ValidationError) as exc:
            import_data(connect(":memory:"), ACTOR, payload)
        assert exc.value.code == code


def test_list_audit_rejects_non_positive_limit() -> None:
    conn = connect(":memory:")
    with pytest.raises(ValidationError) as exc:
        list_audit(conn, limit=0)
    assert exc.value.code == "not_positive"


def test_store_guards_reject_unknown_tables() -> None:
    conn = connect(":memory:")
    for call in [
        lambda: require_unique(conn, "customers", "code", "X", "dup"),
        lambda: set_status(conn, ACTOR, "customers", 1, "active"),
        lambda: mark_invoiced(conn, ACTOR, "customers", 1, 1),
    ]:
        with pytest.raises(EnvironmentProblem) as exc:
            call()
        assert exc.value.code == "unknown_table"


def test_as_int_rejects_non_integers() -> None:
    assert as_int(7) == 7
    for value in [True, "7", 7.0, None]:
        with pytest.raises(EnvironmentProblem) as exc:
            as_int(value)
        assert exc.value.code == "corrupt_row"


def test_migrate_rejects_gap_and_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import harborlog.store as store

    monkeypatch.setattr(store, "MIGRATIONS", ((2, "CREATE TABLE x (id INTEGER);"),))
    with pytest.raises(EnvironmentProblem) as exc:
        migrate(connect(":memory:", read_only=False))
    assert exc.value.code == "migration_gap"

    monkeypatch.setattr(store, "MIGRATIONS", ((1, "CREATE TABLE x (id INTEGER"),))
    raw = sqlite3.connect(":memory:", isolation_level=None)
    with pytest.raises(EnvironmentProblem) as exc:
        migrate(raw)
    assert exc.value.code == "migration_incomplete"
    # The failed migration rolled back: no version was recorded.
    rows = raw.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    assert rows == 0


def test_backup_integrity_failure_deletes_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import harborlog.transfer as transfer

    monkeypatch.setattr(transfer, "integrity_ok", lambda conn: False)
    dest = tmp_path / "backup.db"
    with pytest.raises(EnvironmentProblem) as exc:
        backup_database(connect(":memory:"), dest)
    assert exc.value.code == "backup_corrupt"
    assert not dest.exists()


def test_restore_write_failure_deletes_partial_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import harborlog.transfer as transfer

    source = tmp_path / "marina.db"
    connect(source).close()
    real_connect = transfer.connect

    class FailingBackup:
        def __init__(self, conn: sqlite3.Connection) -> None:
            self._conn = conn

        def backup(self, target: sqlite3.Connection) -> None:
            raise sqlite3.OperationalError("disk full")

        def execute(self, *args: object) -> object:
            return self._conn.execute(*args)  # type: ignore[arg-type]

        def close(self) -> None:
            self._conn.close()

    monkeypatch.setattr(
        transfer,
        "connect",
        lambda path, read_only=False: FailingBackup(real_connect(path, read_only=read_only)),
    )
    dest = tmp_path / "restored.db"
    with pytest.raises(EnvironmentProblem) as exc:
        restore_database(source, dest)
    assert exc.value.code == "restore_failed"
    assert not dest.exists()


def test_connect_directory_path_is_typed(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem) as exc:
        connect(tmp_path)
    assert exc.value.code == "db_unusable"
