"""Tamper-evident audit hash chain.

Every audit entry written since migration 88 carries ``prev_hash``
(the previous entry's hash, or the genesis value for the first) and
``entry_hash`` (SHA-256 over the link and the entry's own fields).
Editing, deleting, or reordering hashed entries therefore breaks the
chain at a nameable entry, which ``verify_audit_chain`` reports.
``store.audit`` is the only writer; this module owns the mechanics so
``store`` stays within the module size cap.
"""

from __future__ import annotations

import hashlib
import sqlite3

__all__ = ["AUDIT_GENESIS_HASH", "append_entry", "verify_audit_chain"]


# The first hashed entry links to this genesis value instead of a real
# predecessor. Entries written before migration 88 have NULL hashes:
# they predate the chain, are counted as legacy by verify_audit_chain,
# and are not retroactively hashed, because hashing them now would
# claim a tamper-evidence they never had.
AUDIT_GENESIS_HASH = "0" * 64


def _audit_entry_hash(
    prev_hash: str,
    entry_id: int,
    actor: str,
    action: str,
    entity: str,
    entity_id: int,
    detail: str,
    created_at: str,
) -> str:
    """SHA-256 over length-prefixed fields, so no field boundary is ambiguous."""
    digest = hashlib.sha256()
    fields = (
        "harborlog-audit-v1",
        prev_hash,
        str(entry_id),
        actor,
        action,
        entity,
        str(entity_id),
        detail,
        created_at,
    )
    for field in fields:
        encoded = field.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
    return digest.hexdigest()


def append_entry(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity: str,
    entity_id: int,
    detail: str,
    created_at: str,
) -> None:
    """Insert and stamp one chained entry; caller owns the transaction.

    The row id is part of the hash, so the entry is inserted and then
    stamped inside the caller's transaction; no committed row ever
    lacks its hash, and the previous-hash read serialises with other
    writers under ``BEGIN IMMEDIATE`` so the chain cannot fork.
    """
    previous = conn.execute(
        "SELECT entry_hash FROM audit_log WHERE entry_hash IS NOT NULL " "ORDER BY id DESC LIMIT 1"
    ).fetchone()
    prev_hash = str(previous[0]) if previous is not None else AUDIT_GENESIS_HASH
    cursor = conn.execute(
        "INSERT INTO audit_log "
        "(actor, action, entity, entity_id, detail, created_at, prev_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (actor, action, entity, entity_id, detail, created_at, prev_hash),
    )
    entry_id = int(cursor.lastrowid or 0)
    entry_hash = _audit_entry_hash(
        prev_hash, entry_id, actor, action, entity, entity_id, detail, created_at
    )
    conn.execute("UPDATE audit_log SET entry_hash = ? WHERE id = ?", (entry_hash, entry_id))


def _is_hash(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def verify_audit_chain(conn: sqlite3.Connection) -> dict[str, object]:
    """Recompute the audit hash chain and report the first break, if any.

    Legacy entries (NULL hashes, written before migration 88) are only
    honest as a prefix: an unhashed entry after the chain has started
    means a hash was stripped or a row inserted outside ``audit``.
    Editing, deleting, or reordering hashed entries breaks either a
    ``prev_hash`` link or a recomputed ``entry_hash``. Deleting entries
    from the tail cannot be detected from the chain alone; compare
    ``chain_head`` against a value recorded elsewhere for that.
    """
    rows = conn.execute(
        "SELECT id, actor, action, entity, entity_id, detail, created_at, "
        "prev_hash, entry_hash FROM audit_log ORDER BY id"
    ).fetchall()
    legacy_entries = 0
    verified_entries = 0
    expected_prev = AUDIT_GENESIS_HASH
    chain_started = False

    def broken(entry_id: int, reason: str) -> dict[str, object]:
        return {
            "status": "broken",
            "entries": len(rows),
            "legacy_entries": legacy_entries,
            "verified_entries": verified_entries,
            "first_broken_id": entry_id,
            "reason": reason,
            "chain_head": expected_prev if chain_started else None,
        }

    for row in rows:
        entry_id = int(row[0])
        prev_hash, entry_hash = row[7], row[8]
        if prev_hash is None and entry_hash is None:
            if chain_started:
                return broken(entry_id, "legacy_after_chain_start")
            legacy_entries += 1
            continue
        if prev_hash is None or entry_hash is None:
            return broken(entry_id, "missing_hash")
        if not _is_hash(prev_hash) or not _is_hash(entry_hash):
            return broken(entry_id, "invalid_hash_format")
        if prev_hash != expected_prev:
            return broken(entry_id, "prev_hash_mismatch")
        recomputed = _audit_entry_hash(
            prev_hash,
            entry_id,
            str(row[1]),
            str(row[2]),
            str(row[3]),
            int(row[4]),
            str(row[5]),
            str(row[6]),
        )
        if recomputed != entry_hash:
            return broken(entry_id, "entry_hash_mismatch")
        chain_started = True
        verified_entries += 1
        expected_prev = entry_hash
    return {
        "status": "verified",
        "entries": len(rows),
        "legacy_entries": legacy_entries,
        "verified_entries": verified_entries,
        "first_broken_id": None,
        "reason": None,
        "chain_head": expected_prev if chain_started else None,
    }
