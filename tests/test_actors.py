import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.actors import (
    SCHEMA_SQL,
    actors_report,
    authorize,
    deactivate_actor,
    get_actor,
    list_actors,
    reactivate_actor,
    register_actor,
    set_actor_role,
    set_strict_mode,
    strict_mode,
)
from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def _staff(conn: sqlite3.Connection) -> None:
    register_actor(conn, ACTOR, name="ada-admin", role="admin")
    register_actor(conn, ACTOR, name="oliver-operator", role="operator")
    register_actor(conn, ACTOR, name="vera-viewer", role="viewer")


def test_register_get_and_list(conn: sqlite3.Connection) -> None:
    created = register_actor(conn, ACTOR, name="ada-admin", role="admin")
    assert created["name"] == "ada-admin"
    assert created["role"] == "admin"
    assert created["active"] is True
    register_actor(conn, ACTOR, name="vera-viewer", role="viewer")
    assert get_actor(conn, "ada-admin") == created
    assert [row["name"] for row in list_actors(conn)] == ["ada-admin", "vera-viewer"]
    assert [row["name"] for row in list_actors(conn, role="viewer")] == ["vera-viewer"]


def test_register_refusals(conn: sqlite3.Connection) -> None:
    register_actor(conn, ACTOR, name="ada-admin", role="admin")
    with pytest.raises(ConflictError) as duplicate:
        register_actor(conn, ACTOR, name="ada-admin", role="viewer")
    assert duplicate.value.code == "duplicate_actor"
    with pytest.raises(ValidationError) as bad_role:
        register_actor(conn, ACTOR, name="mallory", role="superuser")
    assert bad_role.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as blank:
        register_actor(conn, ACTOR, name="  ", role="viewer")
    assert blank.value.code == "blank_field"
    with pytest.raises(NotFoundError) as missing:
        get_actor(conn, "nobody")
    assert missing.value.code == "actor_not_found"
    # Names match exactly, including case.
    register_actor(conn, ACTOR, name="ADA-ADMIN", role="viewer")
    assert get_actor(conn, "ADA-ADMIN")["role"] == "viewer"


def test_authorize_without_strict_mode_allows_everyone(conn: sqlite3.Connection) -> None:
    _staff(conn)
    assert strict_mode(conn) is False
    unknown = authorize(conn, "total-stranger", "admin")
    assert unknown == {
        "actor": "total-stranger",
        "action": "admin",
        "allowed": True,
        "strict_mode": False,
        "role": None,
    }
    viewer = authorize(conn, "vera-viewer", "write")
    assert viewer["allowed"] is True
    assert viewer["role"] == "viewer"
    with pytest.raises(ValidationError) as bad_action:
        authorize(conn, "ada-admin", "delete-everything")
    assert bad_action.value.code == "invalid_choice"


def test_strict_mode_role_matrix(conn: sqlite3.Connection) -> None:
    _staff(conn)
    assert set_strict_mode(conn, "ada-admin", True) == {"strict_mode": True}
    assert strict_mode(conn) is True
    for action in ("read", "write", "admin"):
        decision = authorize(conn, "ada-admin", action)
        assert decision["allowed"] is True
        assert decision["strict_mode"] is True
        assert decision["role"] == "admin"
    assert authorize(conn, "oliver-operator", "read")["allowed"] is True
    assert authorize(conn, "oliver-operator", "write")["allowed"] is True
    with pytest.raises(StateError) as operator_admin:
        authorize(conn, "oliver-operator", "admin")
    assert operator_admin.value.code == "insufficient_role"
    assert authorize(conn, "vera-viewer", "read")["allowed"] is True
    for action in ("write", "admin"):
        with pytest.raises(StateError) as viewer_write:
            authorize(conn, "vera-viewer", action)
        assert viewer_write.value.code == "insufficient_role"
    with pytest.raises(StateError) as unknown:
        authorize(conn, "total-stranger", "read")
    assert unknown.value.code == "unknown_actor"


def test_strict_mode_refuses_deactivated_actor(conn: sqlite3.Connection) -> None:
    _staff(conn)
    set_strict_mode(conn, "ada-admin", True)
    deactivate_actor(conn, "ada-admin", "oliver-operator")
    with pytest.raises(StateError) as refused:
        authorize(conn, "oliver-operator", "read")
    assert refused.value.code == "unknown_actor"
    reactivate_actor(conn, "ada-admin", "oliver-operator")
    assert authorize(conn, "oliver-operator", "write")["allowed"] is True


def test_last_active_admin_is_protected(conn: sqlite3.Connection) -> None:
    _staff(conn)
    with pytest.raises(StateError) as deactivate:
        deactivate_actor(conn, ACTOR, "ada-admin")
    assert deactivate.value.code == "last_admin"
    with pytest.raises(StateError) as demote:
        set_actor_role(conn, ACTOR, "ada-admin", "operator")
    assert demote.value.code == "last_admin"
    # A second active admin lifts the protection for both operations.
    register_actor(conn, ACTOR, name="grace-admin", role="admin")
    assert deactivate_actor(conn, ACTOR, "grace-admin")["active"] is False
    reactivate_actor(conn, ACTOR, "grace-admin")
    assert set_actor_role(conn, ACTOR, "ada-admin", "operator")["role"] == "operator"
    # Grace is now the last active admin and is protected again.
    with pytest.raises(StateError) as last:
        deactivate_actor(conn, ACTOR, "grace-admin")
    assert last.value.code == "last_admin"


def test_deactivate_and_reactivate_transitions(conn: sqlite3.Connection) -> None:
    _staff(conn)
    assert deactivate_actor(conn, ACTOR, "vera-viewer")["active"] is False
    with pytest.raises(StateError) as again:
        deactivate_actor(conn, ACTOR, "vera-viewer")
    assert again.value.code == "actor_inactive"
    assert [row["name"] for row in list_actors(conn, active_only=True)] == [
        "ada-admin",
        "oliver-operator",
    ]
    assert reactivate_actor(conn, ACTOR, "vera-viewer")["active"] is True
    with pytest.raises(StateError) as active:
        reactivate_actor(conn, ACTOR, "vera-viewer")
    assert active.value.code == "actor_active"


def test_set_strict_mode_requires_admin_once_one_exists(conn: sqlite3.Connection) -> None:
    _staff(conn)
    for caller in ("oliver-operator", "vera-viewer", "total-stranger"):
        with pytest.raises(StateError) as refused:
            set_strict_mode(conn, caller, True)
        assert refused.value.code == "insufficient_role"
    assert strict_mode(conn) is False
    set_strict_mode(conn, "ada-admin", True)
    with pytest.raises(StateError) as refused_off:
        set_strict_mode(conn, "oliver-operator", False)
    assert refused_off.value.code == "insufficient_role"
    assert set_strict_mode(conn, "ada-admin", False) == {"strict_mode": False}
    assert authorize(conn, "total-stranger", "admin")["allowed"] is True


def test_strict_mode_cannot_enable_without_active_admin(conn: sqlite3.Connection) -> None:
    register_actor(conn, ACTOR, name="oliver-operator", role="operator")
    with pytest.raises(StateError) as refused:
        set_strict_mode(conn, "oliver-operator", True)
    assert refused.value.code == "no_active_admin"
    assert strict_mode(conn) is False
    # Disabling (a no-op) stays allowed in bootstrap so state can be repaired.
    assert set_strict_mode(conn, "anyone", False) == {"strict_mode": False}


def test_actors_report(conn: sqlite3.Connection) -> None:
    _staff(conn)
    register_actor(conn, ACTOR, name="grace-admin", role="admin")
    deactivate_actor(conn, ACTOR, "vera-viewer")
    set_strict_mode(conn, "ada-admin", True)
    assert actors_report(conn) == {
        "strict_mode": True,
        "total": 4,
        "active": 3,
        "inactive": 1,
        "by_role": {
            "admin": {"active": 2, "inactive": 0, "total": 2},
            "operator": {"active": 1, "inactive": 0, "total": 1},
            "viewer": {"active": 0, "inactive": 1, "total": 1},
        },
    }


def test_empty_report_is_zero_filled(conn: sqlite3.Connection) -> None:
    report = actors_report(conn)
    assert report["strict_mode"] is False
    assert report["total"] == 0
    assert report["by_role"] == {
        "admin": {"active": 0, "inactive": 0, "total": 0},
        "operator": {"active": 0, "inactive": 0, "total": 0},
        "viewer": {"active": 0, "inactive": 0, "total": 0},
    }


def test_mutations_are_audited_under_the_caller(conn: sqlite3.Connection) -> None:
    _staff(conn)
    set_actor_role(conn, "ada-admin", "vera-viewer", "operator")
    deactivate_actor(conn, "ada-admin", "vera-viewer")
    reactivate_actor(conn, "ada-admin", "vera-viewer")
    set_strict_mode(conn, "ada-admin", True)
    rows = conn.execute(
        "SELECT actor, action, entity, detail FROM audit_log ORDER BY id"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        (ACTOR, "register", "actor"),
        (ACTOR, "register", "actor"),
        (ACTOR, "register", "actor"),
        ("ada-admin", "set_role", "actor"),
        ("ada-admin", "deactivate", "actor"),
        ("ada-admin", "reactivate", "actor"),
        ("ada-admin", "strict_mode", "actor_settings"),
    ]
    assert rows[3][3] == "vera-viewer: viewer->operator"
    assert rows[6][3] == "enabled"
