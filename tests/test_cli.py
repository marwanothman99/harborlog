import json
import sys
from pathlib import Path

import pytest

from harborlog.cli import main


def run(db: Path, *argv: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(["--db", str(db), *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_end_to_end_marina_day(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    code, out, _ = run(db, "init", capsys=capsys)
    assert code == 0 and "integrity: ok" in out

    code, out, _ = run(
        db,
        "--json",
        "customer",
        "add",
        "--name",
        "Ada Lovelace",
        "--email",
        "ada@example.com",
        capsys=capsys,
    )
    assert code == 0
    assert json.loads(out)["id"] == 1

    code, _, _ = run(
        db,
        "berth",
        "add",
        "--code",
        "A1",
        "--pontoon",
        "A",
        "--length-cm",
        "1200",
        "--beam-cm",
        "450",
        "--draft-cm",
        "250",
        "--nightly-cents",
        "4500",
        "--power",
        "--water",
        capsys=capsys,
    )
    assert code == 0
    code, _, _ = run(
        db,
        "vessel",
        "add",
        "--customer-id",
        "1",
        "--name",
        "Analytical",
        "--registration",
        "REG-1",
        "--length-cm",
        "1000",
        "--beam-cm",
        "350",
        "--draft-cm",
        "180",
        capsys=capsys,
    )
    assert code == 0

    code, out, _ = run(
        db,
        "--json",
        "reservation",
        "book",
        "--vessel-id",
        "1",
        "--berth-id",
        "1",
        "--start",
        "2027-01-10",
        "--end",
        "2027-01-17",
        capsys=capsys,
    )
    assert code == 0
    assert json.loads(out)["quoted_cents"] == 29925

    # Overlapping booking: negative answer, exit 1, typed code on stderr.
    code, _, err = run(
        db,
        "reservation",
        "book",
        "--vessel-id",
        "1",
        "--berth-id",
        "1",
        "--start",
        "2027-01-15",
        "--end",
        "2027-01-20",
        capsys=capsys,
    )
    assert code == 1
    assert "berth_occupied" in err

    code, out, _ = run(
        db,
        "--json",
        "report",
        "occupancy",
        "--start",
        "2027-01-01",
        "--end",
        "2027-02-01",
        capsys=capsys,
    )
    assert code == 0
    assert json.loads(out)["occupancy_basis_points"] == 2258  # 7 of 31 nights

    code, out, _ = run(
        db,
        "--json",
        "invoice",
        "create",
        "--customer-id",
        "1",
        "--due",
        "2027-02-01",
        "--line",
        "Berthing:1:29925",
        capsys=capsys,
    )
    assert code == 0 and json.loads(out)["total_cents"] == 29925
    assert run(db, "invoice", "issue", "1", "--date", "2027-01-17", capsys=capsys)[0] == 0
    code, out, _ = run(
        db,
        "--json",
        "invoice",
        "pay",
        "1",
        "--amount-cents",
        "29925",
        "--method",
        "card",
        "--date",
        "2027-01-20",
        capsys=capsys,
    )
    assert code == 0 and json.loads(out)["status"] == "paid"

    code, out, _ = run(db, "--json", "audit", "list", "--limit", "50", capsys=capsys)
    actions = [row["action"] for row in json.loads(out)]
    assert "book" in actions and "payment" in actions


def test_exit_code_contract(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    run(db, "init", capsys=capsys)
    # Not found -> 1
    code, _, err = run(db, "customer", "show", "99", capsys=capsys)
    assert code == 1 and "customer_not_found" in err
    # Validation -> 2
    code, _, err = run(db, "customer", "add", "--name", "X", "--email", "nope", capsys=capsys)
    assert code == 2 and "invalid_email" in err
    # JSON errors go to stderr as JSON.
    code, out, err = run(db, "--json", "customer", "show", "99", capsys=capsys)
    assert code == 1 and out == ""
    assert json.loads(err)["error"] == "customer_not_found"


def test_readme_quick_start_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Every command in the README quick start, verbatim, against a fresh db."""
    db = tmp_path / "marina.db"
    commands = [
        ["init"],
        ["customer", "add", "--name", "Ada Lovelace", "--email", "ada@example.com"],
        [
            "berth",
            "add",
            "--code",
            "A1",
            "--pontoon",
            "A",
            "--length-cm",
            "1200",
            "--beam-cm",
            "450",
            "--draft-cm",
            "250",
            "--nightly-cents",
            "4500",
        ],
        [
            "vessel",
            "add",
            "--customer-id",
            "1",
            "--name",
            "Analytical",
            "--registration",
            "REG-1",
            "--length-cm",
            "1000",
            "--beam-cm",
            "350",
            "--draft-cm",
            "180",
        ],
        [
            "reservation",
            "book",
            "--vessel-id",
            "1",
            "--berth-id",
            "1",
            "--start",
            "2027-01-10",
            "--end",
            "2027-01-17",
        ],
        ["report", "occupancy", "--start", "2027-01-01", "--end", "2027-02-01"],
    ]
    for argv in commands:
        code, _, err = run(db, *argv, capsys=capsys)
        assert code == 0, f"{argv} failed: {err}"


def test_export_import_via_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"
    run(db, "init", capsys=capsys)
    run(db, "customer", "add", "--name", "Ada", "--email", "ada@example.com", capsys=capsys)
    export_file = tmp_path / "export.json"
    code, _, _ = run(db, "export", "--out", str(export_file), capsys=capsys)
    assert code == 0 and export_file.exists()
    fresh = tmp_path / "fresh.db"
    run(fresh, "init", capsys=capsys)
    code, out, _ = run(fresh, "--json", "import", str(export_file), capsys=capsys)
    assert code == 0
    assert json.loads(out)["imported"]["customers"] == 1


def test_verbose_logging_goes_to_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    db = tmp_path / "marina.db"
    with caplog.at_level(logging.INFO, logger="harborlog.cli"):
        code = main(["--db", str(db), "--verbose", "init"])
    capsys.readouterr()
    assert code == 0
    assert any("command=init" in record.message for record in caplog.records)


def test_import_integrity_failure_is_typed_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    run(db, "init", capsys=capsys)
    run(db, "customer", "add", "--name", "Ada", "--email", "ada@example.com", capsys=capsys)
    export_file = tmp_path / "export.json"
    run(db, "export", "--out", str(export_file), capsys=capsys)
    payload = json.loads(export_file.read_text(encoding="utf-8"))
    payload["tables"]["vessels"] = [
        {
            "id": 1,
            "customer_id": 999,
            "name": "Ghost",
            "registration": "REG-X",
            "vessel_type": "sail",
            "length_cm": 500,
            "beam_cm": 200,
            "draft_cm": 100,
            "insurance_expiry": None,
            "status": "active",
            "created_at": "2026-12-22T00:00:00Z",
        }
    ]
    bad_file = tmp_path / "bad.json"
    bad_file.write_text(json.dumps(payload), encoding="utf-8")
    fresh = tmp_path / "fresh.db"
    run(fresh, "init", capsys=capsys)
    code, out, err = run(fresh, "--json", "import", str(bad_file), capsys=capsys)
    assert code == 2
    assert out == ""
    error = json.loads(err)
    assert error["error"] == "invalid_export_row"
    assert error["message"].startswith("vessels row 0:")
    assert "Traceback" not in err


@pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")
def test_export_file_is_0600_and_import_size_bounded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import stat

    db = tmp_path / "marina.db"
    run(db, "init", capsys=capsys)
    export_file = tmp_path / "export.json"
    code, _, _ = run(db, "export", "--out", str(export_file), capsys=capsys)
    assert code == 0
    assert stat.S_IMODE(export_file.stat().st_mode) == 0o600

    huge = tmp_path / "huge.json"
    with huge.open("wb") as handle:
        handle.truncate(64 * 1024 * 1024 + 1)
    code, _, err = run(db, "import", str(huge), capsys=capsys)
    assert code == 2
    assert "import_too_large" in err


def test_tax_and_recurrence_flags_reach_the_domain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    run(db, "init", capsys=capsys)
    run(db, "customer", "add", "--name", "Ada", "--email", "ada@example.com", capsys=capsys)
    run(
        db,
        "berth",
        "add",
        "--code",
        "A1",
        "--pontoon",
        "A",
        "--length-cm",
        "1200",
        "--beam-cm",
        "450",
        "--draft-cm",
        "250",
        "--nightly-cents",
        "4500",
        capsys=capsys,
    )
    code, out, _ = run(
        db,
        "--json",
        "invoice",
        "create",
        "--customer-id",
        "1",
        "--due",
        "2027-02-01",
        "--line",
        "Berthing:1:10000",
        "--tax-basis-points",
        "2000",
        capsys=capsys,
    )
    assert code == 0
    assert json.loads(out)["total_cents"] == 12000
    code, out, _ = run(
        db,
        "--json",
        "work",
        "create",
        "--title",
        "Inspect pontoon",
        "--berth-id",
        "1",
        "--recurrence-days",
        "30",
        capsys=capsys,
    )
    assert code == 0
    assert json.loads(out)["recurrence_days"] == 30
