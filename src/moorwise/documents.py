"""Customer and vessel documents with expiry tracking.

Each owner (a customer or a vessel) holds at most one *active* document
per kind: recording a renewal supersedes the previous active document of
the same kind in the same transaction, so compliance checks never see two
competing insurance policies. Superseded and void documents stay on file
for the audit trail but never count toward compliance.

A document is valid through the day before ``expires_on``: on the expiry
date itself it is already expired. That half-open reading matches the
reservation interval convention used across Moorwise.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from moorwise.errors import NotFoundError, StateError, ValidationError
from moorwise.registry import get_customer, get_vessel
from moorwise.store import as_int, audit, rows_to_dicts, utc_now, write_transaction
from moorwise.validate import (
    parse_date,
    require_choice,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    owner_kind TEXT NOT NULL CHECK (owner_kind IN ('customer', 'vessel')),
    owner_id INTEGER NOT NULL CHECK (owner_id > 0),
    doc_kind TEXT NOT NULL CHECK (doc_kind IN
        ('insurance', 'registration', 'survey', 'license', 'other')),
    reference TEXT NOT NULL,
    issued_on TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'superseded', 'void')),
    created_at TEXT NOT NULL,
    CHECK (expires_on > issued_on)
);
CREATE INDEX IF NOT EXISTS documents_owner
    ON documents (owner_kind, owner_id, doc_kind, status);
CREATE INDEX IF NOT EXISTS documents_expiry
    ON documents (status, expires_on);
"""

OWNER_KINDS = ("customer", "vessel")
DOC_KINDS = ("insurance", "registration", "survey", "license", "other")
DOCUMENT_STATUSES = ("active", "superseded", "void")
REQUIRED_VESSEL_KINDS = ("insurance", "registration")

_SELECT = (
    "SELECT d.*, COALESCE(c.name, v.name) AS owner_name FROM documents d "
    "LEFT JOIN customers c ON d.owner_kind = 'customer' AND c.id = d.owner_id "
    "LEFT JOIN vessels v ON d.owner_kind = 'vessel' AND v.id = d.owner_id "
)


def _require_today(today: date) -> date:
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("invalid_date", "today must be a date")
    return today


def _check_owner(conn: sqlite3.Connection, owner_kind: str, owner_id: int) -> None:
    if owner_kind == "customer":
        get_customer(conn, owner_id)
    else:
        get_vessel(conn, owner_id)


def add_document(
    conn: sqlite3.Connection,
    actor: str,
    *,
    owner_kind: str,
    owner_id: int,
    doc_kind: str,
    reference: str,
    issued_on: str,
    expires_on: str,
) -> dict[str, object]:
    """Record a document, superseding the active one of the same kind."""
    clean_owner = require_choice(owner_kind, "owner_kind", OWNER_KINDS)
    clean_kind = require_choice(doc_kind, "doc_kind", DOC_KINDS)
    require_positive(owner_id, "owner_id")
    clean_reference = require_text(reference, "reference", max_length=120)
    issued = parse_date(issued_on, "issued_on")
    expires = parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise ValidationError(
            "invalid_interval",
            f"expires_on must be after issued_on (got {issued} to {expires})",
        )
    with write_transaction(conn):
        _check_owner(conn, clean_owner, owner_id)
        previous = rows_to_dicts(
            conn.execute(
                "SELECT id FROM documents WHERE owner_kind = ? AND owner_id = ? "
                "AND doc_kind = ? AND status = 'active' ORDER BY id",
                (clean_owner, owner_id, clean_kind),
            ).fetchall()
        )
        superseded_ids = [as_int(row["id"]) for row in previous]
        conn.execute(
            "UPDATE documents SET status = 'superseded' WHERE owner_kind = ? "
            "AND owner_id = ? AND doc_kind = ? AND status = 'active'",
            (clean_owner, owner_id, clean_kind),
        )
        for old_id in superseded_ids:
            audit(conn, actor, "supersede", "document", old_id, clean_kind)
        cur = conn.execute(
            "INSERT INTO documents (owner_kind, owner_id, doc_kind, reference, "
            "issued_on, expires_on, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                clean_owner,
                owner_id,
                clean_kind,
                clean_reference,
                issued.isoformat(),
                expires.isoformat(),
                utc_now(),
            ),
        )
        document_id = as_int(cur.lastrowid)
        audit(
            conn,
            actor,
            "add",
            "document",
            document_id,
            f"{clean_owner} {owner_id} {clean_kind} {clean_reference}",
        )
        document = get_document(conn, document_id)
    document["superseded_ids"] = superseded_ids
    return document


def get_document(conn: sqlite3.Connection, document_id: int) -> dict[str, object]:
    require_positive(document_id, "document_id")
    row = conn.execute(_SELECT + "WHERE d.id = ?", (document_id,)).fetchone()
    if row is None:
        raise NotFoundError("document_not_found", f"document {document_id} does not exist")
    return dict(row)


def list_documents(
    conn: sqlite3.Connection,
    *,
    owner_kind: str = "",
    owner_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    require_non_negative(owner_id, "owner_id")
    if owner_kind:
        require_choice(owner_kind, "owner_kind", OWNER_KINDS)
    if status:
        require_choice(status, "status", DOCUMENT_STATUSES)
    rows = conn.execute(
        _SELECT + "WHERE (? = '' OR d.owner_kind = ?) AND (? = 0 OR d.owner_id = ?) "
        "AND (? = '' OR d.status = ?) ORDER BY d.expires_on, d.id LIMIT ?",
        (owner_kind, owner_kind, owner_id, owner_id, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def void_document(
    conn: sqlite3.Connection, actor: str, document_id: int, reason: str = ""
) -> dict[str, object]:
    """Void a document so it no longer counts for compliance."""
    with write_transaction(conn):
        document = get_document(conn, document_id)
        if document["status"] == "void":
            raise StateError("document_already_void", f"document {document_id} is already void")
        conn.execute("UPDATE documents SET status = 'void' WHERE id = ?", (document_id,))
        audit(conn, actor, "void", "document", document_id, reason.strip())
        return get_document(conn, document_id)


def expiring_documents(
    conn: sqlite3.Connection, today: date, within_days: int = 30
) -> list[dict[str, object]]:
    """Active documents expiring after ``today`` within the window."""
    day = _require_today(today)
    require_non_negative(within_days, "within_days")
    horizon = (day + timedelta(days=within_days)).isoformat()
    rows = conn.execute(
        _SELECT + "WHERE d.status = 'active' AND d.expires_on > ? AND d.expires_on <= ? "
        "ORDER BY d.expires_on, d.id",
        (day.isoformat(), horizon),
    ).fetchall()
    return rows_to_dicts(rows)


def expired_documents(conn: sqlite3.Connection, today: date) -> list[dict[str, object]]:
    """Active documents whose expiry date has been reached."""
    day = _require_today(today)
    rows = conn.execute(
        _SELECT + "WHERE d.status = 'active' AND d.expires_on <= ? " "ORDER BY d.expires_on, d.id",
        (day.isoformat(),),
    ).fetchall()
    return rows_to_dicts(rows)


def documents_report(conn: sqlite3.Connection, today: date) -> dict[str, object]:
    day = _require_today(today)
    horizon = (day + timedelta(days=30)).isoformat()
    rows = conn.execute(
        "SELECT doc_kind, "
        "SUM(status = 'active') AS active, "
        "SUM(status = 'superseded') AS superseded, "
        "SUM(status = 'void') AS void, "
        "SUM(status = 'active' AND expires_on <= ?) AS expired, "
        "SUM(status = 'active' AND expires_on > ? AND expires_on <= ?) "
        "AS expiring_30_days "
        "FROM documents GROUP BY doc_kind",
        (day.isoformat(), day.isoformat(), horizon),
    ).fetchall()
    by_kind: dict[str, dict[str, object]] = {
        kind: {
            "active": 0,
            "superseded": 0,
            "void": 0,
            "expired": 0,
            "expiring_30_days": 0,
        }
        for kind in DOC_KINDS
    }
    for row in rows:
        entry = by_kind[str(row["doc_kind"])]
        for field in ("active", "superseded", "void", "expired", "expiring_30_days"):
            entry[field] = as_int(row[field])
    return {
        "today": day.isoformat(),
        "by_kind": by_kind,
        "active": sum(as_int(e["active"]) for e in by_kind.values()),
        "expired": sum(as_int(e["expired"]) for e in by_kind.values()),
        "expiring_30_days": sum(as_int(e["expiring_30_days"]) for e in by_kind.values()),
    }


def vessel_compliance(conn: sqlite3.Connection, vessel_id: int, today: date) -> dict[str, object]:
    """Insurance and registration present and unexpired means compliant."""
    day = _require_today(today)
    get_vessel(conn, require_positive(vessel_id, "vessel_id"))
    rows = conn.execute(
        "SELECT doc_kind, expires_on FROM documents WHERE owner_kind = 'vessel' "
        "AND owner_id = ? AND status = 'active' AND doc_kind IN (?, ?)",
        (vessel_id, *REQUIRED_VESSEL_KINDS),
    ).fetchall()
    active = {str(row["doc_kind"]): str(row["expires_on"]) for row in rows}
    missing = [kind for kind in REQUIRED_VESSEL_KINDS if kind not in active]
    expired = [
        kind for kind in REQUIRED_VESSEL_KINDS if kind in active and active[kind] <= day.isoformat()
    ]
    return {
        "vessel_id": vessel_id,
        "today": day.isoformat(),
        "compliant": not missing and not expired,
        "required": list(REQUIRED_VESSEL_KINDS),
        "missing": missing,
        "expired": expired,
        "expires_on": {kind: active.get(kind) for kind in REQUIRED_VESSEL_KINDS},
    }
