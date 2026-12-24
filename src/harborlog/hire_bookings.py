"""Bound hire mechanics: one fleet's spec, its public operations.

The hire fleets (bikes, kayaks, paddleboards, jet skis, dock
carts, dinghies, laundry machines and rental equipment) share one
shape: a coded fleet item and a hire row joined back to the item
and customer, listed by item, customer and status. The hourly
fleets add a lost write-off that retires the item and an overdue
sweep past a family threshold. Each module binds its spec and
joined select once in a :class:`FleetBookings` and re-exports the
bound methods under its own public names, so the forwarding
wrappers live here exactly once. Family-specific shape hooks in
explicitly: ``decorate`` enriches a fetched hire (jet-ski fuel
figures), and the list ordering, hire statuses, minimum billed
hours, overdue threshold and lost audit wording are bound per
family. Creating, hiring, returning and reporting keep their
family signatures and stay in the modules; the unbound mechanics
stay in ``hire_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import NamedTuple, Protocol

from harborlog import hire_common
from harborlog.hire_spec import HIRE_STATUSES, FleetSpec

Decorator = Callable[[dict[str, object]], dict[str, object]]
Row = dict[str, object]
Getter = Callable[[sqlite3.Connection, int], Row]
MarkLost = Callable[[sqlite3.Connection, str, int], Row]


class ListHires(Protocol):
    """Hires filtered by item, customer and status."""

    def __call__(
        self,
        conn: sqlite3.Connection,
        *,
        customer_id: int = 0,
        status: str = "",
        limit: int = 500,
        **item: int,
    ) -> list[Row]: ...


class OverdueHires(Protocol):
    """Hires still out strictly past the family's threshold."""

    def __call__(self, conn: sqlite3.Connection, now: datetime | None = None) -> list[Row]: ...


class FleetMethods(NamedTuple):
    """The operations a hire fleet re-exports under its own names."""

    get_item: Getter
    get_hire: Getter
    list_hires: ListHires
    mark_lost: MarkLost
    overdue_hires: OverdueHires


class FleetBookings:
    """The shared hire-fleet mechanics bound to one family."""

    def __init__(
        self,
        spec: FleetSpec,
        select: str,
        *,
        code_key: str = "",
        lost_detail: str = "",
        minimum_hours: int | None = 1,
        alias: str = "h",
        field: str = "hire_id",
        order_column: str = "hired_at",
        statuses: tuple[str, ...] = HIRE_STATUSES,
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
        self._order_column = order_column
        self._statuses = statuses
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

    def list_hires(
        self,
        conn: sqlite3.Connection,
        *,
        customer_id: int = 0,
        status: str = "",
        limit: int = 500,
        **item: int,
    ) -> list[dict[str, object]]:
        """Hires filtered by item, customer and status, oldest first.

        The item filter keeps the family's own keyword (``bike_id``,
        ``cart_id``, ...), taken from the spec's hire foreign key; a
        zero id or empty status means "no filter", matching the
        CLI's optional flags, and an unknown status is refused.
        """
        unexpected = sorted(set(item) - {self._spec.hire_fk})
        if unexpected:
            raise TypeError(f"list_hires() got an unexpected keyword argument {unexpected[0]!r}")
        rows = hire_common.list_hires(
            conn,
            self._spec,
            self._select,
            alias=self._alias,
            order_column=self._order_column,
            item_id=item.get(self._spec.hire_fk, 0),
            customer_id=customer_id,
            status=status,
            statuses=self._statuses,
            limit=limit,
            minimum_hours=self._minimum_hours,
        )
        if self._decorate is not None:
            rows = [self._decorate(row) for row in rows]
        return rows

    def mark_lost(self, conn: sqlite3.Connection, actor: str, hire_id: int) -> dict[str, object]:
        """Write off an item that never came back; it is retired."""
        if not self._code_key:
            raise RuntimeError("mark_lost bound without a code key")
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

    def bound_methods(self) -> FleetMethods:
        """Bound operations, for one-line re-export by the fleet."""
        return FleetMethods(
            self.get_item,
            self.get_hire,
            self.list_hires,
            self.mark_lost,
            self.overdue_hires,
        )
