import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from moorwise.waste import (
    SCHEMA_SQL,
    create_container,
    get_container,
    list_collections,
    list_containers,
    list_deposits,
    record_collection,
    record_deposit,
    reinstate_container,
    remove_container,
    waste_report,
    waste_status,
)
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def _oil_container(conn: sqlite3.Connection, capacity: int = 1000) -> dict[str, object]:
    return create_container(conn, ACTOR, code="OIL-1", waste_kind="oil", capacity_litres=capacity)


def test_create_container_validation(conn: sqlite3.Connection) -> None:
    container = _oil_container(conn)
    assert container["id"] == 1
    assert container["level_litres"] == 0
    assert container["status"] == "in_service"

    with pytest.raises(ConflictError) as excinfo:
        _oil_container(conn)
    assert excinfo.value.code == "duplicate_container_code"

    with pytest.raises(ValidationError) as excinfo:
        create_container(conn, ACTOR, code="X1", waste_kind="plastic", capacity_litres=100)
    assert excinfo.value.code == "invalid_choice"

    with pytest.raises(ValidationError) as excinfo:
        create_container(conn, ACTOR, code="X2", waste_kind="oil", capacity_litres=0)
    assert excinfo.value.code == "not_positive"

    with pytest.raises(ConflictError) as excinfo:
        create_container(
            conn,
            ACTOR,
            code="X3",
            waste_kind="oil",
            capacity_litres=100,
            initial_litres=101,
        )
    assert excinfo.value.code == "container_capacity_exceeded"

    # An initial level at the 90% line starts out flagged full.
    seeded = create_container(
        conn,
        ACTOR,
        code="SEW-1",
        waste_kind="sewage",
        capacity_litres=200,
        initial_litres=180,
    )
    assert seeded["status"] == "full"
    assert [c["code"] for c in list_containers(conn, status="full")] == ["SEW-1"]
    assert [c["code"] for c in list_containers(conn, waste_kind="oil")] == ["OIL-1"]


def test_deposit_full_threshold_and_capacity(conn: sqlite3.Connection) -> None:
    _oil_container(conn, capacity=1000)

    deposit = record_deposit(
        conn, ACTOR, container_id=1, litres=899, deposited_on="2027-01-05", vessel_id=1
    )
    assert deposit["level_litres"] == 899
    assert deposit["status"] == "in_service"
    assert deposit["vessel_id"] == 1

    # Exactly 90% flips the container to full.
    deposit = record_deposit(conn, ACTOR, container_id=1, litres=1, deposited_on="2027-01-06")
    assert deposit["level_litres"] == 900
    assert deposit["status"] == "full"
    assert deposit["vessel_id"] is None

    # A full container still accepts waste up to its physical capacity.
    deposit = record_deposit(conn, ACTOR, container_id=1, litres=100, deposited_on="2027-01-07")
    assert deposit["level_litres"] == 1000
    assert deposit["status"] == "full"

    with pytest.raises(ConflictError) as excinfo:
        record_deposit(conn, ACTOR, container_id=1, litres=1, deposited_on="2027-01-08")
    assert excinfo.value.code == "container_capacity_exceeded"
    # The refused deposit changed nothing.
    assert get_container(conn, 1)["level_litres"] == 1000
    assert len(list_deposits(conn, container_id=1)) == 3

    status = waste_status(conn)
    assert status[0]["level_basis_points"] == 10000
    assert status[0]["headroom_litres"] == 0


def test_deposit_validation(conn: sqlite3.Connection) -> None:
    _oil_container(conn)
    with pytest.raises(ValidationError) as excinfo:
        record_deposit(conn, ACTOR, container_id=1, litres=0, deposited_on="2027-01-05")
    assert excinfo.value.code == "not_positive"

    with pytest.raises(ValidationError) as excinfo:
        record_deposit(conn, ACTOR, container_id=1, litres=10, deposited_on="05/01/2027")
    assert excinfo.value.code == "invalid_date"

    with pytest.raises(NotFoundError) as excinfo:
        record_deposit(
            conn, ACTOR, container_id=1, litres=10, deposited_on="2027-01-05", vessel_id=99
        )
    assert excinfo.value.code == "vessel_not_found"

    with pytest.raises(NotFoundError) as excinfo:
        record_deposit(conn, ACTOR, container_id=99, litres=10, deposited_on="2027-01-05")
    assert excinfo.value.code == "waste_container_not_found"
    assert list_deposits(conn) == []


def test_collection_returns_container_to_service(conn: sqlite3.Connection) -> None:
    _oil_container(conn, capacity=1000)
    record_deposit(conn, ACTOR, container_id=1, litres=950, deposited_on="2027-01-05")
    assert get_container(conn, 1)["status"] == "full"

    # A partial collection that stays at or above 90% keeps it full.
    collection = record_collection(
        conn,
        ACTOR,
        container_id=1,
        litres=50,
        collector="CleanHarbour Ltd",
        collected_on="2027-01-10",
        manifest_ref="MAN-100",
    )
    assert collection["level_litres"] == 900
    assert collection["status"] == "full"

    collection = record_collection(
        conn,
        ACTOR,
        container_id=1,
        litres=200,
        collector="CleanHarbour Ltd",
        collected_on="2027-01-12",
        manifest_ref="MAN-101",
    )
    assert collection["level_litres"] == 700
    assert collection["status"] == "in_service"
    assert get_container(conn, 1)["status"] == "in_service"

    with pytest.raises(ConflictError) as excinfo:
        record_collection(
            conn,
            ACTOR,
            container_id=1,
            litres=701,
            collector="CleanHarbour Ltd",
            collected_on="2027-01-13",
            manifest_ref="MAN-102",
        )
    assert excinfo.value.code == "collection_exceeds_level"
    assert get_container(conn, 1)["level_litres"] == 700

    with pytest.raises(ValidationError) as excinfo:
        record_collection(
            conn,
            ACTOR,
            container_id=1,
            litres=10,
            collector="  ",
            collected_on="2027-01-13",
            manifest_ref="MAN-103",
        )
    assert excinfo.value.code == "blank_field"

    with pytest.raises(ValidationError) as excinfo:
        record_collection(
            conn,
            ACTOR,
            container_id=1,
            litres=10,
            collector="CleanHarbour Ltd",
            collected_on="2027-01-13",
            manifest_ref="",
        )
    assert excinfo.value.code == "blank_field"

    collections = list_collections(conn, container_id=1)
    assert [c["manifest_ref"] for c in collections] == ["MAN-100", "MAN-101"]
    assert collections[0]["container_code"] == "OIL-1"
    assert collections[0]["waste_kind"] == "oil"


def test_removed_container_refuses_deposits(conn: sqlite3.Connection) -> None:
    _oil_container(conn, capacity=500)
    record_deposit(conn, ACTOR, container_id=1, litres=120, deposited_on="2027-02-01")

    with pytest.raises(StateError) as excinfo:
        remove_container(conn, ACTOR, 1)
    assert excinfo.value.code == "container_not_empty"

    record_collection(
        conn,
        ACTOR,
        container_id=1,
        litres=120,
        collector="CleanHarbour Ltd",
        collected_on="2027-02-03",
        manifest_ref="MAN-200",
    )
    removed = remove_container(conn, ACTOR, 1)
    assert removed["status"] == "removed"

    with pytest.raises(StateError) as excinfo:
        record_deposit(conn, ACTOR, container_id=1, litres=10, deposited_on="2027-02-04")
    assert excinfo.value.code == "container_removed"

    with pytest.raises(StateError) as excinfo:
        record_collection(
            conn,
            ACTOR,
            container_id=1,
            litres=10,
            collector="CleanHarbour Ltd",
            collected_on="2027-02-04",
            manifest_ref="MAN-201",
        )
    assert excinfo.value.code == "container_removed"

    with pytest.raises(StateError) as excinfo:
        remove_container(conn, ACTOR, 1)
    assert excinfo.value.code == "container_removed"

    reinstated = reinstate_container(conn, ACTOR, 1)
    assert reinstated["status"] == "in_service"
    deposit = record_deposit(conn, ACTOR, container_id=1, litres=10, deposited_on="2027-02-05")
    assert deposit["level_litres"] == 10

    with pytest.raises(StateError) as excinfo:
        reinstate_container(conn, ACTOR, 1)
    assert excinfo.value.code == "container_not_removed"


def test_waste_report_exact_totals(conn: sqlite3.Connection) -> None:
    _oil_container(conn, capacity=1000)
    create_container(conn, ACTOR, code="SEW-1", waste_kind="sewage", capacity_litres=400)
    record_deposit(conn, ACTOR, container_id=1, litres=300, deposited_on="2027-01-05", vessel_id=1)
    record_deposit(conn, ACTOR, container_id=1, litres=650, deposited_on="2027-02-02")
    record_deposit(conn, ACTOR, container_id=2, litres=100, deposited_on="2027-01-20")
    record_collection(
        conn,
        ACTOR,
        container_id=1,
        litres=400,
        collector="CleanHarbour Ltd",
        collected_on="2027-02-10",
        manifest_ref="MAN-300",
    )

    report = waste_report(conn)
    assert report["deposits_by_kind"] == [
        {"waste_kind": "oil", "litres": 950, "deposits": 2},
        {"waste_kind": "sewage", "litres": 100, "deposits": 1},
    ]
    assert report["deposits_by_month"] == [
        {"month": "2027-01", "litres": 400, "deposits": 2},
        {"month": "2027-02", "litres": 650, "deposits": 1},
    ]
    assert report["total_deposited_litres"] == 1050
    assert report["collections_total_litres"] == 400
    assert report["collections_count"] == 1
    # 950 - 400 in the oil container, 100 in the sewage container.
    assert report["current_level_litres"] == 650
    assert report["full_containers"] == 0

    containers = report["containers"]
    assert isinstance(containers, list)
    by_code = {c["code"]: c for c in containers}
    assert by_code["OIL-1"]["level_litres"] == 550
    assert by_code["OIL-1"]["level_basis_points"] == 5500
    assert by_code["OIL-1"]["headroom_litres"] == 450
    assert by_code["SEW-1"]["level_basis_points"] == 2500


def test_waste_report_empty(conn: sqlite3.Connection) -> None:
    report = waste_report(conn)
    assert report["containers"] == []
    assert report["deposits_by_kind"] == []
    assert report["deposits_by_month"] == []
    assert report["total_deposited_litres"] == 0
    assert report["collections_total_litres"] == 0
    assert report["collections_count"] == 0
    assert report["current_level_litres"] == 0
    assert report["full_containers"] == 0


def test_waste_mutations_are_audited(conn: sqlite3.Connection) -> None:
    _oil_container(conn, capacity=100)
    record_deposit(conn, ACTOR, container_id=1, litres=100, deposited_on="2027-03-01")
    record_collection(
        conn,
        ACTOR,
        container_id=1,
        litres=100,
        collector="CleanHarbour Ltd",
        collected_on="2027-03-02",
        manifest_ref="MAN-400",
    )
    remove_container(conn, ACTOR, 1)
    reinstate_container(conn, ACTOR, 1)

    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log "
        "WHERE entity = 'waste_container' ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["entity_id"]) for row in rows] == [
        ("create", 1),
        ("deposit", 1),
        ("collect", 1),
        ("remove", 1),
        ("reinstate", 1),
    ]
