import sqlite3
from collections.abc import Iterator
from datetime import datetime

import pytest

from moorwise.errors import ConflictError, NotFoundError, StateError, ValidationError
from moorwise.fishing import (
    SCHEMA_SQL,
    check_permit,
    expire_permits,
    fishing_report,
    get_catch,
    get_permit,
    issue_permit,
    list_catches,
    list_permits,
    log_catch,
    revoke_permit,
)
from moorwise.registry import create_customer, set_customer_status
from moorwise.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    connection.executescript(SCHEMA_SQL)
    yield connection
    connection.close()


def seed(conn: sqlite3.Connection) -> None:
    create_customer(conn, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_customer(conn, ACTOR, name="Grace Hopper", email="grace@example.com")


def test_issue_windows_and_prices(conn: sqlite3.Connection) -> None:
    seed(conn)
    day = issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-01")
    assert day["starts_on"] == "2027-03-01"
    assert day["ends_on"] == "2027-03-02"
    assert day["price_cents"] == 1500
    assert day["status"] == "active"
    assert day["customer_name"] == "Ada Lovelace"
    week = issue_permit(conn, ACTOR, customer_id=2, permit_type="week", starts_on="2027-03-01")
    assert week["ends_on"] == "2027-03-08"
    assert week["price_cents"] == 6000
    season = issue_permit(conn, ACTOR, customer_id=1, permit_type="season", starts_on="2027-03-02")
    assert season["ends_on"] == "2027-05-31"
    assert season["price_cents"] == 25000
    assert [row["id"] for row in list_permits(conn)] == [1, 2, 3]
    assert [row["id"] for row in list_permits(conn, permit_type="week")] == [2]
    assert [row["id"] for row in list_permits(conn, customer_id=1)] == [1, 3]
    assert get_permit(conn, 2)["permit_type"] == "week"
    with pytest.raises(NotFoundError) as exc:
        get_permit(conn, 99)
    assert exc.value.code == "fishing_permit_not_found"


def test_issue_validation(conn: sqlite3.Connection) -> None:
    seed(conn)
    with pytest.raises(ValidationError) as exc:
        issue_permit(conn, ACTOR, customer_id=1, permit_type="month", starts_on="2027-03-01")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="01/03/2027")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        issue_permit(conn, ACTOR, customer_id=True, permit_type="day", starts_on="2027-03-01")
    assert exc.value.code == "invalid_integer"
    with pytest.raises(NotFoundError):
        issue_permit(conn, ACTOR, customer_id=99, permit_type="day", starts_on="2027-03-01")
    set_customer_status(conn, ACTOR, 2, "suspended")
    with pytest.raises(StateError) as exc:
        issue_permit(conn, ACTOR, customer_id=2, permit_type="day", starts_on="2027-03-01")
    assert exc.value.code == "customer_not_active"
    assert list_permits(conn) == []


def test_overlap_rules(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_permit(conn, ACTOR, customer_id=1, permit_type="week", starts_on="2027-03-01")
    # Overlapping the same customer's active permit is refused whole.
    with pytest.raises(ConflictError) as exc:
        issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-07")
    assert exc.value.code == "overlapping_fishing_permit"
    with pytest.raises(ConflictError):
        issue_permit(conn, ACTOR, customer_id=1, permit_type="season", starts_on="2027-02-15")
    assert len(list_permits(conn)) == 1
    # Adjacent is not overlapping: starting the day the week ends is fine.
    adjacent = issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-08")
    assert adjacent["ends_on"] == "2027-03-09"
    # Another customer may fish the same days.
    issue_permit(conn, ACTOR, customer_id=2, permit_type="week", starts_on="2027-03-01")
    # Revoking frees the window for a replacement permit.
    revoke_permit(conn, ACTOR, 2)
    replacement = issue_permit(
        conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-08"
    )
    assert replacement["status"] == "active"
    # An expired permit does not block reissue over its old window.
    expire_permits(conn, ACTOR, "2027-03-08")
    assert get_permit(conn, 1)["status"] == "expired"
    reissued = issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-05")
    assert reissued["status"] == "active"


def test_check_permit_reasons(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_permit(conn, ACTOR, customer_id=1, permit_type="week", starts_on="2027-03-01")
    before = check_permit(conn, 1, "2027-02-28")
    assert before["valid"] is False
    assert before["reason"] == "not_yet_started"
    assert before["remaining_days"] == 7
    first = check_permit(conn, 1, "2027-03-01")
    assert first["valid"] is True
    assert first["reason"] == "valid"
    assert first["remaining_days"] == 7
    last = check_permit(conn, 1, "2027-03-07")
    assert last["valid"] is True
    assert last["remaining_days"] == 1
    # Half-open: the end day itself is out, even before the sweep runs.
    ended = check_permit(conn, 1, "2027-03-08")
    assert ended["valid"] is False
    assert ended["reason"] == "expired"
    assert ended["remaining_days"] == 0
    assert get_permit(conn, 1)["status"] == "active"
    revoke_permit(conn, ACTOR, 1)
    revoked = check_permit(conn, 1, "2027-03-03")
    assert revoked["valid"] is False
    assert revoked["reason"] == "revoked"
    with pytest.raises(ValidationError) as exc:
        check_permit(conn, 1, datetime(2027, 3, 3, 9, 0))
    assert exc.value.code == "invalid_date"


def test_revoke_and_expire(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-01")
    issue_permit(conn, ACTOR, customer_id=2, permit_type="week", starts_on="2027-03-01")
    # Ending tomorrow: untouched. Ending today: swept.
    assert expire_permits(conn, ACTOR, "2027-03-01") == []
    swept = expire_permits(conn, ACTOR, "2027-03-02")
    assert [row["id"] for row in swept] == [1]
    assert swept[0]["status"] == "expired"
    assert expire_permits(conn, ACTOR, "2027-03-02") == []
    with pytest.raises(StateError) as exc:
        revoke_permit(conn, ACTOR, 1)
    assert exc.value.code == "fishing_permit_not_active"
    revoked = revoke_permit(conn, ACTOR, 2)
    assert revoked["status"] == "revoked"
    with pytest.raises(StateError):
        revoke_permit(conn, ACTOR, 2)
    assert [row["id"] for row in list_permits(conn, status="expired")] == [1]
    assert [row["id"] for row in list_permits(conn, status="revoked")] == [2]


def test_log_catch_window_and_validation(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_permit(conn, ACTOR, customer_id=1, permit_type="week", starts_on="2027-03-01")
    kept = log_catch(
        conn, ACTOR, permit_id=1, species=" bass ", weight_grams=1200, caught_on="2027-03-01"
    )
    assert kept["species"] == "bass"
    assert kept["released"] == 0
    assert kept["customer_id"] == 1
    assert kept["permit_type"] == "week"
    released = log_catch(
        conn,
        ACTOR,
        permit_id=1,
        species="bass",
        weight_grams=800,
        caught_on="2027-03-07",
        released=True,
    )
    assert released["released"] == 1
    assert [row["id"] for row in list_catches(conn, permit_id=1)] == [1, 2]
    assert [row["id"] for row in list_catches(conn, species="bass")] == [1, 2]
    assert get_catch(conn, 2)["weight_grams"] == 800
    with pytest.raises(NotFoundError) as exc:
        get_catch(conn, 99)
    assert exc.value.code == "catch_log_not_found"
    # Outside the half-open window on either side.
    with pytest.raises(StateError) as exc:
        log_catch(
            conn, ACTOR, permit_id=1, species="bass", weight_grams=100, caught_on="2027-02-28"
        )
    assert exc.value.code == "catch_before_permit_start"
    with pytest.raises(StateError) as exc:
        log_catch(
            conn, ACTOR, permit_id=1, species="bass", weight_grams=100, caught_on="2027-03-08"
        )
    assert exc.value.code == "catch_after_permit_end"
    # Bad input is refused, never corrected.
    with pytest.raises(ValidationError) as exc:
        log_catch(conn, ACTOR, permit_id=1, species=" ", weight_grams=100, caught_on="2027-03-02")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        log_catch(conn, ACTOR, permit_id=1, species="bass", weight_grams=0, caught_on="2027-03-02")
    assert exc.value.code == "not_positive"
    with pytest.raises(ValidationError) as exc:
        log_catch(
            conn, ACTOR, permit_id=1, species="bass", weight_grams=True, caught_on="2027-03-02"
        )
    assert exc.value.code == "invalid_integer"
    with pytest.raises(ValidationError) as exc:
        log_catch(
            conn,
            ACTOR,
            permit_id=1,
            species="bass",
            weight_grams=100,
            caught_on="2027-03-02",
            released=1,  # type: ignore[arg-type]
        )
    assert exc.value.code == "invalid_boolean"
    assert len(list_catches(conn)) == 2
    # A revoked or expired permit takes no further catch.
    revoke_permit(conn, ACTOR, 1)
    with pytest.raises(StateError) as exc:
        log_catch(
            conn, ACTOR, permit_id=1, species="bass", weight_grams=100, caught_on="2027-03-02"
        )
    assert exc.value.code == "fishing_permit_not_active"
    issue_permit(conn, ACTOR, customer_id=2, permit_type="day", starts_on="2027-03-01")
    expire_permits(conn, ACTOR, "2027-03-02")
    with pytest.raises(StateError) as exc:
        log_catch(
            conn, ACTOR, permit_id=2, species="bass", weight_grams=100, caught_on="2027-03-01"
        )
    assert exc.value.code == "fishing_permit_not_active"


def test_fishing_report(conn: sqlite3.Connection) -> None:
    seed(conn)
    assert fishing_report(conn) == {
        "total_permits": 0,
        "by_status": {"active": 0, "revoked": 0, "expired": 0},
        "by_type": {"day": 0, "week": 0, "season": 0},
        "revenue_cents": 0,
        "total_catches": 0,
        "kept_catches": 0,
        "released_catches": 0,
        "released_basis_points": None,
        "total_weight_grams": 0,
        "kept_weight_grams": 0,
        "average_weight_grams": None,
        "by_species": [],
    }
    issue_permit(conn, ACTOR, customer_id=1, permit_type="week", starts_on="2027-03-01")
    issue_permit(conn, ACTOR, customer_id=2, permit_type="season", starts_on="2027-03-01")
    issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-08")
    revoke_permit(conn, ACTOR, 3)
    log_catch(conn, ACTOR, permit_id=1, species="bass", weight_grams=1200, caught_on="2027-03-02")
    log_catch(
        conn,
        ACTOR,
        permit_id=1,
        species="bass",
        weight_grams=800,
        caught_on="2027-03-03",
        released=True,
    )
    log_catch(conn, ACTOR, permit_id=1, species="trout", weight_grams=500, caught_on="2027-03-03")
    log_catch(
        conn,
        ACTOR,
        permit_id=2,
        species="trout",
        weight_grams=1700,
        caught_on="2027-03-10",
        released=True,
    )
    report = fishing_report(conn)
    assert report == {
        "total_permits": 3,
        "by_status": {"active": 2, "revoked": 1, "expired": 0},
        "by_type": {"day": 1, "week": 1, "season": 1},
        # 6000 + 25000; the revoked day permit's 1500 is refunded.
        "revenue_cents": 31000,
        "total_catches": 4,
        "kept_catches": 2,
        "released_catches": 2,
        "released_basis_points": 5000,
        "total_weight_grams": 4200,
        "kept_weight_grams": 1700,
        "average_weight_grams": 1050,
        "by_species": [
            {"species": "bass", "catches": 2, "weight_grams": 2000, "kept": 1, "released": 1},
            {"species": "trout", "catches": 2, "weight_grams": 2200, "kept": 1, "released": 1},
        ],
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    seed(conn)
    issue_permit(conn, ACTOR, customer_id=1, permit_type="day", starts_on="2027-03-01")
    log_catch(conn, ACTOR, permit_id=1, species="bass", weight_grams=1200, caught_on="2027-03-01")
    expire_permits(conn, ACTOR, "2027-03-02")
    issue_permit(conn, ACTOR, customer_id=2, permit_type="week", starts_on="2027-03-01")
    revoke_permit(conn, ACTOR, 2)
    rows = conn.execute(
        "SELECT actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE entity IN ('fishing_permit', 'catch_log') ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ACTOR, "issue", "fishing_permit", 1, "day 2027-03-01 to 2027-03-02 1500"),
        (ACTOR, "log", "catch_log", 1, "bass 1200g kept permit 1"),
        (ACTOR, "expire", "fishing_permit", 1, "2027-03-02"),
        (ACTOR, "issue", "fishing_permit", 2, "week 2027-03-01 to 2027-03-08 6000"),
        (ACTOR, "revoke", "fishing_permit", 2, "week"),
    ]
