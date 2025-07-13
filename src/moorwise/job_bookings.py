"""Bound job mechanics: one family's table, its public operations.

The scheduled-job families (antifouling, carpentry, diving, engine,
plumbing, rigging, electronics and valeting work) share one shape:
a job is scheduled against a vessel, completed or cancelled from
``scheduled``, invoiced once afterwards, and overdue while still
scheduled past its date. Each module binds its table, entity and
joined select once in a :class:`JobBookings` and re-exports the
bound methods under its own public names, so the forwarding
wrappers live here exactly once instead of being copied per family.
Family-specific shape hooks in explicitly: ``decorate`` enriches a
fetched job (electronics warranty fields), and the overdue select
and ordering can differ from the plain joined select (engine totals,
plumbing urgency). Scheduling, listing and invoicing keep their
family signatures and stay in the modules; the unbound mechanics
stay in ``jobs_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date

from moorwise import jobs_common

Decorator = Callable[[dict[str, object]], dict[str, object]]


class JobBookings:
    """The shared scheduled-job mechanics bound to one family."""

    def __init__(
        self,
        table: str,
        entity: str,
        select: str,
        *,
        decorate: Decorator | None = None,
        overdue_select: str = "",
        overdue_order: str = "j.scheduled_on, j.id",
    ) -> None:
        self._table = table
        self._entity = entity
        self._select = select
        self._decorate = decorate
        self._overdue_select = overdue_select or select
        self._overdue_order = overdue_order

    def get_job(self, conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
        job = jobs_common.get_record(conn, self._select, job_id, "job_id", self._entity)
        if self._decorate is not None:
            job = self._decorate(job)
        return job

    def _transition(
        self, conn: sqlite3.Connection, actor: str, job_id: int, target: str, action: str
    ) -> dict[str, object]:
        return jobs_common.transition(
            conn,
            actor,
            self._table,
            self._entity,
            job_id,
            self.get_job,
            "scheduled",
            target,
            action,
        )

    def complete_job(self, conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
        """Record the work as done; only then can it be invoiced."""
        return self._transition(conn, actor, job_id, "done", "complete")

    def cancel_job(self, conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
        """Cancel a scheduled job; it is never billed and frees the slot."""
        return self._transition(conn, actor, job_id, "cancelled", "cancel")

    def overdue_jobs(
        self, conn: sqlite3.Connection, today: date | None = None
    ) -> list[dict[str, object]]:
        """Scheduled jobs whose date is strictly before ``today``, oldest first."""
        rows = jobs_common.overdue_records(
            conn,
            self._overdue_select,
            jobs_common.require_today(today),
            "j.status = 'scheduled'",
            "j.scheduled_on",
            self._overdue_order,
        )
        if self._decorate is not None:
            rows = [self._decorate(row) for row in rows]
        return rows
