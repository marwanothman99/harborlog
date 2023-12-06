"""Documents: supersession, expiry windows, and vessel compliance."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from moorwise.documents import (
    SCHEMA_SQL,
    add_document,
    documents_report,
    expired_documents,
    expiring_documents,
    get_document,
    list_documents,
    vessel_compliance,
    void_document,
)
from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from tests.conftest import ACTOR

TODAY = date(2027, 1, 15)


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
    )
    yield connection
    connection.close()


def _add(
    conn: sqlite3.Connection,
    *,
    owner_kind: str = "vessel",
    owner_id: int = 1,
    doc_kind: str = "insurance",
    reference: str = "POL-1",
    issued_on: str = "2026-06-01",
    expires_on: str = "2027-06-01",
) -> dict[str, object]:
    return add_document(
        conn,
        ACTOR,
        owner_kind=owner_kind,
        owner_id=owner_id,
        doc_kind=doc_kind,
        reference=reference,
        issued_on=issued_on,
        expires_on=expires_on,
    )


def test_add_and_supersede_same_kind(conn: sqlite3.Connection) -> None:
    first = _add(conn)
    assert first["id"] == 1
    assert first["status"] == "active"
    assert first["owner_name"] == "Analytical"
    assert first["superseded_ids"] == []

    renewed = _add(conn, reference="POL-2", issued_on="2027-01-01", expires_on="2028-01-01")
    assert renewed["id"] == 2
    assert renewed["superseded_ids"] == [1]
    assert get_document(conn, 1)["status"] == "superseded"
    assert get_document(conn, 2)["status"] == "active"

    # A different kind and a different owner do not supersede it.
    _add(conn, doc_kind="registration", reference="REG-DOC")
    _add(conn, owner_kind="customer", reference="LIC-1", doc_kind="license")
    assert get_document(conn, 2)["status"] == "active"
    active = list_documents(conn, owner_kind="vessel", owner_id=1, status="active")
    assert [row["doc_kind"] for row in active] == ["registration", "insurance"]


def test_add_rejects_bad_owner_kind_and_interval(conn: sqlite3.Connection) -> None:
    with pytest.raises(NotFoundError) as missing:
        _add(conn, owner_id=99)
    assert missing.value.code == "vessel_not_found"
    with pytest.raises(NotFoundError) as missing_customer:
        _add(conn, owner_kind="customer", owner_id=99)
    assert missing_customer.value.code == "customer_not_found"
    with pytest.raises(ValidationError) as bad_kind:
        _add(conn, doc_kind="passport")
    assert bad_kind.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as bad_interval:
        _add(conn, issued_on="2027-06-01", expires_on="2027-06-01")
    assert bad_interval.value.code == "invalid_interval"
    with pytest.raises(ValidationError):
        _add(conn, reference="  ")
    assert list_documents(conn) == []


def test_void_document(conn: sqlite3.Connection) -> None:
    _add(conn)
    voided = void_document(conn, ACTOR, 1, "issued in error")
    assert voided["status"] == "void"
    with pytest.raises(StateError) as again:
        void_document(conn, ACTOR, 1)
    assert again.value.code == "document_already_void"
    with pytest.raises(NotFoundError):
        get_document(conn, 42)


def test_expiring_and_expired_windows(conn: sqlite3.Connection) -> None:
    _add(conn, reference="EXPIRED", expires_on="2027-01-15")  # expiry day itself
    _add(
        conn,
        doc_kind="registration",
        reference="SOON",
        expires_on="2027-02-14",  # exactly 30 days out
    )
    _add(conn, doc_kind="survey", reference="LATER", expires_on="2027-02-15")
    _add(
        conn,
        owner_kind="customer",
        doc_kind="license",
        reference="NEAR",
        expires_on="2027-01-20",
    )
    # Superseded documents never appear, even inside the window.
    _add(conn, doc_kind="survey", reference="NEW-SURVEY", expires_on="2027-01-25")

    expired = expired_documents(conn, TODAY)
    assert [row["reference"] for row in expired] == ["EXPIRED"]

    expiring = expiring_documents(conn, TODAY, within_days=30)
    assert [row["reference"] for row in expiring] == ["NEAR", "NEW-SURVEY", "SOON"]
    assert expiring_documents(conn, TODAY, within_days=0) == []
    with pytest.raises(ValidationError):
        expiring_documents(conn, TODAY, within_days=-1)


def test_documents_report(conn: sqlite3.Connection) -> None:
    _add(conn, reference="OLD", expires_on="2027-01-10")
    _add(conn, reference="NEW", issued_on="2027-01-01", expires_on="2027-02-01")
    _add(conn, doc_kind="registration", reference="REG", expires_on="2028-01-01")
    _add(conn, doc_kind="survey", reference="SUR", expires_on="2026-12-31")
    _add(conn, doc_kind="other", reference="MISC")
    void_document(conn, ACTOR, 5)

    report = documents_report(conn, TODAY)
    assert report["today"] == "2027-01-15"
    assert report["active"] == 3
    assert report["expired"] == 1
    assert report["expiring_30_days"] == 1
    by_kind = report["by_kind"]
    assert isinstance(by_kind, dict)
    assert by_kind["insurance"] == {
        "active": 1,
        "superseded": 1,
        "void": 0,
        "expired": 0,
        "expiring_30_days": 1,
    }
    assert by_kind["survey"]["expired"] == 1
    assert by_kind["license"] == {
        "active": 0,
        "superseded": 0,
        "void": 0,
        "expired": 0,
        "expiring_30_days": 0,
    }
    assert by_kind["other"]["void"] == 1


def test_vessel_compliance(conn: sqlite3.Connection) -> None:
    empty = vessel_compliance(conn, 1, TODAY)
    assert empty["compliant"] is False
    assert empty["missing"] == ["insurance", "registration"]
    assert empty["expired"] == []

    _add(conn, expires_on="2027-01-15")  # expired on the day
    _add(conn, doc_kind="registration", reference="REG", expires_on="2027-12-31")
    lapsed = vessel_compliance(conn, 1, TODAY)
    assert lapsed["compliant"] is False
    assert lapsed["missing"] == []
    assert lapsed["expired"] == ["insurance"]
    assert lapsed["expires_on"] == {
        "insurance": "2027-01-15",
        "registration": "2027-12-31",
    }

    _add(conn, reference="POL-2", issued_on="2027-01-15", expires_on="2028-01-15")
    renewed = vessel_compliance(conn, 1, TODAY)
    assert renewed["compliant"] is True
    assert renewed["missing"] == []
    assert renewed["expired"] == []

    void_document(conn, ACTOR, 2)
    voided = vessel_compliance(conn, 1, TODAY)
    assert voided["compliant"] is False
    assert voided["missing"] == ["registration"]

    with pytest.raises(NotFoundError):
        vessel_compliance(conn, 99, TODAY)


def test_audit_trail(conn: sqlite3.Connection) -> None:
    _add(conn)
    _add(conn, reference="POL-2", issued_on="2027-01-01", expires_on="2028-01-01")
    void_document(conn, ACTOR, 2, "cancelled by insurer")
    rows = conn.execute(
        "SELECT action, entity, entity_id FROM audit_log WHERE entity = 'document' " "ORDER BY id"
    ).fetchall()
    assert [(row[0], row[2]) for row in rows] == [
        ("add", 1),
        ("supersede", 1),
        ("add", 2),
        ("void", 2),
    ]
