"""Environmental waste log: containers, deposits, and collections.

Marinas must account for hazardous waste (oil, fuel, paint, batteries,
sewage) from the moment it is deposited until a licensed collector takes
it away under a manifest reference. Levels are whole litres. A deposit
that would exceed container capacity and a collection beyond the current
level are both refused with a conflict, never clamped: the recorded level
is the physical level, and quietly adjusting it would falsify the log an
inspector reads. A container at or above 90% of capacity is flagged
``full`` so it can be scheduled for collection before it overflows; a
collection that brings it back below that line returns it to service.
"""

from __future__ import annotations

import sqlite3

from moorwise.errors import ConflictError, StateError
from moorwise.registry import get_vessel
from moorwise.store import (
    as_int,
    audit,
    fetch_one,
    rows_to_dicts,
    utc_now,
    write_transaction,
)
from moorwise.validate import (
    parse_date,
    require_choice,
    require_code,
    require_non_negative,
    require_positive,
    require_text,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS waste_containers (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    waste_kind TEXT NOT NULL CHECK (waste_kind IN
        ('oil', 'fuel', 'paint', 'battery', 'sewage', 'general')),
    capacity_litres INTEGER NOT NULL CHECK (capacity_litres > 0),
    level_litres INTEGER NOT NULL DEFAULT 0 CHECK (level_litres >= 0),
    status TEXT NOT NULL DEFAULT 'in_service'
        CHECK (status IN ('in_service', 'full', 'removed')),
    created_at TEXT NOT NULL,
    CHECK (level_litres <= capacity_litres)
);
CREATE TABLE IF NOT EXISTS waste_deposits (
    id INTEGER PRIMARY KEY,
    container_id INTEGER NOT NULL REFERENCES waste_containers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    litres INTEGER NOT NULL CHECK (litres > 0),
    deposited_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS waste_deposits_container_date
    ON waste_deposits (container_id, deposited_on);
CREATE TABLE IF NOT EXISTS waste_collections (
    id INTEGER PRIMARY KEY,
    container_id INTEGER NOT NULL REFERENCES waste_containers(id),
    litres INTEGER NOT NULL CHECK (litres > 0),
    collector TEXT NOT NULL,
    collected_on TEXT NOT NULL,
    manifest_ref TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS waste_collections_container_date
    ON waste_collections (container_id, collected_on);
"""

WASTE_KINDS = ("oil", "fuel", "paint", "battery", "sewage", "general")
CONTAINER_STATUSES = ("in_service", "full", "removed")
FULL_THRESHOLD_BASIS_POINTS = 9000


def _status_for_level(level_litres: int, capacity_litres: int) -> str:
    """Derived service status: full at or above 90% of capacity."""
    if level_litres * 10000 >= FULL_THRESHOLD_BASIS_POINTS * capacity_litres:
        return "full"
    return "in_service"


def create_container(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    waste_kind: str,
    capacity_litres: int,
    initial_litres: int = 0,
) -> dict[str, object]:
    code = require_code(code, "code")
    require_choice(waste_kind, "waste_kind", WASTE_KINDS)
    require_positive(capacity_litres, "capacity_litres")
    require_non_negative(initial_litres, "initial_litres")
    if initial_litres > capacity_litres:
        raise ConflictError(
            "container_capacity_exceeded",
            f"initial level {initial_litres} litres exceeds capacity " f"{capacity_litres} litres",
        )
    status = _status_for_level(initial_litres, capacity_litres)
    with write_transaction(conn):
        existing = conn.execute(
            "SELECT id FROM waste_containers WHERE code = ?", (code,)
        ).fetchone()
        if existing:
            raise ConflictError(
                "duplicate_container_code", f"waste container code {code} already exists"
            )
        cur = conn.execute(
            "INSERT INTO waste_containers (code, waste_kind, capacity_litres, "
            "level_litres, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (code, waste_kind, capacity_litres, initial_litres, status, utc_now()),
        )
        container_id = int(cur.lastrowid or 0)
        audit(conn, actor, "create", "waste_container", container_id)
    return get_container(conn, container_id)


def get_container(conn: sqlite3.Connection, container_id: int) -> dict[str, object]:
    require_positive(container_id, "container_id")
    return fetch_one(
        conn, "SELECT * FROM waste_containers WHERE id = ?", container_id, "waste_container"
    )


def list_containers(
    conn: sqlite3.Connection,
    *,
    waste_kind: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    if waste_kind:
        require_choice(waste_kind, "waste_kind", WASTE_KINDS)
    if status:
        require_choice(status, "status", CONTAINER_STATUSES)
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT * FROM waste_containers "
        "WHERE (? = '' OR waste_kind = ?) AND (? = '' OR status = ?) "
        "ORDER BY code, id LIMIT ?",
        (waste_kind, waste_kind, status, status, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def remove_container(conn: sqlite3.Connection, actor: str, container_id: int) -> dict[str, object]:
    """Take a container out of service; it must be empty first.

    Removing a container that still holds waste would strand that waste
    outside the log, so the level must be collected down to zero before
    removal is accepted.
    """
    with write_transaction(conn):
        container = get_container(conn, container_id)
        if container["status"] == "removed":
            raise StateError(
                "container_removed", f"waste container {container['code']} is already removed"
            )
        level = as_int(container["level_litres"])
        if level > 0:
            raise StateError(
                "container_not_empty",
                f"waste container {container['code']} still holds {level} litres; "
                "collect it before removal",
            )
        conn.execute("UPDATE waste_containers SET status = 'removed' WHERE id = ?", (container_id,))
        audit(conn, actor, "remove", "waste_container", container_id)
    return get_container(conn, container_id)


def reinstate_container(
    conn: sqlite3.Connection, actor: str, container_id: int
) -> dict[str, object]:
    """Return a removed (and therefore empty) container to service."""
    with write_transaction(conn):
        container = get_container(conn, container_id)
        if container["status"] != "removed":
            raise StateError(
                "container_not_removed",
                f"waste container {container['code']} is {container['status']}, not removed",
            )
        conn.execute(
            "UPDATE waste_containers SET status = 'in_service' WHERE id = ?", (container_id,)
        )
        audit(conn, actor, "reinstate", "waste_container", container_id)
    return get_container(conn, container_id)


def record_deposit(
    conn: sqlite3.Connection,
    actor: str,
    *,
    container_id: int,
    litres: int,
    deposited_on: str,
    vessel_id: int = 0,
) -> dict[str, object]:
    require_positive(litres, "litres")
    parse_date(deposited_on, "deposited_on")
    with write_transaction(conn):
        # Re-read the level inside the lock so two deposits cannot both
        # pass the capacity check against the same stale level.
        container = get_container(conn, container_id)
        if vessel_id:
            get_vessel(conn, vessel_id)
        if container["status"] == "removed":
            raise StateError(
                "container_removed",
                f"waste container {container['code']} has been removed from service",
            )
        level = as_int(container["level_litres"])
        capacity = as_int(container["capacity_litres"])
        if level + litres > capacity:
            raise ConflictError(
                "container_capacity_exceeded",
                f"deposit of {litres} litres would take container {container['code']} "
                f"to {level + litres} litres, over its {capacity} litre capacity",
            )
        cur = conn.execute(
            "INSERT INTO waste_deposits (container_id, vessel_id, litres, "
            "deposited_on, created_at) VALUES (?, ?, ?, ?, ?)",
            (container_id, vessel_id or None, litres, deposited_on, utc_now()),
        )
        deposit_id = int(cur.lastrowid or 0)
        new_level = level + litres
        status = _status_for_level(new_level, capacity)
        conn.execute(
            "UPDATE waste_containers SET level_litres = ?, status = ? WHERE id = ?",
            (new_level, status, container_id),
        )
        audit(conn, actor, "deposit", "waste_container", container_id, f"deposit {deposit_id}")
    return {
        "id": deposit_id,
        "container_id": container_id,
        "vessel_id": vessel_id or None,
        "litres": litres,
        "deposited_on": deposited_on,
        "level_litres": new_level,
        "status": status,
    }


def record_collection(
    conn: sqlite3.Connection,
    actor: str,
    *,
    container_id: int,
    litres: int,
    collector: str,
    collected_on: str,
    manifest_ref: str,
) -> dict[str, object]:
    require_positive(litres, "litres")
    collector = require_text(collector, "collector")
    manifest_ref = require_text(manifest_ref, "manifest_ref")
    parse_date(collected_on, "collected_on")
    with write_transaction(conn):
        container = get_container(conn, container_id)
        if container["status"] == "removed":
            raise StateError(
                "container_removed",
                f"waste container {container['code']} has been removed from service",
            )
        level = as_int(container["level_litres"])
        capacity = as_int(container["capacity_litres"])
        if litres > level:
            raise ConflictError(
                "collection_exceeds_level",
                f"collection of {litres} litres exceeds container {container['code']} "
                f"level of {level} litres",
            )
        cur = conn.execute(
            "INSERT INTO waste_collections (container_id, litres, collector, "
            "collected_on, manifest_ref, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (container_id, litres, collector, collected_on, manifest_ref, utc_now()),
        )
        collection_id = int(cur.lastrowid or 0)
        new_level = level - litres
        # Below the 90% line the container is back in service; a partial
        # collection that leaves it at or above the line keeps it full.
        status = _status_for_level(new_level, capacity)
        conn.execute(
            "UPDATE waste_containers SET level_litres = ?, status = ? WHERE id = ?",
            (new_level, status, container_id),
        )
        audit(
            conn, actor, "collect", "waste_container", container_id, f"collection {collection_id}"
        )
    return {
        "id": collection_id,
        "container_id": container_id,
        "litres": litres,
        "collector": collector,
        "collected_on": collected_on,
        "manifest_ref": manifest_ref,
        "level_litres": new_level,
        "status": status,
    }


def list_deposits(
    conn: sqlite3.Connection, *, container_id: int = 0, limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT d.*, c.code AS container_code, c.waste_kind AS waste_kind "
        "FROM waste_deposits d JOIN waste_containers c ON c.id = d.container_id "
        "WHERE (? = 0 OR d.container_id = ?) "
        "ORDER BY d.deposited_on, d.id LIMIT ?",
        (container_id, container_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def list_collections(
    conn: sqlite3.Connection, *, container_id: int = 0, limit: int = 500
) -> list[dict[str, object]]:
    require_positive(limit, "limit")
    rows = conn.execute(
        "SELECT w.*, c.code AS container_code, c.waste_kind AS waste_kind "
        "FROM waste_collections w JOIN waste_containers c ON c.id = w.container_id "
        "WHERE (? = 0 OR w.container_id = ?) "
        "ORDER BY w.collected_on, w.id LIMIT ?",
        (container_id, container_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


def waste_status(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """Every container with its level in basis points and headroom."""
    status: list[dict[str, object]] = []
    for container in list_containers(conn):
        level = as_int(container["level_litres"])
        capacity = as_int(container["capacity_litres"])
        container["level_basis_points"] = level * 10000 // capacity
        container["headroom_litres"] = capacity - level
        status.append(container)
    return status


def waste_report(conn: sqlite3.Connection) -> dict[str, object]:
    by_kind = conn.execute(
        "SELECT c.waste_kind AS waste_kind, SUM(d.litres) AS litres, "
        "COUNT(*) AS deposits "
        "FROM waste_deposits d JOIN waste_containers c ON c.id = d.container_id "
        "GROUP BY c.waste_kind ORDER BY c.waste_kind"
    ).fetchall()
    by_month = conn.execute(
        "SELECT substr(d.deposited_on, 1, 7) AS month, SUM(d.litres) AS litres, "
        "COUNT(*) AS deposits "
        "FROM waste_deposits d GROUP BY month ORDER BY month"
    ).fetchall()
    collections = conn.execute(
        "SELECT COALESCE(SUM(litres), 0) AS litres, COUNT(*) AS collections "
        "FROM waste_collections"
    ).fetchone()
    containers = waste_status(conn)
    return {
        "containers": containers,
        "deposits_by_kind": rows_to_dicts(by_kind),
        "deposits_by_month": rows_to_dicts(by_month),
        "total_deposited_litres": sum(as_int(row["litres"]) for row in by_kind),
        "collections_total_litres": as_int(collections["litres"]),
        "collections_count": as_int(collections["collections"]),
        "current_level_litres": sum(as_int(c["level_litres"]) for c in containers),
        "full_containers": sum(1 for c in containers if c["status"] == "full"),
    }
