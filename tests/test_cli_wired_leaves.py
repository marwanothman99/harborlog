"""CLI leaves wired to previously test-only domain functions."""

import json
from pathlib import Path

import pytest

from harborlog.cli import main


def run(db: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, object, str]:
    code = main(["--db", str(db), "--json", *argv])
    captured = capsys.readouterr()
    return code, json.loads(captured.out) if captured.out else None, captured.err


@pytest.fixture()
def db(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    path = tmp_path / "marina.db"
    assert run(path, capsys, "init")[0] == 0
    code, _, _ = run(
        path, capsys, "customer", "add", "--name", "Ada Lovelace", "--email", "ada@example.com"
    )
    assert code == 0
    return path


def test_fleet_status_leaves(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fleets = [
        ("bike", ("--code", "B1", "--kind", "city", "--hourly-cents", "500")),
        ("kayak", ("--code", "K1", "--seats", "2", "--hourly-cents", "1500")),
        ("paddleboard", ("--code", "P1", "--hourly-cents", "1500")),
        ("dinghy", ("--code", "D1", "--seats", "4", "--daily-cents", "2500")),
        ("jetski", ("--code", "J1", "--hourly-cents", "6000", "--fuel-percent", "80")),
    ]
    for command, add_args in fleets:
        assert run(db, capsys, command, "add", *add_args)[0] == 0
        code, payload, _ = run(db, capsys, command, "status", "1", "maintenance")
        assert code == 0 and isinstance(payload, dict) and payload["status"] == "maintenance"
        code, payload, _ = run(db, capsys, command, "status", "1", "available")
        assert code == 0 and isinstance(payload, dict) and payload["status"] == "available"
        code, _, err = run(db, capsys, command, "status", "99", "maintenance")
        assert code == 1 and "not_found" in err


def test_jetski_refuel_leaf(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        db,
        capsys,
        "jetski",
        "add",
        "--code",
        "J1",
        "--hourly-cents",
        "6000",
        "--fuel-percent",
        "80",
    )
    code, payload, _ = run(db, capsys, "jetski", "refuel", "1", "--fuel-percent", "95")
    assert code == 0 and isinstance(payload, dict) and payload["fuel_percent"] == 95
    code, _, err = run(db, capsys, "jetski", "refuel", "1", "--fuel-percent", "50")
    assert code == 2 and "fuel_level_decrease" in err


def test_dinghy_cancel_hire_leaf(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, capsys, "dinghy", "add", "--code", "D1", "--seats", "4", "--daily-cents", "2500")
    run(
        db,
        capsys,
        "dinghy",
        "book",
        "--dinghy",
        "1",
        "--customer",
        "1",
        "--starts",
        "2027-03-01",
        "--ends",
        "2027-03-04",
    )
    code, payload, _ = run(db, capsys, "dinghy", "cancel-hire", "1")
    assert code == 0 and isinstance(payload, dict) and payload["status"] == "cancelled"
    code, _, _ = run(db, capsys, "dinghy", "cancel-hire", "1")
    assert code == 1


def test_boat_show_cancel_stand_leaf(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        db,
        capsys,
        "boat-show",
        "create",
        "--name",
        "Harbour Boat Show",
        "--starts",
        "2027-06-10",
        "--ends",
        "2027-06-12",
    )
    run(
        db,
        capsys,
        "boat-show",
        "reserve",
        "--show",
        "1",
        "--exhibitor",
        "Acme Marine",
        "--stand",
        "A1",
        "--area-m2",
        "25",
        "--price-cents",
        "100000",
        "--customer",
        "1",
    )
    code, payload, _ = run(db, capsys, "boat-show", "cancel-stand", "1")
    assert code == 0 and isinstance(payload, dict) and payload["status"] == "cancelled"


def test_fishing_revoke_and_expire_leaves(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        db,
        capsys,
        "fishing",
        "issue",
        "--customer",
        "1",
        "--type",
        "week",
        "--starts",
        "2027-03-01",
    )
    code, payload, _ = run(db, capsys, "fishing", "expire", "--date", "2027-03-08")
    assert code == 0 and isinstance(payload, list) and payload[0]["status"] == "expired"
    run(
        db, capsys, "fishing", "issue", "--customer", "1", "--type", "day", "--starts", "2027-04-01"
    )
    code, payload, _ = run(db, capsys, "fishing", "revoke", "2")
    assert code == 0 and isinstance(payload, dict) and payload["status"] == "revoked"


def test_wifi_expire_leaf(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        db,
        capsys,
        "wifi",
        "plan-add",
        "--code",
        "WEEK",
        "--days",
        "7",
        "--price-cents",
        "2500",
        "--data-mb",
        "10000",
    )
    run(db, capsys, "wifi", "issue", "--plan", "1", "--date", "2027-03-01", "--customer", "1")
    code, payload, _ = run(db, capsys, "wifi", "expire", "--date", "2027-03-08")
    assert code == 0 and isinstance(payload, list) and payload[0]["status"] == "expired"
    code, payload, _ = run(db, capsys, "wifi", "expire", "--date", "2027-03-08")
    assert code == 0 and payload == []


def test_ferry_complete_and_cancel_leaves(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        db,
        capsys,
        "ferry",
        "route-add",
        "--code",
        "F1",
        "--origin",
        "Marina",
        "--destination",
        "Island",
        "--capacity",
        "20",
        "--fare-cents",
        "1200",
    )
    run(db, capsys, "ferry", "schedule-trip", "--route", "1", "--departs", "2027-03-02T09:00")
    run(db, capsys, "ferry", "schedule-trip", "--route", "1", "--departs", "2027-03-02T11:00")
    code, payload, _ = run(db, capsys, "ferry", "cancel", "2")
    assert code == 0 and isinstance(payload, dict) and payload["status"] == "cancelled"
    code, _, _ = run(db, capsys, "ferry", "complete", "1")
    assert code == 1  # not departed yet
    run(db, capsys, "ferry", "depart", "1")
    code, payload, _ = run(db, capsys, "ferry", "complete", "1")
    assert code == 0 and isinstance(payload, dict) and payload["status"] == "completed"
