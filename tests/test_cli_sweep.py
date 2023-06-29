"""Exercise every leaf command once through the real entry point."""

import json
from pathlib import Path

import pytest

from moorwise.cli import main


def test_every_leaf_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "marina.db"

    def run(*argv: str) -> tuple[int, str]:
        code = main(["--db", str(db), "--json", *argv])
        out = capsys.readouterr().out
        return code, out

    steps: list[tuple[tuple[str, ...], int]] = [
        (("init",), 0),
        (("doctor",), 0),
        (("customer", "add", "--name", "Ada", "--email", "ada@example.com"), 0),
        (("customer", "list"), 0),
        (("customer", "show", "1"), 0),
        (("customer", "status", "1", "suspended"), 0),
        (("customer", "status", "1", "active"), 0),
        (
            (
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
            ),
            0,
        ),
        (("berth", "list"), 0),
        (("berth", "show", "1"), 0),
        (("berth", "status", "1", "maintenance"), 0),
        (("berth", "status", "1", "available"), 0),
        (
            (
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
            ),
            0,
        ),
        (("vessel", "list"), 0),
        (("vessel", "show", "1"), 0),
        (
            (
                "reservation",
                "book",
                "--vessel-id",
                "1",
                "--berth-id",
                "1",
                "--start",
                "2027-01-10",
                "--end",
                "2027-01-12",
            ),
            0,
        ),
        (("reservation", "list"), 0),
        (("reservation", "show", "1"), 0),
        (("reservation", "check-in", "1"), 0),
        (("reservation", "check-out", "1"), 0),
        (
            (
                "reservation",
                "book",
                "--vessel-id",
                "1",
                "--berth-id",
                "1",
                "--start",
                "2027-02-01",
                "--end",
                "2027-02-03",
            ),
            0,
        ),
        (("reservation", "cancel", "2"), 0),
        (
            (
                "reservation",
                "book",
                "--vessel-id",
                "1",
                "--berth-id",
                "1",
                "--start",
                "2027-03-01",
                "--end",
                "2027-03-03",
            ),
            0,
        ),
        (("reservation", "no-show", "3"), 0),
        (
            (
                "contract",
                "create",
                "--vessel-id",
                "1",
                "--berth-id",
                "1",
                "--start",
                "2027-04-01",
                "--end",
                "2027-10-01",
                "--monthly-cents",
                "60000",
                "--deposit-cents",
                "60000",
            ),
            0,
        ),
        (("contract", "list"), 0),
        (("contract", "show", "1"), 0),
        (("contract", "activate", "1"), 0),
        (("contract", "end", "1"), 0),
        (
            (
                "contract",
                "create",
                "--vessel-id",
                "1",
                "--berth-id",
                "1",
                "--start",
                "2028-01-01",
                "--end",
                "2028-06-01",
                "--monthly-cents",
                "60000",
            ),
            0,
        ),
        (("contract", "terminate", "2"), 0),
        (
            (
                "invoice",
                "create",
                "--customer-id",
                "1",
                "--due",
                "2027-02-01",
                "--line",
                "Berthing:2:4500",
            ),
            0,
        ),
        (("invoice", "list"), 0),
        (("invoice", "show", "1"), 0),
        (("invoice", "issue", "1", "--date", "2027-01-12"), 0),
        (
            (
                "invoice",
                "pay",
                "1",
                "--amount-cents",
                "9000",
                "--method",
                "card",
                "--date",
                "2027-01-15",
            ),
            0,
        ),
        (
            (
                "invoice",
                "create",
                "--customer-id",
                "1",
                "--due",
                "2027-03-01",
                "--line",
                "Mistake:1:100",
            ),
            0,
        ),
        (("invoice", "void", "2", "--reason", "raised in error"), 0),
        (
            (
                "meter",
                "record",
                "--berth-id",
                "1",
                "--utility",
                "electricity",
                "--reading",
                "1000",
                "--date",
                "2027-01-01",
            ),
            0,
        ),
        (("work", "create", "--title", "Replace cleat", "--berth-id", "1"), 0),
        (("work", "queue"), 0),
        (("work", "show", "1"), 0),
        (("work", "start", "1"), 0),
        (("work", "block", "1"), 0),
        (("work", "reopen", "1"), 0),
        (("work", "done", "1", "--actual-cents", "5000"), 0),
        (("work", "create", "--title", "Paint", "--berth-id", "1"), 0),
        (("work", "cancel", "2"), 0),
        (
            (
                "waitlist",
                "join",
                "--vessel-id",
                "1",
                "--start",
                "2027-05-01",
                "--end",
                "2027-05-08",
                "--power",
            ),
            0,
        ),
        (("waitlist", "matches", "1"), 0),
        (("report", "occupancy", "--start", "2027-01-01", "--end", "2027-02-01"), 0),
        (("report", "arrears"), 0),
        (("report", "revenue"), 0),
        (("audit", "list"), 0),
    ]
    for argv, expected in steps:
        code, out = run(*argv)
        assert code == expected, f"{argv} -> {code}: {out}"
        json.loads(out)  # every payload is valid JSON

    export_file = tmp_path / "export.json"
    assert run("export", "--out", str(export_file))[0] == 0
    assert run("export")[0] == 0
    backup_file = tmp_path / "backup.db"
    assert run("backup", str(backup_file))[0] == 0
    assert run("restore", str(backup_file), str(tmp_path / "restored.db"))[0] == 0
