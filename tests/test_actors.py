import sqlite3
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from harborlog.actors import (
    actors_report,
    authorize,
    clear_actor_token,
    deactivate_actor,
    get_actor,
    list_actors,
    reactivate_actor,
    register_actor,
    set_actor_role,
    set_actor_token,
    set_strict_mode,
    strict_mode,
)
from harborlog.cli import main as cli_main
from harborlog.errors import ConflictError, NotFoundError, StateError, ValidationError
from harborlog.store import connect
from tests.conftest import ACTOR


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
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
        "authenticated": False,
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
        "tokens_set": 0,
        "tokens_expired": 0,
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


def test_token_set_verify_wrong_and_missing(conn: sqlite3.Connection) -> None:
    phrase = "correct horse battery"
    other_phrase = "wrong horse battery!"
    fresh_phrase = "a brand new phrase"
    _staff(conn)
    updated = set_actor_token(conn, "ada-admin", "oliver-operator", phrase)
    assert updated["token_set"] is True
    assert "token_hash" not in updated
    assert get_actor(conn, "oliver-operator")["token_set"] is True
    assert get_actor(conn, "ada-admin")["token_set"] is False
    # Only the hash is stored, never the token itself.
    stored = conn.execute(
        "SELECT token_hash FROM actors WHERE name = 'oliver-operator'"
    ).fetchone()[0]
    assert stored is not None and len(stored) == 64
    assert "correct" not in stored
    set_strict_mode(conn, "ada-admin", True)
    with pytest.raises(StateError) as missing:
        authorize(conn, "oliver-operator", "write")
    assert missing.value.code == "actor_token_required"
    with pytest.raises(StateError) as wrong:
        authorize(conn, "oliver-operator", "write", token=other_phrase)
    assert wrong.value.code == "actor_token_invalid"
    decision = authorize(conn, "oliver-operator", "write", token=phrase)
    assert decision["allowed"] is True
    assert decision["authenticated"] is True
    # Rotation: the old token stops working immediately.
    set_actor_token(conn, "ada-admin", "oliver-operator", fresh_phrase)
    with pytest.raises(StateError) as rotated:
        authorize(conn, "oliver-operator", "write", token=phrase)
    assert rotated.value.code == "actor_token_invalid"
    assert authorize(conn, "oliver-operator", "write", token=fresh_phrase)["authenticated"] is True
    assert actors_report(conn)["tokens_set"] == 1


def test_actor_without_token_keeps_claimed_name_behaviour(
    conn: sqlite3.Connection,
) -> None:
    phrase = "correct horse battery"
    _staff(conn)
    set_actor_token(conn, "ada-admin", "oliver-operator", phrase)
    set_strict_mode(conn, "ada-admin", True)
    # Legacy actors (no token) still authorize on the claimed name alone,
    # and the decision says plainly that nobody was authenticated.
    decision = authorize(conn, "vera-viewer", "read")
    assert decision["allowed"] is True
    assert decision["authenticated"] is False
    # A token presented for a tokenless actor is ignored, not an error.
    assert authorize(conn, "vera-viewer", "read", token=phrase)["authenticated"] is False


def test_token_not_required_until_strict_mode(conn: sqlite3.Connection) -> None:
    _staff(conn)
    set_actor_token(conn, "ada-admin", "oliver-operator", "correct horse battery")
    decision = authorize(conn, "oliver-operator", "admin")
    assert decision["allowed"] is True
    assert decision["authenticated"] is False


def test_set_token_refusals_and_audit(conn: sqlite3.Connection) -> None:
    _staff(conn)
    with pytest.raises(ValidationError) as short:
        set_actor_token(conn, "ada-admin", "oliver-operator", "too-short")
    assert short.value.code == "invalid_token"
    with pytest.raises(NotFoundError) as missing:
        set_actor_token(conn, "ada-admin", "nobody", "correct horse battery")
    assert missing.value.code == "actor_not_found"
    set_actor_token(conn, "ada-admin", "oliver-operator", "correct horse battery")
    rows = conn.execute(
        "SELECT actor, action, entity, detail FROM audit_log WHERE action = 'set_token'"
    ).fetchall()
    assert [(row[0], row[1], row[2], row[3]) for row in rows] == [
        ("ada-admin", "set_token", "actor", "oliver-operator")
    ]


def test_token_expiry_boundary_and_report(conn: sqlite3.Connection) -> None:
    phrase = "correct horse battery"
    expiry = "2027-01-31"
    _staff(conn)
    updated = set_actor_token(
        conn,
        "ada-admin",
        "oliver-operator",
        phrase,
        expires_on=expiry,
        today=date(2027, 1, 1),
    )
    assert updated["token_set"] is True
    assert updated["token_expires_on"] == expiry
    assert get_actor(conn, "ada-admin")["token_expires_on"] is None
    set_strict_mode(conn, "ada-admin", True)
    # Valid through the expiry date itself, expired the day after --
    # with its own code whether the right token is presented or not.
    decision = authorize(conn, "oliver-operator", "write", token=phrase, today=date(2027, 1, 31))
    assert decision["authenticated"] is True
    for presented in (phrase, None):
        with pytest.raises(StateError) as expired:
            authorize(conn, "oliver-operator", "write", token=presented, today=date(2027, 2, 1))
        assert expired.value.code == "actor_token_expired"
        assert expired.value.exit_status == 1
    assert actors_report(conn, today=date(2027, 1, 31))["tokens_expired"] == 0
    report = actors_report(conn, today=date(2027, 2, 1))
    assert report["tokens_set"] == 1
    assert report["tokens_expired"] == 1


def test_token_rotation_replaces_and_clears_expiry(conn: sqlite3.Connection) -> None:
    old_phrase = "correct horse battery"
    new_phrase = "a brand new phrase"
    _staff(conn)
    set_actor_token(
        conn,
        "ada-admin",
        "oliver-operator",
        "correct horse battery",
        expires_on="2027-01-31",
        today=date(2027, 1, 1),
    )
    # Rotating without an expiry clears the old deadline instead of
    # inheriting it; the old token stops working at once.
    rotated = set_actor_token(
        conn, "ada-admin", "oliver-operator", "a brand new phrase", today=date(2027, 1, 15)
    )
    assert rotated["token_expires_on"] is None
    set_strict_mode(conn, "ada-admin", True)
    with pytest.raises(StateError) as old:
        authorize(
            conn,
            "oliver-operator",
            "write",
            token=old_phrase,
            today=date(2027, 3, 1),
        )
    assert old.value.code == "actor_token_invalid"
    assert (
        authorize(
            conn,
            "oliver-operator",
            "write",
            token=new_phrase,
            today=date(2027, 3, 1),
        )["authenticated"]
        is True
    )
    # Rotating with a new expiry replaces it and audits the date only.
    set_actor_token(
        conn,
        "ada-admin",
        "oliver-operator",
        "third phrase here",
        expires_on="2027-06-30",
        today=date(2027, 3, 1),
    )
    rows = conn.execute(
        "SELECT detail FROM audit_log WHERE action = 'set_token' ORDER BY id"
    ).fetchall()
    assert [row[0] for row in rows] == [
        "oliver-operator expires_on=2027-01-31",
        "oliver-operator",
        "oliver-operator expires_on=2027-06-30",
    ]


def test_clear_token_and_refusals(conn: sqlite3.Connection) -> None:
    _staff(conn)
    with pytest.raises(StateError) as unset:
        clear_actor_token(conn, "ada-admin", "oliver-operator")
    assert unset.value.code == "actor_token_not_set"
    with pytest.raises(NotFoundError) as missing:
        clear_actor_token(conn, "ada-admin", "nobody")
    assert missing.value.code == "actor_not_found"
    set_actor_token(
        conn,
        "ada-admin",
        "oliver-operator",
        "correct horse battery",
        expires_on="2027-01-31",
        today=date(2027, 1, 1),
    )
    cleared = clear_actor_token(conn, "ada-admin", "oliver-operator")
    assert cleared["token_set"] is False
    assert cleared["token_expires_on"] is None
    stored = conn.execute(
        "SELECT token_hash, token_expires_on FROM actors WHERE name = 'oliver-operator'"
    ).fetchone()
    assert tuple(stored) == (None, None)
    # Back to claimed-name behaviour in strict mode, unauthenticated.
    set_strict_mode(conn, "ada-admin", True)
    decision = authorize(conn, "oliver-operator", "write", today=date(2027, 2, 1))
    assert decision["allowed"] is True
    assert decision["authenticated"] is False
    assert actors_report(conn, today=date(2027, 2, 1))["tokens_set"] == 0
    rows = conn.execute(
        "SELECT actor, action, entity, detail FROM audit_log WHERE action = 'clear_token'"
    ).fetchall()
    assert [(row[0], row[1], row[2], row[3]) for row in rows] == [
        ("ada-admin", "clear_token", "actor", "oliver-operator")
    ]


def test_set_token_expiry_refusals(conn: sqlite3.Connection) -> None:
    _staff(conn)
    with pytest.raises(ValidationError) as past:
        set_actor_token(
            conn,
            "ada-admin",
            "oliver-operator",
            "correct horse battery",
            expires_on="2026-12-31",
            today=date(2027, 1, 1),
        )
    assert past.value.code == "invalid_token_expiry"
    assert past.value.exit_status == 2
    with pytest.raises(ValidationError) as malformed:
        set_actor_token(
            conn,
            "ada-admin",
            "oliver-operator",
            "correct horse battery",
            expires_on="31/01/2027",
            today=date(2027, 1, 1),
        )
    assert malformed.value.code == "invalid_date"
    # Expiring today is allowed: the token is valid through today.
    expiry = "2027-01-01"
    updated = set_actor_token(
        conn,
        "ada-admin",
        "oliver-operator",
        "correct horse battery",
        expires_on=expiry,
        today=date(2027, 1, 1),
    )
    assert updated["token_expires_on"] == expiry
    # A refused rotation leaves the previous token and expiry intact.
    with pytest.raises(ValidationError):
        set_actor_token(
            conn,
            "ada-admin",
            "oliver-operator",
            "a brand new phrase",
            expires_on="2026-01-01",
            today=date(2027, 1, 1),
        )
    assert get_actor(conn, "oliver-operator")["token_expires_on"] == expiry


@pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")
def test_cli_token_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "marina.db")
    monkeypatch.delenv("MOORWISE_ACTOR_TOKEN", raising=False)

    def run(*argv: str) -> int:
        return cli_main(["--db", db, *argv])

    def token_file(token: str) -> str:
        # set-token reads the new token from a private file, never argv.
        path = tmp_path / "new-token"
        path.write_text(token + "\n", encoding="utf-8")
        path.chmod(0o600)
        return str(path)

    assert run("init") == 0
    assert run("actor", "register", "--name", "ada-admin", "--role", "admin") == 0
    assert run("actor", "register", "--name", "oliver", "--role", "operator") == 0
    # The old --token flag put the secret on argv (shell history,
    # process list); it is an unknown-argument exit 2 now.
    with pytest.raises(SystemExit) as exit_info:
        run("actor", "set-token", "--name", "oliver", "--token", "correct horse battery")
    assert exit_info.value.code == 2
    capsys.readouterr()
    # A group/other-readable or missing token file is a typed exit 2,
    # and the token value is never echoed.
    loose = tmp_path / "loose-token"
    loose.write_text("correct horse battery\n", encoding="utf-8")
    loose.chmod(0o644)
    assert run("actor", "set-token", "--name", "oliver", "--token-file", str(loose)) == 2
    err = capsys.readouterr().err
    assert "actor_token_file_permissions" in err
    assert "correct horse battery" not in err
    assert run("actor", "set-token", "--name", "oliver", "--token-file", str(tmp_path / "no")) == 2
    assert "actor_token_file_unusable" in capsys.readouterr().err
    assert (
        run(
            "actor",
            "set-token",
            "--name",
            "oliver",
            "--token-file",
            token_file("correct horse battery"),
        )
        == 0
    )
    assert run("--actor", "ada-admin", "actor", "strict", "on") == 0
    # Missing and wrong tokens are refused; the right one works. The
    # token is never accepted on argv (shell history, process list):
    # the old flag is an unknown-argument exit 2 now.
    assert run("--actor", "oliver", "actor", "list") == 1
    with pytest.raises(SystemExit) as exit_info:
        run("--actor", "oliver", "--actor-token", "correct horse battery", "actor", "list")
    assert exit_info.value.code == 2
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", "wrong horse battery!")
    assert run("--actor", "oliver", "actor", "list") == 1
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", "correct horse battery")
    assert run("--actor", "oliver", "actor", "list") == 0
    monkeypatch.delenv("MOORWISE_ACTOR_TOKEN")
    # Tokenless admin keeps the claimed-name behaviour.
    assert run("--actor", "ada-admin", "actor", "list") == 0
    # set-token is an admin action in strict mode: an operator cannot do it,
    # even authenticated.
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", "correct horse battery")
    assert (
        run(
            "--actor",
            "oliver",
            "actor",
            "set-token",
            "--name",
            "oliver",
            "--token-file",
            token_file("a brand new phrase"),
        )
        == 1
    )
    monkeypatch.delenv("MOORWISE_ACTOR_TOKEN")
    # Rotation with an expiry: the old token dies at once, the new one
    # works; a past expiry is unusable input (exit 2).
    assert (
        run(
            "--actor",
            "ada-admin",
            "actor",
            "set-token",
            "--name",
            "oliver",
            "--token-file",
            token_file("a brand new phrase"),
            "--expires-on",
            "2999-01-01",
        )
        == 0
    )
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", "correct horse battery")
    assert run("--actor", "oliver", "actor", "list") == 1
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", "a brand new phrase")
    assert run("--actor", "oliver", "actor", "list") == 0
    monkeypatch.delenv("MOORWISE_ACTOR_TOKEN")
    assert (
        run(
            "--actor",
            "ada-admin",
            "actor",
            "set-token",
            "--name",
            "oliver",
            "--token-file",
            token_file("third phrase here"),
            "--expires-on",
            "2000-01-01",
        )
        == 2
    )
    # clear-token is admin-only too; afterwards the claimed name works
    # again, and clearing a second time is a state refusal (exit 1).
    monkeypatch.setenv("MOORWISE_ACTOR_TOKEN", "a brand new phrase")
    assert (
        run(
            "--actor",
            "oliver",
            "actor",
            "clear-token",
            "--name",
            "oliver",
        )
        == 1
    )
    monkeypatch.delenv("MOORWISE_ACTOR_TOKEN")
    assert run("--actor", "ada-admin", "actor", "clear-token", "--name", "oliver") == 0
    assert run("--actor", "oliver", "actor", "list") == 0
    assert run("--actor", "ada-admin", "actor", "clear-token", "--name", "oliver") == 1
