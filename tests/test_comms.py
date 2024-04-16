import sqlite3
from collections.abc import Iterator
from datetime import date, datetime

import pytest

from moorwise.comms import (
    SCHEMA_SQL,
    comms_report,
    due_follow_ups,
    get_comm,
    get_preference,
    list_comms,
    log_comm,
    mark_done,
    set_preference,
)
from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    create_customer(connection, ACTOR, name="Ada", email="ada@example.com")
    create_customer(connection, ACTOR, name="Ben", email="ben@example.com")
    yield connection
    connection.close()


def log(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "customer_id": 1,
        "channel": "email",
        "direction": "outbound",
        "subject": "Berth renewal",
        "occurred_at": "2027-03-01T09:30",
    }
    fields.update(overrides)
    return log_comm(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_log_and_get(conn: sqlite3.Connection) -> None:
    comm = log(conn, body="Sent the renewal terms.", follow_up_on="2027-03-08")
    assert comm["id"] == 1
    assert comm["customer_name"] == "Ada"
    assert comm["status"] == "open"
    assert comm["follow_up_on"] == "2027-03-08"
    assert get_comm(conn, 1) == comm
    bare = log(conn, channel="phone", direction="inbound", subject="Called about power")
    assert bare["body"] == ""
    assert bare["follow_up_on"] is None


def test_log_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as exc:
        log(conn, channel="pigeon")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError):
        log(conn, direction="sideways")
    with pytest.raises(ValidationError) as exc:
        log(conn, subject="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        log(conn, occurred_at="2027-03-01 09:30")
    assert exc.value.code == "invalid_datetime"
    with pytest.raises(ValidationError) as exc:
        log(conn, follow_up_on="2027-02-28")
    assert exc.value.code == "follow_up_before_occurred"
    # A follow-up on the day itself is fine.
    assert log(conn, follow_up_on="2027-03-01")["follow_up_on"] == "2027-03-01"
    with pytest.raises(NotFoundError) as exc:
        log(conn, customer_id=99)
    assert exc.value.code == "customer_not_found"
    assert len(list_comms(conn)) == 1


def test_list_filters_newest_first(conn: sqlite3.Connection) -> None:
    log(conn, subject="First", occurred_at="2027-03-01T09:00")
    log(conn, subject="Second", occurred_at="2027-03-03T09:00", channel="sms")
    log(
        conn,
        subject="Third",
        occurred_at="2027-03-02T09:00",
        customer_id=2,
        direction="inbound",
    )
    assert [c["subject"] for c in list_comms(conn)] == ["Second", "Third", "First"]
    assert [c["subject"] for c in list_comms(conn, customer_id=2)] == ["Third"]
    assert [c["subject"] for c in list_comms(conn, channel="sms")] == ["Second"]
    assert [c["subject"] for c in list_comms(conn, direction="inbound")] == ["Third"]
    assert len(list_comms(conn, status="open")) == 3
    assert list_comms(conn, status="done") == []
    with pytest.raises(ValidationError):
        list_comms(conn, status="pending")


def test_mark_done_once(conn: sqlite3.Connection) -> None:
    log(conn, follow_up_on="2027-03-08")
    assert mark_done(conn, ACTOR, 1)["status"] == "done"
    with pytest.raises(StateError) as exc:
        mark_done(conn, ACTOR, 1)
    assert exc.value.code == "comm_already_done"
    with pytest.raises(NotFoundError) as exc:
        mark_done(conn, ACTOR, 99)
    assert exc.value.code == "comm_not_found"


def test_due_follow_ups(conn: sqlite3.Connection) -> None:
    log(conn, subject="Overdue", follow_up_on="2027-03-05")
    log(conn, subject="Due today", follow_up_on="2027-03-10")
    log(conn, subject="Future", follow_up_on="2027-03-20")
    log(conn, subject="No follow-up")
    done = log(conn, subject="Done already", follow_up_on="2027-03-01")
    mark_done(conn, ACTOR, int(done["id"]))  # type: ignore[arg-type]
    due = due_follow_ups(conn, date(2027, 3, 10))
    assert [c["subject"] for c in due] == ["Overdue", "Due today"]
    assert due_follow_ups(conn, date(2027, 3, 4)) == []
    with pytest.raises(ValidationError):
        due_follow_ups(conn, datetime(2027, 3, 10, 9, 0))


def test_preference_default_is_explicit_opt_out(conn: sqlite3.Connection) -> None:
    preference = get_preference(conn, 1)
    assert preference == {
        "customer_id": 1,
        "preferred_channel": "email",
        "marketing_opt_in": False,
        "updated_at": None,
        "is_default": True,
    }
    with pytest.raises(NotFoundError):
        get_preference(conn, 99)


def test_set_preference_upserts(conn: sqlite3.Connection) -> None:
    saved = set_preference(conn, ACTOR, 1, preferred_channel="sms", marketing_opt_in=True)
    assert saved["preferred_channel"] == "sms"
    assert saved["marketing_opt_in"] is True
    assert saved["is_default"] is False
    assert saved["updated_at"] is not None
    changed = set_preference(conn, ACTOR, 1, preferred_channel="letter", marketing_opt_in=False)
    assert changed["preferred_channel"] == "letter"
    assert changed["marketing_opt_in"] is False
    assert get_preference(conn, 1) == changed
    # The other customer still has only the default.
    assert get_preference(conn, 2)["is_default"] is True
    with pytest.raises(ValidationError):
        set_preference(conn, ACTOR, 1, preferred_channel="pigeon", marketing_opt_in=True)
    with pytest.raises(ValidationError) as exc:
        set_preference(
            conn,
            ACTOR,
            1,
            preferred_channel="sms",
            marketing_opt_in=1,  # type: ignore[arg-type]
        )
    assert exc.value.code == "invalid_opt_in"
    with pytest.raises(NotFoundError):
        set_preference(conn, ACTOR, 99, preferred_channel="sms", marketing_opt_in=True)


def test_report_exact(conn: sqlite3.Connection) -> None:
    assert comms_report(conn, date(2027, 3, 10)) == {
        "total": 0,
        "by_channel": {"email": 0, "sms": 0, "phone": 0, "in_person": 0, "letter": 0},
        "by_direction": {"inbound": 0, "outbound": 0},
        "by_status": {"open": 0, "done": 0},
        "open_follow_ups": 0,
        "overdue_follow_ups": 0,
        "preferences_recorded": 0,
        "marketing_opt_ins": 0,
    }
    log(conn, subject="Overdue", follow_up_on="2027-03-05")
    log(conn, subject="Due today", channel="sms", follow_up_on="2027-03-10")
    log(conn, subject="Future", channel="phone", direction="inbound", follow_up_on="2027-03-20")
    done = log(conn, subject="Done", channel="letter", follow_up_on="2027-03-01")
    mark_done(conn, ACTOR, int(done["id"]))  # type: ignore[arg-type]
    set_preference(conn, ACTOR, 1, preferred_channel="sms", marketing_opt_in=True)
    set_preference(conn, ACTOR, 2, preferred_channel="email", marketing_opt_in=False)
    assert comms_report(conn, date(2027, 3, 10)) == {
        "total": 4,
        "by_channel": {"email": 1, "sms": 1, "phone": 1, "in_person": 0, "letter": 1},
        "by_direction": {"inbound": 1, "outbound": 3},
        "by_status": {"open": 3, "done": 1},
        "open_follow_ups": 3,
        "overdue_follow_ups": 1,
        "preferences_recorded": 2,
        "marketing_opt_ins": 1,
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    log(conn, follow_up_on="2027-03-08")
    mark_done(conn, ACTOR, 1)
    set_preference(conn, ACTOR, 1, preferred_channel="sms", marketing_opt_in=True)
    rows = conn.execute(
        "SELECT action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('comm', 'comm_preference') ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["entity"], row["entity_id"], row["detail"]) for row in rows] == [
        ("log", "comm", 1, "outbound/email"),
        ("done", "comm", 1, ""),
        ("set_preference", "comm_preference", 1, "sms/opted_in"),
    ]
