import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.errors import ConflictError, StateError, ValidationError
from moorwise.keys import (
    SCHEMA_SQL,
    create_key,
    get_issue,
    get_key,
    issue_key,
    keys_report,
    list_issues,
    list_keys,
    mark_lost,
    overdue_issues,
    retire_key,
    return_key,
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


def _key(conn: sqlite3.Connection, code: str, kind: str = "fob") -> int:
    return int(create_key(conn, ACTOR, code=code, kind=kind)["id"])  # type: ignore[arg-type]


def test_create_and_duplicate_code(conn: sqlite3.Connection) -> None:
    key = create_key(conn, ACTOR, code="FOB-01", kind="fob")
    assert key["status"] == "available"
    assert key["kind"] == "fob"
    with pytest.raises(ConflictError) as excinfo:
        create_key(conn, ACTOR, code="FOB-01", kind="card")
    assert excinfo.value.code == "duplicate_key_code"
    with pytest.raises(ValidationError):
        create_key(conn, ACTOR, code="FOB-02", kind="token")


def test_issue_return_frees_key(conn: sqlite3.Connection) -> None:
    key_id = _key(conn, "FOB-01")
    issue = issue_key(
        conn,
        ACTOR,
        key_id=key_id,
        customer_id=1,
        issued_on="2027-01-01",
        due_on="2027-06-01",
        deposit_cents=2500,
    )
    assert issue["status"] == "issued"
    assert issue["key_code"] == "FOB-01"
    assert issue["customer_name"] == "Ada Lovelace"
    assert get_key(conn, key_id)["status"] == "issued"
    # An issued key cannot be issued again.
    with pytest.raises(StateError) as excinfo:
        issue_key(
            conn,
            ACTOR,
            key_id=key_id,
            customer_id=2,
            issued_on="2027-01-02",
            due_on="2027-06-01",
        )
    assert excinfo.value.code == "key_not_available"
    returned = return_key(conn, ACTOR, int(issue["id"]), "2027-03-15")  # type: ignore[arg-type]
    assert returned["status"] == "returned"
    assert returned["returned_on"] == "2027-03-15"
    assert get_key(conn, key_id)["status"] == "available"
    # Returning twice is refused, and the freed key can go out again.
    with pytest.raises(StateError):
        return_key(conn, ACTOR, int(issue["id"]), "2027-03-16")  # type: ignore[arg-type]
    again = issue_key(
        conn, ACTOR, key_id=key_id, customer_id=2, issued_on="2027-03-20", due_on="2027-09-20"
    )
    assert again["customer_id"] == 2
    assert again["deposit_cents"] == 0


def test_issue_validation(conn: sqlite3.Connection) -> None:
    key_id = _key(conn, "KEY-01", "key")
    with pytest.raises(ValidationError) as excinfo:
        issue_key(
            conn,
            ACTOR,
            key_id=key_id,
            customer_id=1,
            issued_on="2027-06-01",
            due_on="2027-01-01",
        )
    assert excinfo.value.code == "due_before_issued"
    with pytest.raises(ValidationError):
        issue_key(
            conn,
            ACTOR,
            key_id=key_id,
            customer_id=1,
            issued_on="2027-01-01",
            due_on="2027-06-01",
            deposit_cents=-1,
        )
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as excinfo:
        issue_key(
            conn,
            ACTOR,
            key_id=key_id,
            customer_id=2,
            issued_on="2027-01-01",
            due_on="2027-06-01",
        )
    assert excinfo.value.code == "customer_not_active"
    # Due the same day as issued is allowed.
    issue = issue_key(
        conn, ACTOR, key_id=key_id, customer_id=1, issued_on="2027-01-01", due_on="2027-01-01"
    )
    assert issue["due_on"] == "2027-01-01"
    with pytest.raises(ValidationError):
        return_key(conn, ACTOR, int(issue["id"]), "2026-12-31")  # type: ignore[arg-type]


def test_customer_limit_of_four(conn: sqlite3.Connection) -> None:
    for number in range(1, 6):
        key_id = _key(conn, f"FOB-{number:02d}")
        if number <= 4:
            issue_key(
                conn,
                ACTOR,
                key_id=key_id,
                customer_id=1,
                issued_on="2027-01-01",
                due_on="2027-12-31",
            )
        else:
            with pytest.raises(ConflictError) as excinfo:
                issue_key(
                    conn,
                    ACTOR,
                    key_id=key_id,
                    customer_id=1,
                    issued_on="2027-01-01",
                    due_on="2027-12-31",
                )
            assert excinfo.value.code == "customer_key_limit"
            # Another customer can still take the fifth key.
            issue_key(
                conn,
                ACTOR,
                key_id=key_id,
                customer_id=2,
                issued_on="2027-01-01",
                due_on="2027-12-31",
            )
    # Returning one frees a slot for the first customer.
    first = list_issues(conn, customer_id=1, status="issued")[0]
    return_key(conn, ACTOR, int(first["id"]), "2027-02-01")  # type: ignore[arg-type]
    extra = _key(conn, "FOB-06")
    issue_key(conn, ACTOR, key_id=extra, customer_id=1, issued_on="2027-02-02", due_on="2027-12-31")
    assert len(list_issues(conn, customer_id=1, status="issued")) == 4


def test_mark_lost_and_retire(conn: sqlite3.Connection) -> None:
    shelf = _key(conn, "CARD-01", "card")
    lost = mark_lost(conn, ACTOR, shelf)
    assert lost["status"] == "lost"
    with pytest.raises(StateError):
        mark_lost(conn, ACTOR, shelf)
    with pytest.raises(StateError):
        issue_key(
            conn, ACTOR, key_id=shelf, customer_id=1, issued_on="2027-01-01", due_on="2027-06-01"
        )
    assert retire_key(conn, ACTOR, shelf)["status"] == "retired"

    out = _key(conn, "FOB-09")
    issue = issue_key(
        conn,
        ACTOR,
        key_id=out,
        customer_id=1,
        issued_on="2027-01-01",
        due_on="2027-06-01",
        deposit_cents=5000,
    )
    with pytest.raises(StateError) as excinfo:
        retire_key(conn, ACTOR, out)
    assert excinfo.value.code == "key_not_retireable"
    mark_lost(conn, ACTOR, out)
    assert get_key(conn, out)["status"] == "lost"
    assert get_issue(conn, int(issue["id"]))["status"] == "lost"  # type: ignore[arg-type]
    # A lost issue cannot be returned.
    with pytest.raises(StateError):
        return_key(conn, ACTOR, int(issue["id"]), "2027-02-01")  # type: ignore[arg-type]
    assert retire_key(conn, ACTOR, out)["status"] == "retired"


def test_overdue_and_report(conn: sqlite3.Connection) -> None:
    deposits = {"FOB-01": 2500, "FOB-02": 2500, "KEY-01": 1000}
    dues = {"FOB-01": "2027-01-10", "FOB-02": "2027-02-01", "KEY-01": "2027-03-01"}
    for code, deposit in deposits.items():
        key_id = _key(conn, code, "key" if code.startswith("KEY") else "fob")
        issue_key(
            conn,
            ACTOR,
            key_id=key_id,
            customer_id=1,
            issued_on="2027-01-01",
            due_on=dues[code],
            deposit_cents=deposit,
        )
    _key(conn, "CARD-01", "card")  # stays on the shelf
    today = date(2027, 2, 11)
    overdue = overdue_issues(conn, today)
    assert [row["key_code"] for row in overdue] == ["FOB-01", "FOB-02"]
    assert [row["days_overdue"] for row in overdue] == [32, 10]
    # Due today is not overdue.
    assert overdue_issues(conn, date(2027, 1, 10)) == []

    report = keys_report(conn, today)
    assert report["total_keys"] == 4
    assert report["by_status"] == {
        "available": 1,
        "issued": 3,
        "lost": 0,
        "retired": 0,
    }
    assert report["by_kind"] == {"fob": 2, "key": 1, "card": 1}
    assert report["issued"] == 3
    assert report["overdue"] == 2
    assert report["deposits_held_cents"] == 6000

    # Returning one drops its deposit from the held total.
    first = list_issues(conn, customer_id=1, status="issued")[0]
    return_key(conn, ACTOR, int(first["id"]), "2027-02-11")  # type: ignore[arg-type]
    report = keys_report(conn, today)
    assert report["deposits_held_cents"] == 3500
    assert report["overdue"] == 1


def test_list_filters_and_audit(conn: sqlite3.Connection) -> None:
    _key(conn, "FOB-01")
    _key(conn, "CARD-01", "card")
    assert [row["code"] for row in list_keys(conn)] == ["CARD-01", "FOB-01"]
    assert [row["code"] for row in list_keys(conn, kind="fob")] == ["FOB-01"]
    assert list_keys(conn, status="lost") == []
    key_id = int(list_keys(conn, kind="fob")[0]["id"])  # type: ignore[arg-type]
    issue = issue_key(
        conn, ACTOR, key_id=key_id, customer_id=1, issued_on="2027-01-01", due_on="2027-06-01"
    )
    return_key(conn, ACTOR, int(issue["id"]), "2027-02-01")  # type: ignore[arg-type]
    rows = conn.execute(
        "SELECT action, entity FROM audit_log WHERE entity IN ('access_key', 'key_issue') "
        "ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [
        ("create", "access_key"),
        ("create", "access_key"),
        ("issue", "key_issue"),
        ("return", "key_issue"),
    ]
