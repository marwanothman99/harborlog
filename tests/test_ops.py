"""Ops surface: structured logging and the read-only health probe."""

import json
import sqlite3
from pathlib import Path

import pytest

from moorwise.cli import main
from moorwise.schema import MIGRATIONS


def test_health_healthy_after_init(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "health"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "healthy"
    assert payload["database"] == "reachable"
    assert payload["schema_version"] == len(MIGRATIONS)
    assert payload["expected_schema_version"] == len(MIGRATIONS)
    assert payload["integrity"] == "ok"
    assert payload["tables"] > 0


def test_health_missing_database_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "missing.db"
    assert main(["--db", str(db), "--json", "health"]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"] == "db_not_found"
    # The probe is read-only: it must not create the file it checks.
    assert not db.exists()


def test_health_uninitialised_database_is_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    assert main(["--db", str(db), "--json", "health"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "unhealthy"
    assert payload["schema_version"] == 0
    assert payload["expected_schema_version"] == len(MIGRATIONS)
    # Still read-only: no migrations were applied by the probe.
    conn = sqlite3.connect(db)
    tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    conn.close()
    assert tables == 0


def test_health_schema_behind_is_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM schema_migrations WHERE version = ?", (len(MIGRATIONS),))
    conn.commit()
    conn.close()
    assert main(["--db", str(db), "--json", "health"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "unhealthy"
    assert payload["schema_version"] == len(MIGRATIONS) - 1


def test_json_log_format_one_object_per_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    code = main(["--db", str(db), "--verbose", "--log-format", "json", "init"])
    captured = capsys.readouterr()
    assert code == 0
    lines = [line for line in captured.err.splitlines() if line.strip()]
    assert lines, "expected at least one log line on stderr"
    for line in lines:
        record = json.loads(line)
        assert record["level"] == "info"
        assert record["event"] == "command_outcome"
        assert record["command"] == "init"
        assert record["outcome"] == "ok"
        assert "timestamp" in record


def test_json_log_format_records_error_outcome(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "missing.db"
    code = main(["--db", str(db), "--verbose", "--log-format", "json", "health"])
    captured = capsys.readouterr()
    assert code == 2
    records = [json.loads(line) for line in captured.err.splitlines() if line.startswith("{")]
    assert records[-1]["command"] == "health"
    assert records[-1]["outcome"] == "db_not_found"


def test_text_log_format_is_default(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    code = main(["--db", str(db), "--verbose", "init"])
    captured = capsys.readouterr()
    assert code == 0
    assert "command=init" in captured.err
    assert "outcome=ok" in captured.err
    # Text lines are not JSON.
    assert not captured.err.lstrip().startswith("{")


def test_no_log_lines_without_verbose(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "--log-format", "json", "init"]) == 0
    assert capsys.readouterr().err == ""
