import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.passes import (
    SCHEMA_SQL,
    check_pass,
    get_pass,
    issue_pass,
    list_passes,
    passes_report,
    revoke_pass,
)
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(connection, ACTOR, name="Grace Hopper", email="grace@example.com")
    yield connection
    connection.close()


def _guest(conn: sqlite3.Connection, holder: str = "Guest One") -> dict[str, object]:
    return issue_pass(
        conn,
        ACTOR,
        customer_id=1,
        holder_name=holder,
        kind="guest",
        valid_from="2027-01-10",
        valid_to="2027-01-12",
    )


def test_issue_guest_and_vehicle_passes(conn: sqlite3.Connection) -> None:
    guest = _guest(conn)
    assert guest["status"] == "active"
    assert guest["plate"] == ""
    assert guest["customer_name"] == "Ada Lovelace"
    vehicle = issue_pass(
        conn,
        ACTOR,
        customer_id=1,
        holder_name="Ada Lovelace",
        kind="vehicle",
        plate=" ab 123 c ",
        valid_from="2027-01-10",
        valid_to="2027-02-08",
    )
    # Plate is normalised; 2027-01-10..2027-02-08 inclusive is exactly 30 days.
    assert vehicle["plate"] == "AB123C"
    assert get_pass(conn, int(str(vehicle["id"])))["kind"] == "vehicle"
    assert [p["id"] for p in list_passes(conn, customer_id=1)] == [1, 2]
    assert list_passes(conn, customer_id=2) == []
    assert len(list_passes(conn, status="active")) == 2


def test_plate_rules_by_kind(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        issue_pass(
            conn,
            ACTOR,
            customer_id=1,
            holder_name="Ada",
            kind="vehicle",
            valid_from="2027-01-10",
            valid_to="2027-01-10",
        )
    assert exc.value.code == "plate_required"
    with pytest.raises(ValidationError) as exc:
        issue_pass(
            conn,
            ACTOR,
            customer_id=1,
            holder_name="Guest",
            kind="guest",
            plate="AB123C",
            valid_from="2027-01-10",
            valid_to="2027-01-10",
        )
    assert exc.value.code == "plate_not_allowed_for_guest"


def test_window_rules(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        issue_pass(
            conn,
            ACTOR,
            customer_id=1,
            holder_name="Guest",
            kind="guest",
            valid_from="2027-01-10",
            valid_to="2027-02-09",
        )
    assert exc.value.code == "pass_window_too_long"
    assert "31" in exc.value.message
    with pytest.raises(ValidationError) as exc:
        issue_pass(
            conn,
            ACTOR,
            customer_id=1,
            holder_name="Guest",
            kind="guest",
            valid_from="2027-01-12",
            valid_to="2027-01-10",
        )
    assert exc.value.code == "invalid_pass_window"


def test_customer_must_be_active(conn: sqlite3.Connection) -> None:
    set_customer_status(conn, ACTOR, 1, "suspended")
    with pytest.raises(StateError) as exc:
        _guest(conn)
    assert exc.value.code == "customer_not_active"


def test_five_overlapping_passes_is_the_limit(conn: sqlite3.Connection) -> None:
    for index in range(5):
        _guest(conn, holder=f"Guest {index}")
    with pytest.raises(ConflictError) as exc:
        _guest(conn, holder="Guest Six")
    assert exc.value.code == "pass_limit_reached"
    # A window that does not overlap the five is still fine.
    later = issue_pass(
        conn,
        ACTOR,
        customer_id=1,
        holder_name="Later Guest",
        kind="guest",
        valid_from="2027-01-13",
        valid_to="2027-01-13",
    )
    assert later["status"] == "active"
    # Revoking one frees a slot in the original window.
    revoke_pass(conn, ACTOR, 1)
    assert _guest(conn, holder="Replacement")["status"] == "active"


def test_plate_cannot_hold_two_overlapping_passes(conn: sqlite3.Connection) -> None:
    issue_pass(
        conn,
        ACTOR,
        customer_id=1,
        holder_name="Ada",
        kind="vehicle",
        plate="AB 123 C",
        valid_from="2027-01-10",
        valid_to="2027-01-20",
    )
    with pytest.raises(ConflictError) as exc:
        issue_pass(
            conn,
            ACTOR,
            customer_id=2,
            holder_name="Grace",
            kind="vehicle",
            plate="ab123c",
            valid_from="2027-01-20",
            valid_to="2027-01-25",
        )
    assert exc.value.code == "plate_already_passed"
    # Starting the day after the first pass ends is allowed.
    following = issue_pass(
        conn,
        ACTOR,
        customer_id=2,
        holder_name="Grace",
        kind="vehicle",
        plate="AB123C",
        valid_from="2027-01-21",
        valid_to="2027-01-25",
    )
    assert following["customer_id"] == 2


def test_check_pass_reasons_and_revoke(conn: sqlite3.Connection) -> None:
    guest = _guest(conn)
    pass_id = int(str(guest["id"]))
    assert check_pass(conn, pass_id=pass_id, on_date="2027-01-09") == {
        "pass_id": pass_id,
        "on_date": "2027-01-09",
        "valid": False,
        "reason": "not_yet_started",
    }
    assert check_pass(conn, pass_id=pass_id, on_date="2027-01-10")["reason"] == "valid"
    assert check_pass(conn, pass_id=pass_id, on_date="2027-01-12")["valid"] is True
    assert check_pass(conn, pass_id=pass_id, on_date="2027-01-13")["reason"] == "expired"
    revoked = revoke_pass(conn, ACTOR, pass_id)
    assert revoked["status"] == "revoked"
    assert check_pass(conn, pass_id=pass_id, on_date="2027-01-11")["reason"] == "revoked"
    with pytest.raises(StateError) as exc:
        revoke_pass(conn, ACTOR, pass_id)
    assert exc.value.code == "invalid_pass_transition"
    audit = conn.execute(
        "SELECT action FROM audit_log WHERE entity = 'access_pass' ORDER BY id"
    ).fetchall()
    assert [row[0] for row in audit] == ["issue", "revoke"]


def test_passes_report(conn: sqlite3.Connection) -> None:
    _guest(conn)
    issue_pass(
        conn,
        ACTOR,
        customer_id=1,
        holder_name="Ada",
        kind="vehicle",
        plate="AB123C",
        valid_from="2027-01-01",
        valid_to="2027-01-30",
    )
    issue_pass(
        conn,
        ACTOR,
        customer_id=2,
        holder_name="Future Guest",
        kind="guest",
        valid_from="2027-02-01",
        valid_to="2027-02-03",
    )
    report = passes_report(conn, date(2027, 1, 11))
    assert report["as_of"] == "2027-01-11"
    assert report["active_today"] == {"guest": 1, "vehicle": 1, "total": 2}
    expiring = report["expiring_within_7_days"]
    assert isinstance(expiring, list)
    # Only the guest pass ends by 2027-01-18; the vehicle pass runs to the 30th.
    assert [entry["id"] for entry in expiring] == [1]
    assert expiring[0]["valid_to"] == "2027-01-12"
