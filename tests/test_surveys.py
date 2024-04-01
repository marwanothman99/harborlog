import sqlite3
from collections.abc import Iterator

import pytest

from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import create_customer, create_vessel
from moorwise.store import connect
from moorwise.surveys import (
    SCHEMA_SQL,
    add_finding,
    amend_survey,
    create_survey,
    finalize_survey,
    get_survey,
    latest_survey,
    list_findings,
    list_surveys,
    survey_summary,
    surveys_report,
)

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
    create_vessel(
        connection,
        ACTOR,
        customer_id=1,
        name="Difference",
        registration="REG-2",
        length_cm=900,
        beam_cm=320,
        draft_cm=160,
        insurance_expiry="2027-12-31",
    )
    yield connection
    connection.close()


def draft(conn: sqlite3.Connection, **overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "vessel_id": 1,
        "surveyor": "Sam Surveyor",
        "surveyed_on": "2027-03-01",
        "overall_rating": 3,
    }
    fields.update(overrides)
    return create_survey(conn, ACTOR, **fields)  # type: ignore[arg-type]


def test_create_defaults_and_validation(conn: sqlite3.Connection) -> None:
    survey = draft(conn, surveyor="  Sam Surveyor  ")
    assert survey["id"] == 1
    assert survey["status"] == "draft"
    assert survey["surveyor"] == "Sam Surveyor"
    assert survey["vessel_name"] == "Analytical"
    assert survey["vessel_registration"] == "REG-1"
    assert survey["findings"] == []

    for rating in (0, 6, True):
        with pytest.raises(ValidationError) as exc:
            draft(conn, overall_rating=rating)
        assert exc.value.code == "invalid_rating"
    with pytest.raises(ValidationError) as exc:
        draft(conn, surveyed_on="2027-3-1")
    assert exc.value.code == "invalid_date"
    with pytest.raises(ValidationError) as exc:
        draft(conn, surveyor="   ")
    assert exc.value.code == "blank_field"
    with pytest.raises(NotFoundError) as exc:
        draft(conn, vessel_id=99)
    assert exc.value.code == "vessel_not_found"
    with pytest.raises(NotFoundError) as exc:
        get_survey(conn, 99)
    assert exc.value.code == "survey_not_found"


def test_findings_and_summary_exact(conn: sqlite3.Connection) -> None:
    draft(conn)
    hull = add_finding(
        conn,
        ACTOR,
        1,
        area="hull",
        severity="major",
        note="Blistering below waterline",
        estimated_cents=250000,
    )
    assert hull["id"] == 1
    assert hull["estimated_cents"] == 250000
    add_finding(conn, ACTOR, 1, area="rigging", severity="ok", note="Standing rigging sound")
    add_finding(
        conn,
        ACTOR,
        1,
        area="engine",
        severity="minor",
        note="Oil weep at sump",
        estimated_cents=15000,
    )
    add_finding(
        conn,
        ACTOR,
        1,
        area="safety",
        severity="critical",
        note="Expired flares",
        estimated_cents=8000,
    )
    add_finding(
        conn,
        ACTOR,
        1,
        area="electrical",
        severity="minor",
        note="Corroded bus bar",
        estimated_cents=20000,
    )

    assert [f["area"] for f in list_findings(conn, 1)] == [
        "hull",
        "rigging",
        "engine",
        "safety",
        "electrical",
    ]
    assert survey_summary(conn, 1) == {
        "survey_id": 1,
        "status": "draft",
        "overall_rating": 3,
        "finding_count": 5,
        "by_severity": {"ok": 1, "minor": 2, "major": 1, "critical": 1},
        "total_estimated_cents": 293000,
    }

    with pytest.raises(ValidationError) as exc:
        add_finding(conn, ACTOR, 1, area="sails", severity="ok", note="Fine")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        add_finding(conn, ACTOR, 1, area="hull", severity="bad", note="Fine")
    assert exc.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as exc:
        add_finding(conn, ACTOR, 1, area="hull", severity="critical", note="  ")
    assert exc.value.code == "blank_field"
    with pytest.raises(ValidationError) as exc:
        add_finding(conn, ACTOR, 1, area="hull", severity="minor", note="x", estimated_cents=-1)
    assert exc.value.code == "negative_value"
    with pytest.raises(NotFoundError) as exc:
        add_finding(conn, ACTOR, 99, area="hull", severity="ok", note="Fine")
    assert exc.value.code == "survey_not_found"


def test_finalize_rules_and_immutability(conn: sqlite3.Connection) -> None:
    draft(conn)
    with pytest.raises(StateError) as exc:
        finalize_survey(conn, ACTOR, 1)
    assert exc.value.code == "survey_has_no_findings"

    add_finding(conn, ACTOR, 1, area="interior", severity="ok", note="Dry bilges")
    amended = amend_survey(conn, ACTOR, 1, overall_rating=4, surveyed_on="2027-03-02")
    assert amended["overall_rating"] == 4
    assert amended["surveyed_on"] == "2027-03-02"
    assert amended["surveyor"] == "Sam Surveyor"
    with pytest.raises(ValidationError) as exc:
        amend_survey(conn, ACTOR, 1)
    assert exc.value.code == "nothing_to_amend"

    final = finalize_survey(conn, ACTOR, 1)
    assert final["status"] == "final"
    assert survey_summary(conn, 1)["status"] == "final"

    with pytest.raises(StateError) as exc:
        finalize_survey(conn, ACTOR, 1)
    assert exc.value.code == "survey_already_final"
    with pytest.raises(StateError) as exc:
        add_finding(conn, ACTOR, 1, area="hull", severity="ok", note="Late note")
    assert exc.value.code == "survey_final"
    with pytest.raises(StateError) as exc:
        amend_survey(conn, ACTOR, 1, overall_rating=5)
    assert exc.value.code == "survey_final"
    assert get_survey(conn, 1)["overall_rating"] == 4


def test_finalize_refuses_imported_blank_critical_note(conn: sqlite3.Connection) -> None:
    draft(conn)
    # Notes are required at entry; this row simulates an imported record.
    conn.execute(
        "INSERT INTO survey_findings (survey_id, area, severity, note, "
        "estimated_cents, created_at) VALUES (1, 'hull', 'critical', '  ', 0, 'x')"
    )
    with pytest.raises(StateError) as exc:
        finalize_survey(conn, ACTOR, 1)
    assert exc.value.code == "critical_finding_without_note"
    assert get_survey(conn, 1)["status"] == "draft"


def test_latest_survey_is_latest_final_only(conn: sqlite3.Connection) -> None:
    assert latest_survey(conn, 1) is None
    draft(conn, surveyed_on="2027-01-10", overall_rating=2)
    add_finding(conn, ACTOR, 1, area="hull", severity="major", note="Osmosis")
    finalize_survey(conn, ACTOR, 1)
    draft(conn, surveyed_on="2027-06-01", overall_rating=5)  # newer, still draft
    latest = latest_survey(conn, 1)
    assert latest is not None
    assert latest["id"] == 1
    assert latest["overall_rating"] == 2
    assert len(latest["findings"]) == 1  # type: ignore[arg-type]

    add_finding(conn, ACTOR, 2, area="hull", severity="ok", note="Treated")
    finalize_survey(conn, ACTOR, 2)
    latest = latest_survey(conn, 1)
    assert latest is not None
    assert latest["id"] == 2

    with pytest.raises(NotFoundError) as exc:
        latest_survey(conn, 99)
    assert exc.value.code == "vessel_not_found"


def test_list_filters_and_report(conn: sqlite3.Connection) -> None:
    draft(conn, surveyed_on="2027-01-10", overall_rating=2)
    add_finding(
        conn,
        ACTOR,
        1,
        area="safety",
        severity="critical",
        note="No life raft",
        estimated_cents=120000,
    )
    add_finding(
        conn,
        ACTOR,
        1,
        area="engine",
        severity="critical",
        note="Fuel leak",
        estimated_cents=45000,
    )
    finalize_survey(conn, ACTOR, 1)
    draft(conn, vessel_id=2, surveyed_on="2027-02-01", overall_rating=5)
    add_finding(conn, ACTOR, 2, area="hull", severity="ok", note="Sound")
    finalize_survey(conn, ACTOR, 2)
    draft(conn, vessel_id=2, surveyed_on="2027-03-01", overall_rating=5)
    add_finding(
        conn,
        ACTOR,
        3,
        area="rigging",
        severity="critical",
        note="Draft critical does not count",
        estimated_cents=999,
    )

    assert [s["id"] for s in list_surveys(conn)] == [3, 2, 1]
    assert [s["id"] for s in list_surveys(conn, vessel_id=2)] == [3, 2]
    assert [s["id"] for s in list_surveys(conn, status="final")] == [2, 1]
    with pytest.raises(ValidationError) as exc:
        list_surveys(conn, status="signed")
    assert exc.value.code == "invalid_choice"

    report = surveys_report(conn)
    assert report["total"] == 3
    assert report["by_status"] == {"draft": 1, "final": 2}
    assert report["by_rating"] == {"1": 0, "2": 1, "3": 0, "4": 0, "5": 1}
    assert report["open_critical_count"] == 2
    assert report["open_critical_estimated_cents"] == 165000
    critical = report["open_critical_findings"]
    assert [f["note"] for f in critical] == ["No life raft", "Fuel leak"]  # type: ignore[union-attr]
    assert critical[0]["vessel_name"] == "Analytical"  # type: ignore[index]


def test_empty_report_is_zero_filled(conn: sqlite3.Connection) -> None:
    assert surveys_report(conn) == {
        "total": 0,
        "by_status": {"draft": 0, "final": 0},
        "by_rating": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
        "open_critical_count": 0,
        "open_critical_estimated_cents": 0,
        "open_critical_findings": [],
    }


def test_audit_trail(conn: sqlite3.Connection) -> None:
    draft(conn)
    add_finding(conn, ACTOR, 1, area="hull", severity="minor", note="Scratches")
    amend_survey(conn, ACTOR, 1, overall_rating=4)
    finalize_survey(conn, ACTOR, 1)
    rows = conn.execute(
        "SELECT action, detail FROM audit_log WHERE entity = 'survey' "
        "AND entity_id = 1 ORDER BY id"
    ).fetchall()
    assert [(row["action"], row["detail"]) for row in rows] == [
        ("create", "rating 3"),
        ("finding", "finding 1 hull/minor"),
        ("amend", ""),
        ("finalize", "1 findings"),
    ]
