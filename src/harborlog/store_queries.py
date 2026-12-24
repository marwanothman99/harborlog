"""Generic query and row helpers, split out of ``store`` (which re-exports them)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from harborlog.errors import EnvironmentProblem, NotFoundError
from harborlog.validate import require_choice, require_positive


def row_dict(row: sqlite3.Row | None) -> dict[str, object] | None:
    return dict(row) if row is not None else None


def as_int(value: object) -> int:
    """Narrow a database value to int, failing loudly on anything else."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise EnvironmentProblem(
            "corrupt_row", f"expected an integer column, got {type(value).__name__}"
        )
    return value


def fetch_one(
    conn: sqlite3.Connection, query: str, record_id: int, label: str
) -> dict[str, object]:
    """Fetch one row by id or raise the typed not-found error for ``label``."""
    found = row_dict(conn.execute(query, (record_id,)).fetchone())
    if found is None:
        raise NotFoundError(f"{label}_not_found", f"{label} {record_id} does not exist")
    return found


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, object]]:
    return [dict(row) for row in rows]


def fetch_all(
    conn: sqlite3.Connection, query: str, params: tuple[object, ...] = ()
) -> list[dict[str, object]]:
    """Run a query and return every row as a dict."""
    return rows_to_dicts(conn.execute(query, params).fetchall())


def fetch_first(
    conn: sqlite3.Connection, query: str, params: tuple[object, ...] = ()
) -> sqlite3.Row | None:
    """First row of a query, or None: the clash/overlap probe shape."""
    row: sqlite3.Row | None = conn.execute(query, params).fetchone()
    return row


def fetch_count(conn: sqlite3.Connection, query: str, params: tuple[object, ...] = ()) -> int:
    """Single aggregate value (a COUNT/SUM query) as an int."""
    row = conn.execute(query, params).fetchone()
    return as_int(row[0]) if row is not None else 0


def fetch_by_id(
    conn: sqlite3.Connection, query: str, record_id: int, field: str, label: str
) -> dict[str, object]:
    """Validate an id argument, then fetch-or-raise for ``label``."""
    return fetch_one(conn, query, require_positive(record_id, field), label)


def require_list_options(limit: int | None, *filters: tuple[str, str, tuple[str, ...]]) -> None:
    """Validate a list limit and any non-empty choice filters."""
    if limit is not None:
        require_positive(limit, "limit")
    for value, field, choices in filters:
        if value:
            require_choice(value, field, choices)


def list_filtered(
    conn: sqlite3.Connection,
    select: str,
    filters: Sequence[tuple[str, int | str]],
    order_by: str,
    limit: int | None,
    *,
    choices: Sequence[tuple[str, str, tuple[str, ...]]] = (),
) -> list[dict[str, object]]:
    """List rows with the sentinel-filter shape every module uses.

    Each filter is ``(column, value)``; a zero id or empty string
    means "no filter", matching the CLI's optional flags. Columns
    come from the calling module's own literals, never from input.
    ``choices`` validates choice filters with the limit, in order.
    """
    require_list_options(limit, *choices)
    clauses = []
    params: list[object] = []
    for column, value in filters:
        sentinel = 0 if isinstance(value, int) else ""
        clauses.append(f"(? = {sentinel!r} OR {column} = ?)")
        params.extend((value, value))
    where = " AND ".join(clauses)
    query = f"{select} WHERE {where} ORDER BY {order_by}"
    if limit is None:
        return fetch_all(conn, query, tuple(params))
    return fetch_all(conn, query + " LIMIT ?", (*params, limit))
