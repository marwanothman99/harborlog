import json
import sqlite3
from pathlib import Path

import pytest

from harborlog.actors import get_actor, register_actor, set_actor_token
from harborlog.bookings import book_reservation
from harborlog.courtesy import book_car, create_car, list_cars
from harborlog.errors import EnvironmentProblem, ValidationError
from harborlog.registry import list_customers
from harborlog.store import connect
from harborlog.transfer import (
    backup_database,
    export_data,
    export_json,
    import_data,
    import_json,
    list_audit,
    restore_database,
)
from tests.conftest import ACTOR


def test_export_import_round_trip(seeded: sqlite3.Connection) -> None:
    book_reservation(seeded, ACTOR, vessel_id=1, berth_id=1, start="2027-01-10", end="2027-01-17")
    payload = export_json(seeded)
    fresh = connect(":memory:")
    counts = import_json(fresh, ACTOR, payload)
    assert counts["customers"] == 1
    assert counts["reservations"] == 1
    assert list_customers(fresh)[0]["email"] == "ada@example.com"
    # The import itself is audited in the new database.
    actions = [row["action"] for row in list_audit(fresh)]
    assert "import" in actions


def test_import_refuses_nonempty_target(seeded: sqlite3.Connection) -> None:
    payload = export_data(seeded)
    with pytest.raises(ValidationError) as exc:
        import_data(seeded, ACTOR, payload)
    assert exc.value.code == "import_target_not_empty"


def test_import_rejects_unknown_table_and_bad_rows(
    seeded: sqlite3.Connection,
) -> None:
    payload = export_data(seeded)
    tables = payload["tables"]
    assert isinstance(tables, dict)
    tables["secrets"] = []
    with pytest.raises(ValidationError) as exc:
        import_data(connect(":memory:"), ACTOR, payload)
    assert exc.value.code == "unknown_export_table"

    payload = export_data(seeded)
    tables = payload["tables"]
    assert isinstance(tables, dict)
    tables["customers"][0]["nickname"] = "ada"
    with pytest.raises(ValidationError) as exc:
        import_data(connect(":memory:"), ACTOR, payload)
    assert exc.value.code == "invalid_export_row"


def test_import_rolls_back_whole_file_on_bad_row(
    seeded: sqlite3.Connection,
) -> None:
    payload = json.loads(export_json(seeded))
    payload["tables"]["vessels"][0]["customer_id"] = 999
    fresh = connect(":memory:")
    with pytest.raises(ValidationError) as exc:
        import_data(fresh, ACTOR, payload)
    # The failure names the exact table and row, not a bare FK error.
    assert exc.value.code == "invalid_export_row"
    assert exc.value.message.startswith("vessels row 0:")
    assert "FOREIGN KEY" in exc.value.message
    assert fresh.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_backup_and_restore(tmp_path: Path) -> None:
    source = tmp_path / "marina.db"
    conn = connect(source)
    from harborlog.registry import create_customer

    create_customer(conn, ACTOR, name="Ada", email="ada@example.com")
    backup = tmp_path / "backup.db"
    result = backup_database(conn, backup)
    assert result["integrity"] == "ok"
    conn.close()
    with pytest.raises(EnvironmentProblem):
        backup_database(connect(source), backup)
    restored = tmp_path / "restored.db"
    restore_database(backup, restored)
    check = connect(restored)
    assert list_customers(check)[0]["name"] == "Ada"
    with pytest.raises(EnvironmentProblem):
        restore_database(backup, restored)


def test_pre_expiry_export_imports_as_non_expiring(seeded: sqlite3.Connection) -> None:
    register_actor(seeded, ACTOR, name="oliver", role="operator")
    set_actor_token(seeded, ACTOR, "oliver", "correct horse battery", expires_on="2999-01-01")
    payload = export_data(seeded)
    # An export from before migration 89 has no expiry column; the
    # token imports as non-expiring instead of failing the import.
    for row in payload["tables"]["actors"]:
        del row["token_expires_on"]
    fresh = connect(":memory:")
    import_data(fresh, ACTOR, payload)
    actor = get_actor(fresh, "oliver")
    assert actor["token_set"] is True
    assert actor["token_expires_on"] is None


def test_import_refuses_text_in_integer_column(seeded: sqlite3.Connection) -> None:
    from harborlog.store import connect
    from harborlog.transfer import export_data, import_data

    payload = export_data(seeded)
    payload["tables"]["berths"][0]["length_cm"] = "wide"
    fresh = connect(":memory:")
    with pytest.raises(ValidationError) as exc:
        import_data(fresh, ACTOR, payload)
    assert exc.value.code == "invalid_export_row"
    assert "length_cm" in exc.value.message


def test_export_import_carries_courtesy_cars(seeded: sqlite3.Connection) -> None:
    # Regression: courtesy tables were missing from the export list,
    # so an export/import round trip silently dropped them.
    create_car(seeded, ACTOR, code="CAR1", plate="ab-123 c", seats=5, hourly_cents=1200)
    book_car(
        seeded,
        ACTOR,
        car_id=1,
        customer_id=1,
        starts_at="2027-03-01T09:00",
        ends_at="2027-03-01T12:30",
        licence="dl-123 45",
        licence_expires_on="2028-01-01",
    )
    fresh = connect(":memory:")
    counts = import_json(fresh, ACTOR, export_json(seeded))
    assert counts["courtesy_cars"] == 1
    assert counts["courtesy_bookings"] == 1
    assert [row["code"] for row in list_cars(fresh)] == ["CAR1"]
