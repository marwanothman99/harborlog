"""Vessel condition surveys and their findings.

A survey starts as a ``draft``: findings are added area by area, each
with a severity, a mandatory note, and an estimated remedy cost in
integer USD cents. Finalizing freezes the record — a ``final`` survey
takes no new findings and cannot be amended, because owners, insurers,
and buyers rely on it as the surveyor's signed opinion. A corrected
opinion is a new survey, never an edit to the old one.

The latest survey for a vessel means the latest *final* survey: a draft
is work in progress and says nothing authoritative yet. Critical
findings in final surveys are "open" — there is no resolution tracking
here, so the report surfaces them until a newer final survey supersedes
the picture.
"""

from __future__ import annotations

import sqlite3

from moorwise.errors import StateError, ValidationError
from moorwise.registry import get_vessel
from moorwise.store import as_int, audit, fetch_one, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS surveys (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    surveyor TEXT NOT NULL,
    surveyed_on TEXT NOT NULL,
    overall_rating INTEGER NOT NULL CHECK (overall_rating BETWEEN 1 AND 5),
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'final')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS survey_findings (
    id INTEGER PRIMARY KEY,
    survey_id INTEGER NOT NULL REFERENCES surveys(id),
    area TEXT NOT NULL CHECK (area IN
        ('hull', 'rigging', 'engine', 'electrical', 'safety', 'interior')),
    severity TEXT NOT NULL CHECK (severity IN
        ('ok', 'minor', 'major', 'critical')),
    note TEXT NOT NULL,
    estimated_cents INTEGER NOT NULL DEFAULT 0
        CHECK (estimated_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS surveys_vessel_status
    ON surveys (vessel_id, status, surveyed_on);
CREATE INDEX IF NOT EXISTS survey_findings_survey
    ON survey_findings (survey_id, severity);
"""

AREAS = ("hull", "rigging", "engine", "electrical", "safety", "interior")
SEVERITIES = ("ok", "minor", "major", "critical")
SURVEY_STATUSES = ("draft", "final")
RATINGS = (1, 2, 3, 4, 5)

_SELECT = (
    "SELECT s.*, v.name AS vessel_name, v.registration AS vessel_registration "
    "FROM surveys s JOIN vessels v ON v.id = s.vessel_id "
)


def _require_rating(rating: int) -> int:
    if isinstance(rating, bool) or not isinstance(rating, int):
        raise ValidationError("invalid_rating", "overall_rating must be an integer 1..5")
    if rating not in RATINGS:
        raise ValidationError("invalid_rating", "overall_rating must be between 1 and 5")
    return rating


def _require_draft(survey: dict[str, object]) -> None:
    if survey["status"] != "draft":
        raise StateError(
            "survey_final",
            f"survey {survey['id']} is final and immutable; record a new survey instead",
        )


def create_survey(
    conn: sqlite3.Connection,
    actor: str,
    *,
    vessel_id: int,
    surveyor: str,
    surveyed_on: str,
    overall_rating: int,
) -> dict[str, object]:
    """Open a draft survey for a vessel."""
    clean_surveyor = require_text(surveyor, "surveyor")
    clean_date = parse_date(surveyed_on, "surveyed_on").isoformat()
    clean_rating = _require_rating(overall_rating)
    with write_transaction(conn):
        get_vessel(conn, require_positive(vessel_id, "vessel_id"))
        cur = conn.execute(
            "INSERT INTO surveys (vessel_id, surveyor, surveyed_on, "
            "overall_rating, created_at) VALUES (?, ?, ?, ?, ?)",
            (vessel_id, clean_surveyor, clean_date, clean_rating, utc_now()),
        )
        survey_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "survey", survey_id, f"rating {clean_rating}")
    return get_survey(conn, survey_id)


def get_survey(conn: sqlite3.Connection, survey_id: int) -> dict[str, object]:
    """One survey with vessel names and its findings, oldest first."""
    survey = fetch_one(
        conn, _SELECT + "WHERE s.id = ?", require_positive(survey_id, "survey_id"), "survey"
    )
    survey["findings"] = list_findings(conn, survey_id)
    return survey


def list_surveys(
    conn: sqlite3.Connection,
    *,
    vessel_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    """Surveys, most recently surveyed first."""
    require_positive(limit, "limit")
    clauses: list[str] = []
    params: list[object] = []
    if vessel_id:
        clauses.append("s.vessel_id = ?")
        params.append(require_positive(vessel_id, "vessel_id"))
    if status:
        clauses.append("s.status = ?")
        params.append(require_choice(status, "status", SURVEY_STATUSES))
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    rows = conn.execute(
        _SELECT + where + "ORDER BY s.surveyed_on DESC, s.id DESC LIMIT ?",
        (*params, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def amend_survey(
    conn: sqlite3.Connection,
    actor: str,
    survey_id: int,
    *,
    surveyor: str = "",
    surveyed_on: str = "",
    overall_rating: int = 0,
) -> dict[str, object]:
    """Correct a draft survey's header; a final survey refuses."""
    if not surveyor and not surveyed_on and not overall_rating:
        raise ValidationError("nothing_to_amend", "amend at least one survey field")
    with write_transaction(conn):
        survey = get_survey(conn, survey_id)
        _require_draft(survey)
        conn.execute(
            "UPDATE surveys SET surveyor = ?, surveyed_on = ?, overall_rating = ? " "WHERE id = ?",
            (
                require_text(surveyor, "surveyor") if surveyor else survey["surveyor"],
                parse_date(surveyed_on, "surveyed_on").isoformat()
                if surveyed_on
                else survey["surveyed_on"],
                _require_rating(overall_rating) if overall_rating else survey["overall_rating"],
                survey_id,
            ),
        )
        audit(conn, actor, "amend", "survey", survey_id)
    return get_survey(conn, survey_id)


def add_finding(
    conn: sqlite3.Connection,
    actor: str,
    survey_id: int,
    *,
    area: str,
    severity: str,
    note: str,
    estimated_cents: int = 0,
) -> dict[str, object]:
    """Add a finding to a draft survey; the note is always required."""
    clean_area = require_choice(area, "area", AREAS)
    clean_severity = require_choice(severity, "severity", SEVERITIES)
    clean_note = require_text(note, "note", max_length=2000)
    clean_estimate = require_non_negative(estimated_cents, "estimated_cents")
    with write_transaction(conn):
        survey = get_survey(conn, survey_id)
        _require_draft(survey)
        cur = conn.execute(
            "INSERT INTO survey_findings (survey_id, area, severity, note, "
            "estimated_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (survey_id, clean_area, clean_severity, clean_note, clean_estimate, utc_now()),
        )
        finding_id = int(cur.lastrowid or 0)
        audit(
            conn,
            actor,
            "finding",
            "survey",
            survey_id,
            f"finding {finding_id} {clean_area}/{clean_severity}",
        )
        row = conn.execute("SELECT * FROM survey_findings WHERE id = ?", (finding_id,)).fetchone()
    return dict(row)


def list_findings(conn: sqlite3.Connection, survey_id: int) -> list[dict[str, object]]:
    fetch_one(
        conn,
        "SELECT id FROM surveys WHERE id = ?",
        require_positive(survey_id, "survey_id"),
        "survey",
    )
    rows = conn.execute(
        "SELECT * FROM survey_findings WHERE survey_id = ? ORDER BY id",
        (survey_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def finalize_survey(conn: sqlite3.Connection, actor: str, survey_id: int) -> dict[str, object]:
    """Freeze a draft survey as the surveyor's signed opinion.

    Requires at least one finding: an empty survey says nothing. A
    critical finding without a note also blocks finalizing — notes are
    required at entry, so this only bites on imported rows, which is
    exactly when the guard matters.
    """
    with write_transaction(conn):
        survey = get_survey(conn, survey_id)
        if survey["status"] == "final":
            raise StateError("survey_already_final", f"survey {survey_id} is already final")
        findings = list_findings(conn, survey_id)
        if not findings:
            raise StateError(
                "survey_has_no_findings",
                f"survey {survey_id} has no findings and cannot be finalized",
            )
        blank_critical = conn.execute(
            "SELECT COUNT(*) AS n FROM survey_findings WHERE survey_id = ? "
            "AND severity = 'critical' AND TRIM(note) = ''",
            (survey_id,),
        ).fetchone()
        if as_int(blank_critical["n"]):
            raise StateError(
                "critical_finding_without_note",
                f"survey {survey_id} has a critical finding without a note",
            )
        conn.execute("UPDATE surveys SET status = 'final' WHERE id = ?", (survey_id,))
        audit(conn, actor, "finalize", "survey", survey_id, f"{len(findings)} findings")
    return get_survey(conn, survey_id)


def survey_summary(conn: sqlite3.Connection, survey_id: int) -> dict[str, object]:
    """Finding counts by severity (zero-filled) and total estimated cost."""
    survey = get_survey(conn, survey_id)
    by_severity = {severity: 0 for severity in SEVERITIES}
    total_estimated = 0
    finding_count = 0
    for row in conn.execute(
        "SELECT severity, COUNT(*) AS n, SUM(estimated_cents) AS cents "
        "FROM survey_findings WHERE survey_id = ? GROUP BY severity",
        (survey_id,),
    ):
        by_severity[str(row["severity"])] = as_int(row["n"])
        finding_count += as_int(row["n"])
        total_estimated += as_int(row["cents"])
    return {
        "survey_id": survey_id,
        "status": survey["status"],
        "overall_rating": survey["overall_rating"],
        "finding_count": finding_count,
        "by_severity": by_severity,
        "total_estimated_cents": total_estimated,
    }


def latest_survey(conn: sqlite3.Connection, vessel_id: int) -> dict[str, object] | None:
    """The vessel's latest final survey, or ``None`` if it has none.

    Drafts never count: an unfinished survey is not an opinion anyone
    may rely on, however recent it is.
    """
    get_vessel(conn, require_positive(vessel_id, "vessel_id"))
    row = conn.execute(
        _SELECT + "WHERE s.vessel_id = ? AND s.status = 'final' "
        "ORDER BY s.surveyed_on DESC, s.id DESC LIMIT 1",
        (vessel_id,),
    ).fetchone()
    if row is None:
        return None
    survey = dict(row)
    survey["findings"] = list_findings(conn, as_int(survey["id"]))
    return survey


def surveys_report(conn: sqlite3.Connection) -> dict[str, object]:
    """Survey counts by status and rating, plus open critical findings.

    Ratings count final surveys only — a draft rating is provisional.
    Open critical findings are the critical findings of final surveys,
    with their combined estimated remedy cost.
    """
    by_status = {status: 0 for status in SURVEY_STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) AS n FROM surveys GROUP BY status"):
        by_status[str(row["status"])] = as_int(row["n"])
    by_rating = {str(rating): 0 for rating in RATINGS}
    for row in conn.execute(
        "SELECT overall_rating, COUNT(*) AS n FROM surveys "
        "WHERE status = 'final' GROUP BY overall_rating"
    ):
        by_rating[str(as_int(row["overall_rating"]))] = as_int(row["n"])
    critical_rows = conn.execute(
        "SELECT f.*, s.vessel_id, s.surveyed_on, v.name AS vessel_name "
        "FROM survey_findings f "
        "JOIN surveys s ON s.id = f.survey_id "
        "JOIN vessels v ON v.id = s.vessel_id "
        "WHERE s.status = 'final' AND f.severity = 'critical' "
        "ORDER BY s.surveyed_on, f.id"
    ).fetchall()
    open_critical = rows_to_dicts(critical_rows)
    return {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "by_rating": by_rating,
        "open_critical_count": len(open_critical),
        "open_critical_estimated_cents": sum(
            as_int(finding["estimated_cents"]) for finding in open_critical
        ),
        "open_critical_findings": open_critical,
    }
