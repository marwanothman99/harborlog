"""Bound hire mechanics: one fleet's spec, its public operations.

The hourly hire fleets (bikes, kayaks, paddleboards, jet skis and
dock carts) share one shape: a coded fleet item, a hire row joined
back to the item and customer, a lost write-off that retires the
item, and an overdue sweep past a family threshold. Each module
binds its spec and joined select once in a :class:`FleetBookings`
and re-exports the bound methods under its own public names, so
the forwarding wrappers live here exactly once. Family-specific
shape hooks in explicitly: ``decorate`` enriches a fetched hire
(jet-ski fuel figures), and the minimum billed hours, overdue
threshold and lost audit wording are bound per family. Creating,
hiring, returning and reporting keep their family signatures and
stay in the modules; the unbound mechanics stay in
``hire_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta

from moorwise import hire_common
from moorwise.hire_spec import FleetSpec

Decorator = Callable[[dict[str, object]], dict[str, object]]


class FleetBookings:
    """The shared hire-fleet mechanics bound to one family."""

    def __init__(
        self,
        spec: FleetSpec,
        select: str,
        *,
        code_key: str,
        lost_detail: str,
        minimum_hours: int | None = 1,
        alias: str = "h",
        field: str = "hire_id",
        overdue_after: timedelta | None = None,
        decorate: Decorator | None = None,
    ) -> None:
        self._spec = spec
        self._select = select
        self._code_key = code_key
        self._lost_detail = lost_detail
        self._minimum_hours = minimum_hours
        self._alias = alias
        self._field = field
        self._overdue_after = overdue_after
        self._decorate = decorate

    def get_item(self, conn: sqlite3.Connection, item_id: int) -> dict[str, object]:
        return hire_common.get_item(conn, self._spec, item_id, self._spec.hire_fk)

    def get_hire(self, conn: sqlite3.Connection, hire_id: int) -> dict[str, object]:
        hire = hire_common.get_hire(
            conn,
            self._spec,
            self._select,
            hire_id,
            alias=self._alias,
            field=self._field,
            minimum_hours=self._minimum_hours,
        )
        if self._decorate is not None:
            hire = self._decorate(hire)
        return hire

    def mark_lost(self, conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
        """Write off an item that never came back; it is retired."""
        hire_common.mark_lost(
            conn,
            actor,
            self._spec,
            self._select,
            hire_id,
            alias=self._alias,
            field=self._field,
            code_key=self._code_key,
            audit_detail=self._lost_detail,
            minimum_hours=self._minimum_hours,
        )
        return self.get_hire(conn, hire_id)

    def overdue_hires(
        self, conn: sqlite3.Connection, now: datetime | None = None
    ) -> list[dict[str, object]]:
        """Hires still out strictly past the family's threshold."""
        if self._overdue_after is None:
            raise RuntimeError("overdue_hires bound without a threshold")
        rows = hire_common.overdue_hires(
            conn,
            self._spec,
            self._select,
            alias=self._alias,
            now=now,
            after=self._overdue_after,
            minimum_hours=self._minimum_hours,
        )
        if self._decorate is not None:
            rows = [self._decorate(row) for row in rows]
        return rows
