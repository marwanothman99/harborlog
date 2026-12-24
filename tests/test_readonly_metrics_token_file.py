"""Read-only policy tables, Prometheus metrics, token file."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pytest

from harborlog.cli import build_parser, main
from harborlog.cli_readonly import (
    READ_ONLY_ACTIONS,
    READ_ONLY_COMMANDS,
    REPORT_COMMANDS,
    STATUS_READ_COMMANDS,
    is_read_only,
)
from harborlog.metrics import prometheus


def _leaves() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()

    def walk(parser: argparse.ArgumentParser, prefix: tuple[str, ...]) -> None:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if not subs:
            if prefix:
                found.add((prefix[0], prefix[1] if len(prefix) > 1 else ""))
            return
        for name, sub in subs[0].choices.items():
            walk(sub, (*prefix, name))

    walk(build_parser(), ())
    return found


def test_readonly_tables_have_no_stale_entries() -> None:
    leaves = _leaves()
    commands = {command for command, _ in leaves}
    actions = {action for _, action in leaves}
    assert commands >= READ_ONLY_COMMANDS
    assert commands >= REPORT_COMMANDS
    assert commands >= STATUS_READ_COMMANDS
    assert actions >= READ_ONLY_ACTIONS
    # Every report command really has a report leaf to classify.
    assert all((command, "report") in leaves for command in REPORT_COMMANDS)
    assert all((command, "status") in leaves for command in STATUS_READ_COMMANDS)


def test_readonly_collision_cases() -> None:
    assert is_read_only("fuel", "status")
    assert is_read_only("bandy", "report")
    assert is_read_only("customer", "list")
    assert is_read_only("metrics", "")
    assert not is_read_only("locker", "status")
    assert not is_read_only("customer", "add")
    assert not is_read_only("no-such-command", "add")


def test_prometheus_rendering() -> None:
    out = prometheus({"customers": 2, "open_invoices": 1})
    assert out.splitlines() == [
        "# TYPE harborlog_customers gauge",
        "harborlog_customers 2",
        "# TYPE harborlog_open_invoices gauge",
        "harborlog_open_invoices 1",
    ]


def _init(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    return db


def test_metrics_prometheus_via_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = _init(tmp_path, capsys)
    assert main(["--db", str(db), "metrics", "--format", "prometheus"]) == 0
    out = capsys.readouterr().out
    assert "harborlog_customers 0" in out
    assert "# TYPE harborlog_database_bytes gauge" in out
    assert main(["--db", str(db), "--json", "metrics", "--format", "prometheus"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "invalid_metrics_format"


@pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")
def test_actor_token_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MOORWISE_ACTOR_TOKEN", raising=False)
    db = _init(tmp_path, capsys)
    token_file = tmp_path / "token"
    token_file.write_text("correct horse battery\n", encoding="utf-8")
    os.chmod(token_file, 0o600)
    base = ["--db", str(db), "--actor-token-file", str(token_file)]
    assert main([*base, "health"]) == 0
    capsys.readouterr()
    # The token is never accepted on argv: the old flag is an
    # unknown-argument exit 2. Loose permissions and a missing file
    # are typed exit-2 errors that never echo the token.
    with pytest.raises(SystemExit) as exit_info:
        main([*base, "--actor-token", "x", "health"])
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    os.chmod(token_file, 0o644)
    assert main([*base, "health"]) == 2
    err = capsys.readouterr().err
    assert "actor_token_file_permissions" in err
    assert "correct horse" not in err
    missing = ["--db", str(db), "--actor-token-file", str(tmp_path / "nope")]
    assert main([*missing, "health"]) == 2
    assert "actor_token_file_unusable" in capsys.readouterr().err
