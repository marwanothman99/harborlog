"""Ops surface: structured logging and the read-only health probe."""

import json
import sqlite3
import sys
from pathlib import Path

import pytest

from harborlog.cli import main
from harborlog.schema import MIGRATIONS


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


def _seeded_db(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    assert (
        main(
            [
                "--db",
                str(db),
                "customer",
                "add",
                "--name",
                "Ada",
                "--email",
                "ada@example.com",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                str(db),
                "invoice",
                "create",
                "--customer-id",
                "1",
                "--due",
                "2027-02-01",
                "--line",
                "berthing:2:5000",
            ]
        )
        == 0
    )
    assert main(["--db", str(db), "invoice", "issue", "1", "--date", "2027-01-15"]) == 0
    assert (
        main(
            [
                "--db",
                str(db),
                "invoice",
                "pay",
                "1",
                "--amount-cents",
                "4000",
                "--method",
                "card",
                "--date",
                "2027-01-20",
            ]
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_metrics_snapshot_counts_and_open_balance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = _seeded_db(tmp_path, capsys)
    assert main(["--db", str(db), "--json", "metrics"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["customers"] == 1
    assert payload["active_customers"] == 1
    assert payload["vessels"] == 0
    assert payload["berths"] == 0
    assert payload["invoices"] == 1
    assert payload["open_invoices"] == 1
    # 2 x 5000 issued, 4000 paid: 6000 still owed.
    assert payload["open_invoice_balance_cents"] == 6000
    assert payload["payments"] == 1
    assert payload["payments_cents"] == 4000
    assert payload["work_orders"] == 0
    assert payload["open_work_orders"] == 0
    assert payload["audit_events"] > 0
    assert payload["schema_version"] == len(MIGRATIONS)
    assert payload["expected_schema_version"] == len(MIGRATIONS)
    assert payload["tables"] > 0
    assert payload["database_bytes"] > 0
    assert payload["database_bytes"] % 512 == 0


def test_metrics_text_rendering(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = _seeded_db(tmp_path, capsys)
    assert main(["--db", str(db), "metrics"]) == 0
    out = capsys.readouterr().out
    assert "customers: 1" in out
    assert "open_invoice_balance_cents: 6000" in out
    assert "database_bytes:" in out


def test_metrics_missing_database_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "missing.db"
    assert main(["--db", str(db), "--json", "metrics"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "db_not_found"
    assert not db.exists()


def test_metrics_uninitialised_database_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    assert main(["--db", str(db), "--json", "metrics"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "db_not_initialised"
    # Read-only: still no tables afterwards.
    conn = sqlite3.connect(db)
    tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    conn.close()
    assert tables == 0


def test_error_log_appends_one_json_line_per_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    log = tmp_path / "errors.jsonl"
    assert main(["--db", str(db), "--error-log", str(log), "init"]) == 0
    capsys.readouterr()
    assert not log.exists()  # successes write nothing
    assert main(["--db", str(db), "--error-log", str(log), "customer", "show", "99"]) == 1
    assert main(["--db", str(db), "--error-log", str(log), "customer", "show", "98"]) == 1
    capsys.readouterr()
    lines = log.read_text().splitlines()
    assert len(lines) == 2
    record = json.loads(lines[0])
    assert record["level"] == "error"
    assert record["event"] == "command_failed"
    assert record["code"] == "customer_not_found"
    assert record["command"] == "customer"
    assert record["action"] == "show"
    assert record["exit_status"] == 1
    assert "timestamp" in record and "message" in record
    if sys.platform != "win32":
        assert log.stat().st_mode & 0o777 == 0o600


def test_error_log_never_contains_actor_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "marina.db"
    log = tmp_path / "errors.jsonl"
    marker = "s3cr3t-token-value-123456"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", marker)
    code = main(
        [
            "--db",
            str(db),
            "--error-log",
            str(log),
            "customer",
            "show",
            "99",
        ]
    )
    assert code == 1
    capsys.readouterr()
    assert marker not in log.read_text()


def test_error_log_scrubs_token_from_message() -> None:
    import argparse

    from harborlog.cli import _append_error_log

    marker = "s3cr3t-token-value-123456"
    args = argparse.Namespace(command="actor", action="set-token", actor_token=marker)
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "errors.jsonl"
        _append_error_log(
            str(log),
            args,
            code="invalid_token",
            message=f"token {marker} rejected",
            exit_status=2,
        )
        text = log.read_text()
    assert marker not in text
    assert "[redacted]" in json.loads(text)["message"]


def test_error_log_unwritable_warns_but_keeps_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    log = tmp_path / "no-such-dir" / "errors.jsonl"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    code = main(["--db", str(db), "--error-log", str(log), "customer", "show", "99"])
    captured = capsys.readouterr()
    assert code == 1
    assert "warning: cannot write error log" in captured.err
    assert not log.exists()


def test_error_log_records_unhealthy_health(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    log = tmp_path / "errors.jsonl"
    assert main(["--db", str(db), "--error-log", str(log), "health"]) == 1
    capsys.readouterr()
    record = json.loads(log.read_text().splitlines()[0])
    assert record["code"] == "unhealthy"
    assert record["command"] == "health"
    assert record["exit_status"] == 1
