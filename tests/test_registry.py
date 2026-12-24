import sqlite3

import pytest

from harborlog.errors import ConflictError, NotFoundError, StateError, ValidationError
from harborlog.registry import (
    create_berth,
    create_customer,
    create_vessel,
    get_customer,
    list_berths,
    list_customers,
    set_berth_status,
    set_customer_status,
)
from tests.conftest import ACTOR


def test_customer_round_trip_and_duplicate_email(conn: sqlite3.Connection) -> None:
    created = create_customer(conn, ACTOR, name="Ada", email="ADA@example.com")
    assert created["email"] == "ada@example.com"
    assert created["status"] == "active"
    with pytest.raises(ConflictError) as exc:
        create_customer(conn, ACTOR, name="Other", email="ada@example.com")
    assert exc.value.code == "duplicate_email"
    assert exc.value.exit_status == 1


def test_customer_search_escapes_like_wildcards(conn: sqlite3.Connection) -> None:
    create_customer(conn, ACTOR, name="50% Club", email="a@example.com")
    create_customer(conn, ACTOR, name="500 Club", email="b@example.com")
    found = list_customers(conn, search="50%")
    assert [row["name"] for row in found] == ["50% Club"]


def test_missing_customer_is_not_found(conn: sqlite3.Connection) -> None:
    with pytest.raises(NotFoundError) as exc:
        get_customer(conn, 99)
    assert exc.value.code == "customer_not_found"


def test_closed_customer_cannot_reopen(seeded: sqlite3.Connection) -> None:
    set_customer_status(seeded, ACTOR, 1, "closed")
    with pytest.raises(StateError) as exc:
        set_customer_status(seeded, ACTOR, 1, "active")
    assert exc.value.code == "customer_closed"


def test_vessel_needs_active_owner_and_unique_registration(
    seeded: sqlite3.Connection,
) -> None:
    with pytest.raises(ConflictError):
        create_vessel(
            seeded,
            ACTOR,
            customer_id=1,
            name="Copy",
            registration="REG-1",
            length_cm=500,
            beam_cm=200,
            draft_cm=100,
        )
    set_customer_status(seeded, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        create_vessel(
            seeded,
            ACTOR,
            customer_id=1,
            name="New",
            registration="REG-2",
            length_cm=500,
            beam_cm=200,
            draft_cm=100,
        )
    assert exc.value.code == "customer_not_active"


def test_vessel_dimensions_must_be_positive(conn: sqlite3.Connection) -> None:
    create_customer(conn, ACTOR, name="Ada", email="ada@example.com")
    with pytest.raises(ValidationError):
        create_vessel(
            conn,
            ACTOR,
            customer_id=1,
            name="Flat",
            registration="REG-9",
            length_cm=0,
            beam_cm=200,
            draft_cm=100,
        )


def test_berth_duplicate_code_and_listing(seeded: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError):
        create_berth(
            seeded,
            ACTOR,
            code="A1",
            pontoon="B",
            length_cm=900,
            beam_cm=400,
            draft_cm=200,
            nightly_cents=3000,
        )
    assert [b["code"] for b in list_berths(seeded, pontoon="A")] == ["A1"]
    assert list_berths(seeded, pontoon="Z") == []


def test_audit_trail_records_creates(seeded: sqlite3.Connection) -> None:
    rows = seeded.execute("SELECT entity, action, actor FROM audit_log ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [
        ("customer", "create", ACTOR),
        ("vessel", "create", ACTOR),
        ("berth", "create", ACTOR),
    ]


def test_berth_status_change(seeded: sqlite3.Connection) -> None:
    updated = set_berth_status(seeded, ACTOR, 1, "maintenance")
    assert updated["status"] == "maintenance"


def test_berth_with_active_contract_cannot_close(seeded: sqlite3.Connection) -> None:
    from harborlog.contracts import create_contract

    create_contract(
        seeded,
        ACTOR,
        vessel_id=1,
        berth_id=1,
        start="2027-01-01",
        end="2027-12-31",
        monthly_cents=60000,
        activate=True,
    )
    with pytest.raises(StateError) as exc:
        set_berth_status(seeded, ACTOR, 1, "maintenance")
    assert exc.value.code == "berth_has_future_bookings"
    assert "1 active contract" in exc.value.message
