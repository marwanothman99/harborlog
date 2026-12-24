"""Bound job mechanics: one family's table, its public operations.

The scheduled-job families (antifouling, carpentry, diving, engine,
plumbing, rigging, electronics and valeting work) share one shape:
a job is scheduled against a vessel, completed or cancelled from
``scheduled``, listed by vessel, customer, kind and status,
invoiced once afterwards, and overdue while still scheduled past
its date. Each module binds its table, entity and joined select
once in a :class:`JobBookings` and re-exports the bound methods
under its own public names, so the forwarding wrappers live here
exactly once instead of being copied per family. Family-specific
shape hooks in explicitly: ``decorate`` enriches a fetched job
(electronics warranty fields), ``kinds`` names the kind choices a
kind-filtered list validates against, ``extra_filter`` binds one
family list filter (plumbing urgency, valeting package),
``invoice_lines`` prices a
completed job (refusing a zero charge with the family's own error
code), and the overdue select and ordering can differ from the
plain joined select (engine totals, plumbing urgency). Scheduling
keeps its family signature and stays in the modules; the unbound
mechanics stay in ``jobs_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from datetime import date
from typing import NamedTuple, Protocol

from harborlog import jobs_common, store
from harborlog.errors import ValidationError

Decorator = Callable[[dict[str, object]], dict[str, object]]
InvoiceLines = Callable[[sqlite3.Connection, int, dict[str, object]], list[tuple[str, int, int]]]
Row = dict[str, object]
Getter = Callable[[sqlite3.Connection, int], Row]
Transition = Callable[[sqlite3.Connection, str, int], Row]


class ListJobs(Protocol):
    """Jobs filtered by vessel, customer, kind and status."""

    def __call__(
        self,
        conn: sqlite3.Connection,
        *,
        vessel_id: int = 0,
        customer_id: int = 0,
        kind: str = "",
        status: str = "",
        limit: int = 500,
        **extra: object,
    ) -> list[Row]: ...


class InvoiceJob(Protocol):
    """Invoice a completed job once, as a draft."""

    def __call__(
        self, conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
    ) -> Row: ...


class OverdueJobs(Protocol):
    """Scheduled jobs whose date is strictly before today."""

    def __call__(self, conn: sqlite3.Connection, today: date | None = None) -> list[Row]: ...


class JobMethods(NamedTuple):
    """The operations a job family re-exports under its own names."""

    get_job: Getter
    list_jobs: ListJobs
    complete_job: Transition
    cancel_job: Transition
    invoice_job: InvoiceJob
    overdue_jobs: OverdueJobs


JOB_STATUSES = ("scheduled", "done", "cancelled")


class JobBookings:
    """The shared scheduled-job mechanics bound to one family."""

    def __init__(
        self,
        table: str,
        entity: str,
        select: str,
        *,
        decorate: Decorator | None = None,
        kinds: Sequence[str] = (),
        extra_filter: tuple[str, str, str] | None = None,
        invoice_lines: InvoiceLines | None = None,
        overdue_select: str = "",
        overdue_order: str = "j.scheduled_on, j.id",
    ) -> None:
        self._table = table
        self._entity = entity
        self._select = select
        self._decorate = decorate
        self._kinds = tuple(kinds)
        self._extra_filter = extra_filter
        self._invoice_lines = invoice_lines
        self._overdue_select = overdue_select or select
        self._overdue_order = overdue_order

    def get_job(self, conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
        job = jobs_common.get_record(conn, self._select, job_id, "job_id", self._entity)
        if self._decorate is not None:
            job = self._decorate(job)
        return job

    def _extra(self, extra: dict[str, object]) -> list[tuple[str, int | str]]:
        if self._extra_filter is None:
            if extra:
                name = sorted(extra)[0]
                raise TypeError(f"list_jobs() got an unexpected keyword argument {name!r}")
            return []
        name, column, kind = self._extra_filter
        unexpected = sorted(set(extra) - {name})
        if unexpected:
            raise TypeError(f"list_jobs() got an unexpected keyword argument {unexpected[0]!r}")
        value = extra.get(name, False if kind == "bool" else 0)
        if kind == "bool":
            if not isinstance(value, bool):
                raise ValidationError("invalid_boolean", f"{name} must be a boolean")
            return [(column, int(value))]
        if not isinstance(value, int):
            raise TypeError(f"list_jobs() {name} must be an integer")
        return [(column, value)]

    def _list(
        self,
        conn: sqlite3.Connection,
        filters: list[tuple[str, int | str]],
        options: tuple[tuple[str, str, tuple[str, ...]], ...],
        limit: int,
    ) -> list[dict[str, object]]:
        store.require_list_options(limit, *options)
        rows = jobs_common.list_filtered(conn, self._select, filters, "j.scheduled_on, j.id", limit)
        if self._decorate is not None:
            rows = [self._decorate(row) for row in rows]
        return rows

    def list_jobs(
        self,
        conn: sqlite3.Connection,
        *,
        vessel_id: int = 0,
        customer_id: int = 0,
        kind: str = "",
        status: str = "",
        limit: int = 500,
        **extra: object,
    ) -> list[dict[str, object]]:
        """Jobs filtered by vessel, customer, kind and status, oldest first.

        A zero id or empty status/kind means "no filter", matching
        the CLI's optional flags; an unknown status or kind is
        refused rather than silently matching nothing. Kind only
        filters families that bound ``kinds``; passing it to a
        kindless family is refused like any unexpected keyword. A
        family may bind one extra filter (plumbing urgency,
        valeting package), passed under its own name.
        """
        if kind and not self._kinds:
            raise TypeError("list_jobs() got an unexpected keyword argument 'kind'")
        filters: list[tuple[str, int | str]] = [
            ("j.vessel_id", vessel_id),
            ("j.customer_id", customer_id),
        ]
        options: list[tuple[str, str, tuple[str, ...]]] = []
        if self._kinds:
            filters.append(("j.kind", kind))
            options.append((kind, "kind", self._kinds))
        filters.append(("j.status", status))
        filters.extend(self._extra(extra))
        options.append((status, "status", JOB_STATUSES))
        return self._list(conn, filters, tuple(options), limit)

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

    def invoice_job(
        self, conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
    ) -> dict[str, object]:
        """Invoice a completed job once, as a draft, at its booked price.

        The family's ``invoice_lines`` prices the job inside the
        invoice-once transaction and refuses a zero charge whole;
        the link and audit land in the same transaction, so a second
        invoicing cannot slip between check and link.
        """
        if self._invoice_lines is None:
            raise RuntimeError("invoice_job bound without invoice lines")
        with jobs_common.invoicing(
            conn, self._entity, job_id, self.get_job, due_date, "done", f"{self._entity}_not_done"
        ) as job:
            lines = self._invoice_lines(conn, job_id, job)
            jobs_common.link_invoice(
                conn,
                actor,
                self._table,
                self._entity,
                job_id,
                store.as_int(job["customer_id"]),
                due_date,
                lines,
            )
        return self.get_job(conn, job_id)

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

    def bound_methods(self) -> JobMethods:
        """Bound operations, for one-line re-export by the family."""
        return JobMethods(
            self.get_job,
            self.list_jobs,
            self.complete_job,
            self.cancel_job,
            self.invoice_job,
            self.overdue_jobs,
        )
