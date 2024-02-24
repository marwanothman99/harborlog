import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from moorwise.storm import (
    SCHEMA_SQL,
    add_action,
    complete_action,
    create_event,
    generate_actions,
    get_action,
    get_event,
    list_actions,
    list_events,
    skip_action,
    storm_readiness,
    storm_report,
    transition_event,
)

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    for index in (1, 2, 3):
        create_vessel(
            connection,
            ACTOR,
            customer_id=1,
            name=f"Boat {index}",
            registration=f"REG-{index}",
            length_cm=1000,
            beam_cm=350,
            draft_cm=180,
        )
    yield connection
    connection.close()


def make_event(conn: sqlite3.Connection, category: int = 4) -> int:
    event = create_event(
        conn,
        ACTOR,
        name="Hurricane Ada",
        forecast_landfall="2027-09-10",
        category=category,
    )
    return int(str(event["id"]))


def test_create_event_validates_input(conn: sqlite3.Connection) -> None:
    event = create_event(conn, ACTOR, name="  Gale  ", forecast_landfall="2027-09-10", category=0)
    assert event["name"] == "Gale"
    assert event["status"] == "watch"
    assert event["category"] == 0
    for category in (-1, 6, True):
        with pytest.raises(ValidationError) as excinfo:
            create_event(
                conn,
                ACTOR,
                name="Bad",
                forecast_landfall="2027-09-10",
                category=category,  # type: ignore[arg-type]
            )
        assert excinfo.value.code == "invalid_category"
    with pytest.raises(ValidationError) as excinfo:
        create_event(conn, ACTOR, name="Bad", forecast_landfall="10/09/2027", category=1)
    assert excinfo.value.code == "invalid_date"
    with pytest.raises(ValidationError):
        create_event(conn, ACTOR, name="  ", forecast_landfall="2027-09-10", category=1)
    with pytest.raises(NotFoundError) as excinfo:
        get_event(conn, 99)
    assert excinfo.value.code == "storm_event_not_found"


def test_event_transitions(conn: sqlite3.Connection) -> None:
    event_id = make_event(conn)
    assert transition_event(conn, ACTOR, event_id, "warning")["status"] == "warning"
    # A weakening forecast may drop back to watch.
    assert transition_event(conn, ACTOR, event_id, "watch")["status"] == "watch"
    assert transition_event(conn, ACTOR, event_id, "passed")["status"] == "passed"
    with pytest.raises(StateError) as excinfo:
        transition_event(conn, ACTOR, event_id, "warning")
    assert excinfo.value.code == "invalid_storm_event_transition"
    other = make_event(conn, category=1)
    assert transition_event(conn, ACTOR, other, "cancelled")["status"] == "cancelled"
    with pytest.raises(StateError):
        transition_event(conn, ACTOR, other, "watch")
    with pytest.raises(ValidationError):
        transition_event(conn, ACTOR, other, "landed")
    assert [e["id"] for e in list_events(conn, status="passed")] == [event_id]
    assert [e["id"] for e in list_events(conn)] == [event_id, other]


def test_add_action_rules(conn: sqlite3.Connection) -> None:
    event_id = make_event(conn)
    action = add_action(
        conn, ACTOR, event_id=event_id, vessel_id=1, action="remove_canvas", priority=3
    )
    assert action["status"] == "pending"
    assert action["completed_at"] is None
    assert action["vessel_name"] == "Boat 1"
    assert action["event_name"] == "Hurricane Ada"
    with pytest.raises(ConflictError) as excinfo:
        add_action(
            conn,
            ACTOR,
            event_id=event_id,
            vessel_id=1,
            action="remove_canvas",
            priority=1,
        )
    assert excinfo.value.code == "duplicate_storm_action"
    # A different action for the same vessel is fine.
    add_action(conn, ACTOR, event_id=event_id, vessel_id=1, action="relocate", priority=5)
    for priority in (0, 6, False):
        with pytest.raises(ValidationError) as excinfo:
            add_action(
                conn,
                ACTOR,
                event_id=event_id,
                vessel_id=2,
                action="haul_out",
                priority=priority,  # type: ignore[arg-type]
            )
        assert excinfo.value.code == "invalid_priority"
    with pytest.raises(ValidationError):
        add_action(conn, ACTOR, event_id=event_id, vessel_id=2, action="pray", priority=1)
    conn.execute("UPDATE vessels SET status = 'sold' WHERE id = 2")
    with pytest.raises(StateError) as excinfo:
        add_action(conn, ACTOR, event_id=event_id, vessel_id=2, action="haul_out", priority=1)
    assert excinfo.value.code == "vessel_not_active"
    with pytest.raises(NotFoundError):
        add_action(conn, ACTOR, event_id=event_id, vessel_id=99, action="haul_out", priority=1)
    transition_event(conn, ACTOR, event_id, "passed")
    with pytest.raises(StateError) as excinfo:
        add_action(conn, ACTOR, event_id=event_id, vessel_id=3, action="haul_out", priority=1)
    assert excinfo.value.code == "storm_event_closed"


def test_complete_and_skip_action(conn: sqlite3.Connection) -> None:
    event_id = make_event(conn)
    first = add_action(conn, ACTOR, event_id=event_id, vessel_id=1, action="haul_out", priority=1)
    second = add_action(conn, ACTOR, event_id=event_id, vessel_id=2, action="haul_out", priority=1)
    done = complete_action(conn, ACTOR, int(str(first["id"])))
    assert done["status"] == "done"
    assert done["completed_at"] is not None
    skipped = skip_action(conn, ACTOR, int(str(second["id"])))
    assert skipped["status"] == "skipped"
    assert skipped["completed_at"] is None
    with pytest.raises(StateError) as excinfo:
        complete_action(conn, ACTOR, int(str(first["id"])))
    assert excinfo.value.code == "invalid_storm_action_transition"
    with pytest.raises(StateError):
        skip_action(conn, ACTOR, int(str(second["id"])))
    with pytest.raises(NotFoundError) as excinfo:
        get_action(conn, 99)
    assert excinfo.value.code == "storm_action_not_found"
    assert [a["id"] for a in list_actions(conn, event_id=event_id, status="done")] == [first["id"]]


def test_generate_actions_major_storm_idempotent(conn: sqlite3.Connection) -> None:
    event_id = make_event(conn, category=3)
    conn.execute("UPDATE vessels SET status = 'removed' WHERE id = 3")
    result = generate_actions(conn, ACTOR, event_id)
    assert result == {
        "event_id": event_id,
        "category": 3,
        "action": "haul_out",
        "priority": 1,
        "created": 2,
        "total": 2,
    }
    again = generate_actions(conn, ACTOR, event_id)
    assert again["created"] == 0
    assert again["total"] == 2
    actions = list_actions(conn, event_id=event_id)
    assert [(a["vessel_id"], a["action"], a["priority"]) for a in actions] == [
        (1, "haul_out", 1),
        (2, "haul_out", 1),
    ]
    # A vessel arriving later is picked up by the next run only.
    create_vessel(
        conn,
        ACTOR,
        customer_id=1,
        name="Boat 4",
        registration="REG-4",
        length_cm=900,
        beam_cm=300,
        draft_cm=150,
    )
    third = generate_actions(conn, ACTOR, event_id)
    assert third["created"] == 1
    assert third["total"] == 3


def test_generate_actions_minor_storm(conn: sqlite3.Connection) -> None:
    event_id = make_event(conn, category=2)
    result = generate_actions(conn, ACTOR, event_id)
    assert result["action"] == "secure_lines"
    assert result["priority"] == 2
    assert result["created"] == 3
    # A manually added secure_lines row is not duplicated by generation.
    other = make_event(conn, category=0)
    add_action(conn, ACTOR, event_id=other, vessel_id=1, action="secure_lines", priority=4)
    manual = generate_actions(conn, ACTOR, other)
    assert manual["created"] == 2
    assert manual["total"] == 3
    kept = [a for a in list_actions(conn, event_id=other) if a["vessel_id"] == 1]
    assert kept[0]["priority"] == 4
    transition_event(conn, ACTOR, other, "cancelled")
    with pytest.raises(StateError) as excinfo:
        generate_actions(conn, ACTOR, other)
    assert excinfo.value.code == "storm_event_closed"


def test_readiness_basis_points_and_pending(conn: sqlite3.Connection) -> None:
    event_id = make_event(conn)
    empty = storm_readiness(conn, event_id)
    assert empty["total_actions"] == 0
    assert empty["readiness_basis_points"] == 10000
    assert empty["pending_by_priority"] == {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
    generate_actions(conn, ACTOR, event_id)
    add_action(conn, ACTOR, event_id=event_id, vessel_id=1, action="remove_canvas", priority=3)
    actions = list_actions(conn, event_id=event_id)
    complete_action(conn, ACTOR, int(str(actions[0]["id"])))
    skip_action(conn, ACTOR, int(str(actions[1]["id"])))
    readiness = storm_readiness(conn, event_id)
    # 1 done of 4 total; the skipped action stays in the denominator.
    assert readiness["total_actions"] == 4
    assert readiness["done_actions"] == 1
    assert readiness["skipped_actions"] == 1
    assert readiness["pending_actions"] == 2
    assert readiness["readiness_basis_points"] == 2500
    assert readiness["pending_by_priority"] == {
        "1": 1,
        "2": 0,
        "3": 1,
        "4": 0,
        "5": 0,
    }
    with pytest.raises(NotFoundError):
        storm_readiness(conn, 99)


def test_report_and_audit(conn: sqlite3.Connection) -> None:
    major = make_event(conn, category=5)
    generate_actions(conn, ACTOR, major)
    actions = list_actions(conn, event_id=major)
    complete_action(conn, ACTOR, int(str(actions[0]["id"])))
    minor = create_event(conn, ACTOR, name="Gale", forecast_landfall="2027-08-01", category=1)
    generate_actions(conn, ACTOR, int(str(minor["id"])))
    transition_event(conn, ACTOR, int(str(minor["id"])), "passed")

    report = storm_report(conn)
    # Soonest landfall first; only the live major storm counts as pending.
    assert [e["name"] for e in report["events"]] == ["Gale", "Hurricane Ada"]  # type: ignore[union-attr]
    assert report["live_events"] == 1
    assert report["pending_actions"] == 2
    major_entry = report["events"][1]  # type: ignore[index]
    assert major_entry["readiness"]["readiness_basis_points"] == 3333

    audit_rows = conn.execute(
        "SELECT action, entity FROM audit_log WHERE entity LIKE 'storm%' ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1]) for row in audit_rows] == [
        ("create", "storm_event"),
        ("generate", "storm_event"),
        ("done", "storm_action"),
        ("create", "storm_event"),
        ("generate", "storm_event"),
        ("status", "storm_event"),
    ]
