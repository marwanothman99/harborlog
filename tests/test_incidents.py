import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.incidents import (
    SCHEMA_SQL,
    add_note,
    get_incident,
    incidents_report,
    list_incidents,
    list_notes,
    open_incidents_by_severity,
    overdue_critical,
    report_incident,
    transition_incident,
)
from moorwise.registry import create_berth, create_customer, create_vessel
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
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
    create_berth(
        connection,
        ACTOR,
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
        has_power=True,
        has_water=True,
    )
    yield connection
    connection.close()


def report(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "kind": "theft",
        "severity": "high",
        "title": "Outboard missing",
        "reported_at": "2027-01-10T08:00",
    }
    fields.update(overrides)
    return report_incident(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_report_defaults_and_links(conn: sqlite3.Connection) -> None:
    incident = report(conn, berth_id=1, vessel_id=1, description="  Chain cut  ")
    assert incident["id"] == 1
    assert incident["status"] == "open"
    assert incident["description"] == "Chain cut"
    assert incident["berth_code"] == "A1"
    assert incident["vessel_name"] == "Analytical"
    assert incident["resolution"] is None
    assert incident["resolved_at"] is None
    assert incident["notes"] == []

    unlinked = report(conn, kind="pollution", severity="low", title="Sheen on water")
    assert unlinked["berth_id"] is None
    assert unlinked["vessel_id"] is None
    assert unlinked["berth_code"] is None


def test_report_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        report(conn, kind="arson")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError):
        report(conn, severity="urgent")
    with pytest.raises(ValidationError) as exc:
        report(conn, title="   ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        report(conn, reported_at="2027-01-10 08:00")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(NotFoundError) as exc:
        report(conn, berth_id=99)
    assert exc.value.code == "berth_not_found"
    with pytest.raises(NotFoundError) as exc:
        report(conn, vessel_id=99)
    assert exc.value.code == "vessel_not_found"
    assert list_incidents(conn) == []


def test_list_filters_and_severity_order(conn: sqlite3.Connection) -> None:
    report(conn, severity="low", title="Low", reported_at="2027-01-09T08:00")
    report(conn, severity="critical", title="Crit late", reported_at="2027-01-11T08:00")
    report(conn, severity="critical", title="Crit early", reported_at="2027-01-10T08:00")
    report(conn, kind="damage", severity="medium", title="Dent")

    titles = [row["title"] for row in list_incidents(conn)]
    assert titles == ["Crit early", "Crit late", "Dent", "Low"]
    assert [row["title"] for row in list_incidents(conn, severity="critical")] == [
        "Crit early",
        "Crit late",
    ]
    assert [row["title"] for row in list_incidents(conn, kind="damage")] == ["Dent"]
    assert list_incidents(conn, status="resolved") == []
    with pytest.raises(ValidationError):
        list_incidents(conn, status="pending")


def test_transition_state_machine(conn: sqlite3.Connection) -> None:
    incident = report(conn)
    incident_id = int(str(incident["id"]))

    # Open cannot jump straight to closed, nor stay open.
    for target in ("closed", "open"):
        with pytest.raises(StateError) as exc:
            transition_incident(conn, ACTOR, incident_id, target)
        assert exc.value.code == "invalid_incident_transition"

    moved = transition_incident(conn, ACTOR, incident_id, "investigating")
    assert moved["status"] == "investigating"
    assert transition_incident(conn, ACTOR, incident_id, "open")["status"] == "open"
    transition_incident(conn, ACTOR, incident_id, "investigating")

    # Resolving demands a resolution.
    with pytest.raises(ValidationError) as exc:
        transition_incident(conn, ACTOR, incident_id, "resolved")
    assert exc.value.code == "resolution_required"
    with pytest.raises(ValidationError):
        transition_incident(conn, ACTOR, incident_id, "resolved", resolution="  ")

    resolved = transition_incident(
        conn,
        ACTOR,
        incident_id,
        "resolved",
        resolution="Recovered from lock-up 4",
        now=datetime(2027, 1, 12, 8, 0),
    )
    assert resolved["status"] == "resolved"
    assert resolved["resolution"] == "Recovered from lock-up 4"
    assert resolved["resolved_at"] == "2027-01-12T08:00"

    # Reopening clears the resolution stamp.
    reopened = transition_incident(conn, ACTOR, incident_id, "investigating")
    assert reopened["resolution"] is None
    assert reopened["resolved_at"] is None

    transition_incident(
        conn,
        ACTOR,
        incident_id,
        "resolved",
        resolution="Returned to owner",
        now=datetime(2027, 1, 14, 8, 0),
    )
    closed = transition_incident(conn, ACTOR, incident_id, "closed")
    assert closed["status"] == "closed"
    assert closed["resolved_at"] == "2027-01-14T08:00"
    with pytest.raises(StateError):
        transition_incident(conn, ACTOR, incident_id, "investigating")


def test_resolve_before_reported_refused(conn: sqlite3.Connection) -> None:
    incident = report(conn, reported_at="2027-01-10T08:00")
    with pytest.raises(ValidationError) as exc:
        transition_incident(
            conn,
            ACTOR,
            int(str(incident["id"])),
            "resolved",
            resolution="Done",
            now=datetime(2027, 1, 10, 7, 59),
        )
    assert exc.value.code == "resolved_before_reported"
    assert get_incident(conn, 1)["status"] == "open"


def test_notes_lifecycle(conn: sqlite3.Connection) -> None:
    report(conn)
    first = add_note(conn, ACTOR, 1, "CCTV requested")
    second = add_note(conn, ACTOR, 1, "Police reference 42")
    assert (first["id"], second["id"]) == (1, 2)
    assert [note["note"] for note in list_notes(conn, 1)] == [
        "CCTV requested",
        "Police reference 42",
    ]
    assert [note["note"] for note in get_incident(conn, 1)["notes"]] == [  # type: ignore[union-attr]
        "CCTV requested",
        "Police reference 42",
    ]
    with pytest.raises(ValidationError):
        add_note(conn, ACTOR, 1, "   ")
    with pytest.raises(NotFoundError) as exc:
        add_note(conn, ACTOR, 99, "hello")
    assert exc.value.code == "incident_not_found"

    transition_incident(
        conn, ACTOR, 1, "resolved", resolution="Done", now=datetime(2027, 1, 11, 8, 0)
    )
    add_note(conn, ACTOR, 1, "Owner notified")
    transition_incident(conn, ACTOR, 1, "closed")
    with pytest.raises(StateError) as exc:
        add_note(conn, ACTOR, 1, "too late")
    assert exc.value.code == "incident_closed"
    assert len(list_notes(conn, 1)) == 3


def test_open_counts_and_overdue_critical(conn: sqlite3.Connection) -> None:
    report(conn, severity="critical", title="Old crit", reported_at="2027-01-08T08:00")
    report(conn, severity="critical", title="Edge crit", reported_at="2027-01-09T12:00")
    report(conn, severity="critical", title="Fresh crit", reported_at="2027-01-10T08:00")
    report(conn, severity="high", title="Old high", reported_at="2027-01-01T08:00")
    report(conn, severity="low", title="Done low", reported_at="2027-01-01T08:00")
    transition_incident(conn, ACTOR, 2, "investigating")
    transition_incident(
        conn, ACTOR, 5, "resolved", resolution="Cleared", now=datetime(2027, 1, 2, 8, 0)
    )

    assert open_incidents_by_severity(conn) == {
        "low": 0,
        "medium": 0,
        "high": 1,
        "critical": 3,
        "total": 4,
    }

    # At 2027-01-10T12:00 the investigating edge case is exactly 24h old:
    # not overdue. Only the 52-hour-old open critical qualifies.
    overdue = overdue_critical(conn, datetime(2027, 1, 10, 12, 0))
    assert [(row["title"], row["age_hours"]) for row in overdue] == [("Old crit", 52.0)]

    # One minute later the investigating edge case crosses the line.
    overdue = overdue_critical(conn, datetime(2027, 1, 10, 12, 1))
    assert [row["title"] for row in overdue] == ["Old crit", "Edge crit"]
    assert overdue[1]["age_hours"] == pytest.approx(24 + 1 / 60)


def test_report_aggregates(conn: sqlite3.Connection) -> None:
    empty = incidents_report(conn, datetime(2027, 1, 10, 12, 0))
    assert empty["total"] == 0
    assert empty["average_resolution_days"] is None
    assert empty["resolved_count"] == 0
    assert empty["overdue_critical"] == 0

    report(conn, kind="theft", severity="critical", reported_at="2027-01-01T08:00")
    report(conn, kind="damage", severity="low", reported_at="2027-01-01T08:00")
    report(conn, kind="damage", severity="low", reported_at="2027-01-09T08:00")
    # Resolved in exactly 2 days, then closed.
    transition_incident(
        conn, ACTOR, 1, "resolved", resolution="Recovered", now=datetime(2027, 1, 3, 8, 0)
    )
    transition_incident(conn, ACTOR, 1, "closed")
    # Resolved in exactly 4 days.
    transition_incident(
        conn, ACTOR, 2, "resolved", resolution="Repaired", now=datetime(2027, 1, 5, 8, 0)
    )

    result = incidents_report(conn, datetime(2027, 1, 10, 12, 0))
    assert result["total"] == 3
    assert result["by_status"] == {
        "open": 1,
        "investigating": 0,
        "resolved": 1,
        "closed": 1,
    }
    assert result["by_kind"] == {
        "theft": 1,
        "damage": 2,
        "safety": 0,
        "pollution": 0,
        "trespass": 0,
        "other": 0,
    }
    assert result["by_severity"] == {"low": 2, "medium": 0, "high": 0, "critical": 1}
    assert result["resolved_count"] == 2
    assert result["average_resolution_days"] == 3.0
    assert result["unresolved_by_severity"] == {
        "low": 1,
        "medium": 0,
        "high": 0,
        "critical": 0,
        "total": 1,
    }
    assert result["overdue_critical"] == 0


def test_audit_trail(conn: sqlite3.Connection) -> None:
    report(conn)
    add_note(conn, ACTOR, 1, "CCTV requested")
    transition_incident(conn, ACTOR, 1, "investigating")
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity = 'incident' ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["detail"]) for row in rows] == [
        ("report", "theft/high"),
        ("note", "note 1"),
        ("transition", "open->investigating"),
    ]
    assert all(row["entity_id"] == 1 for row in rows)
