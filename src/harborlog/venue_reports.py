"""Aggregate figures for venue family reports.

Every venue report head is the same handful of aggregates over the
family's two tables: how many venues, grouped by kind or another
choice column, inventory totals, and live booking totals grouped
or summed by the family's own fields. Cancelled bookings never
happened, so booking aggregates exclude them throughout. Column
names are interpolated into SQL, so they are restricted to the
closed ``REPORT_COLUMNS`` allowlist in ``venue_tables`` rather
than trusted from callers. The bound facade in ``venue_bookings``
carries the spec; these are the unbound mechanics.
"""

from __future__ import annotations

import sqlite3
from typing import NamedTuple

from harborlog import store, venue_common
from harborlog.errors import ValidationError
from harborlog.venue_common import VenueSpec
from harborlog.venue_tables import REPORT_COLUMNS


class ReportSpec(NamedTuple):
    """One family's declared report head, bound at ``bind_venue``.

    Each field is the declared string form :meth:`VenueReports.report`
    accepts for the same-named argument; empty means undeclared, so
    groupings derive from the bound choices as before.
    """

    venue_by: str = ""
    flagged: str = ""
    venue_sums: str = ""
    booking_sums: str = ""
    booking_by: str = ""


def _report_column(column: str) -> str:
    if column not in REPORT_COLUMNS:
        raise ValidationError("unknown_table", f"no venue writer for {column}")
    return column


def venue_count(conn: sqlite3.Connection, spec: VenueSpec) -> int:
    """How many venues the family has, whatever their status."""
    query = f"SELECT COUNT(*) FROM {spec.venue_table}"  # noqa: S608
    return store.fetch_count(conn, query)


def venues_flagged(conn: sqlite3.Connection, spec: VenueSpec, column: str) -> int:
    """Venues whose boolean ``column`` is set (floodlit, heated)."""
    query = (
        f"SELECT COUNT(*) FROM {spec.venue_table} "  # noqa: S608
        f"WHERE {_report_column(column)} = 1"
    )
    return store.fetch_count(conn, query)


def venue_sum(conn: sqlite3.Connection, spec: VenueSpec, column: str) -> int:
    """One inventory total across the family's venues."""
    query = (
        f"SELECT COALESCE(SUM({_report_column(column)}), 0) "  # noqa: S608
        f"FROM {spec.venue_table}"
    )
    return store.fetch_count(conn, query)


def venues_by(
    conn: sqlite3.Connection, spec: VenueSpec, column: str, choices: tuple[str, ...]
) -> dict[str, int]:
    """Venue counts grouped by ``column``, zero-filled by choice."""
    query = (
        f"SELECT {_report_column(column)}, COUNT(*) "  # noqa: S608
        f"FROM {spec.venue_table} GROUP BY {column}"
    )
    return store.grouped_counts(conn, query, choices)


def bookings_by(
    conn: sqlite3.Connection, spec: VenueSpec, column: str, choices: tuple[str, ...]
) -> dict[str, int]:
    """Live booking counts grouped by ``column``, zero-filled."""
    query = (
        f"SELECT {_report_column(column)}, COUNT(*) "  # noqa: S608
        f"FROM {spec.booking_table} "
        f"WHERE status != 'cancelled' GROUP BY {column}"
    )
    return store.grouped_counts(conn, query, choices)


def _sums(
    conn: sqlite3.Connection, table: str, items: tuple[tuple[str, str], ...], where: str
) -> dict[str, int]:
    columns = [_report_column(column) for _key, column in items]
    select = ", ".join(f"COALESCE(SUM({column}), 0) AS {column}" for column in columns)
    row = store.fetch_all(conn, f"SELECT {select} FROM {table}{where}")[0]  # noqa: S608
    return {key: store.as_int(row[column]) for key, column in items}


def _venue_sums(
    conn: sqlite3.Connection, spec: VenueSpec, items: tuple[tuple[str, str], ...]
) -> dict[str, int]:
    """Inventory totals keyed for the report head.

    Each item is ``(report key, venue column)``; the key may
    rename the column (``heated_studios`` for ``heated``).
    """
    return _sums(conn, spec.venue_table, items, "")


def _booking_sums(
    conn: sqlite3.Connection, spec: VenueSpec, items: tuple[tuple[str, str], ...]
) -> dict[str, int]:
    """Live booking totals keyed for the report head.

    Each item is ``(report key, booking column)`` and cancelled
    bookings are excluded, as in :func:`bookings_by`.
    """
    return _sums(conn, spec.booking_table, items, " WHERE status != 'cancelled'")


def _sum_items(
    sums: str | tuple[str | tuple[str, str], ...],
) -> tuple[tuple[str, str], ...]:
    """Normalise report sums: a bare column totals under itself.

    The declared form is one space-separated string of columns,
    with ``key:column`` where the report key renames the column
    (``players:guests``); the tuple form stays for callers that
    build their sums programmatically.
    """
    if isinstance(sums, str):
        return tuple((token.split(":", 1)[0], token.split(":", 1)[-1]) for token in sums.split())
    return tuple((item, item) if isinstance(item, str) else item for item in sums)


def _flagged_items(flagged: dict[str, str] | str | None, count: str) -> tuple[tuple[str, str], ...]:
    """Normalise flagged venue counts to ``(report key, column)``.

    The declared form is one space-separated string of boolean
    columns, reported as ``<column>_<count>`` (``floodlit`` over
    ``diamonds`` is ``floodlit_diamonds``), with ``key:column``
    where the key is not that derivation; the dict form stays
    for callers that build their flags programmatically.
    """
    if flagged is None:
        return ()
    if isinstance(flagged, str):
        items = []
        for token in flagged.split():
            if ":" in token:
                key, column = token.split(":", 1)
            else:
                column = token
                key = f"{column}_{count}" if count else column
            items.append((key, column))
        return tuple(items)
    return tuple(flagged.items())


class VenueReports:
    """The bound report figures for one venue family.

    ``VenueBookings`` inherits these beside its booking mechanics;
    the spec arrives on ``self`` from the facade constructor.
    """

    spec: VenueSpec
    _choices: dict[str, tuple[str, ...]]
    _report_spec: ReportSpec

    def _groupings(
        self, by: dict[str, tuple[str, ...]] | str | None
    ) -> tuple[tuple[str, tuple[str, ...]], ...]:
        """Normalise report groupings to ``(column, choices)``.

        The declared form is one space-separated string of choice
        columns, resolved against the choices the family bound
        through ``bind_venue`` (its ``kinds`` as ``kind``, the
        shared class levels as ``level``); the dict form stays
        for callers that build their groupings programmatically.
        A column with no bound choices is a programming error,
        refused loudly rather than grouped by nothing.
        """
        if by is None:
            return ()
        if isinstance(by, dict):
            return tuple(by.items())
        groupings = []
        for column in by.split():
            choices = self._choices.get(column)
            if choices is None and column == "level":
                choices = venue_common.LEVELS
            if choices is None:
                raise TypeError(f"report() got no bound choices for {column!r}")
            groupings.append((column, choices))
        return tuple(groupings)

    def report(
        self,
        conn: sqlite3.Connection,
        head: dict[str, object] | None = None,
        *,
        count: str | None = None,
        venue_by: dict[str, tuple[str, ...]] | str | None = None,
        flagged: dict[str, str] | str | None = None,
        venue_sums: str | tuple[str | tuple[str, str], ...] | None = None,
        booking_sums: str | tuple[str | tuple[str, str], ...] | None = None,
        booking_by: dict[str, tuple[str, ...]] | str | None = None,
        deposits: bool = True,
    ) -> dict[str, object]:
        """The family report head plus the shared booking tail.

        The head is declared, in report order: the venue ``count``
        key (the unit plural unless declared; ``""`` where a ready
        ``head`` carries its own count), ``venue_by`` groupings
        (one string of choice columns
        bound through ``bind_venue``, reported as
        ``<count>_by_<column>``), ``flagged`` venue counts (a
        space-separated string of boolean columns, reported as
        ``<column>_<count>`` unless a ``key:column`` token renames
        it), venue and booking ``*_sums`` (likewise one string of
        columns, a bare column totalling under itself and
        ``key:column`` renaming it), and ``booking_by`` groupings
        (``bookings_by_<column>``).
        Arguments left undeclared take the family's bound report
        spec (declared once at ``bind_venue``); an explicit empty
        string declares none. Groupings still undeclared derive
        from the bound choices: venues by kind, the unit's size
        column and surface where the family bound them, bookings
        by format, purpose, division and level where it bound the
        first three; a family whose groupings differ declares
        them, and a ready ``head`` suppresses derivation.
        Families with figures outside that shape pass a ready
        ``head`` dict instead. The tail is status counts, deposit
        totals (unless the family takes no deposit) and invoiced
        revenue by month.
        """
        bound = self._report_spec
        if venue_by is None:
            venue_by = bound.venue_by or None
        if booking_by is None:
            booking_by = bound.booking_by or None
        if flagged is None:
            flagged = bound.flagged or None
        if venue_sums is None:
            venue_sums = bound.venue_sums
        if booking_sums is None:
            booking_sums = bound.booking_sums
        if head is None:
            if venue_by is None and "kind" in self._choices:
                size = f"{self.spec.unit}_size"
                venue_by = "kind" + (f" {size}" if size in self._choices else "")
                if "surface" in self._choices:
                    venue_by += " surface"
            if booking_by is None and {"format", "purpose", "division"} <= set(self._choices):
                booking_by = "format purpose division level"
        if count is None:
            unit = self.spec.unit
            count = unit + ("es" if unit.endswith(("s", "x", "ch", "sh")) else "s") if unit else ""
        figures: dict[str, object] = {}
        if count:
            figures[count] = venue_count(conn, self.spec)
        for column, choices in self._groupings(venue_by):
            figures[f"{count}_by_{column}"] = venues_by(conn, self.spec, column, choices)
        for key, column in _flagged_items(flagged, count):
            figures[key] = venues_flagged(conn, self.spec, column)
        if venue_sums:
            figures.update(_venue_sums(conn, self.spec, _sum_items(venue_sums)))
        if booking_sums:
            figures.update(_booking_sums(conn, self.spec, _sum_items(booking_sums)))
        for column, choices in self._groupings(booking_by):
            figures[f"bookings_by_{column}"] = bookings_by(conn, self.spec, column, choices)
        figures.update(head or {})
        counts = venue_common.booking_counts(conn, self.spec)
        figures["booked"] = counts["booked"]
        figures["completed"] = counts["completed"]
        figures["cancelled"] = counts["cancelled"]
        if deposits:
            held, forfeited = venue_common.deposit_totals(conn, self.spec)
            figures["deposits_held_cents"] = held
            figures["deposits_forfeited_cents"] = forfeited
        figures["revenue_by_month"] = venue_common.revenue_by_month(conn, self.spec)
        return figures

    def venue_count(self, conn: sqlite3.Connection) -> int:
        return venue_count(conn, self.spec)

    def venues_flagged(self, conn: sqlite3.Connection, column: str) -> int:
        return venues_flagged(conn, self.spec, column)

    def venue_sum(self, conn: sqlite3.Connection, column: str) -> int:
        return venue_sum(conn, self.spec, column)

    def venues_by(
        self, conn: sqlite3.Connection, column: str, choices: tuple[str, ...]
    ) -> dict[str, int]:
        return venues_by(conn, self.spec, column, choices)

    def bookings_by(
        self, conn: sqlite3.Connection, column: str, choices: tuple[str, ...]
    ) -> dict[str, int]:
        return bookings_by(conn, self.spec, column, choices)

    def venue_sums(self, conn: sqlite3.Connection, **items: str) -> dict[str, int]:
        """Inventory totals as ``report_key=column`` pairs, in order."""
        return _venue_sums(conn, self.spec, tuple(items.items()))

    def booking_sums(self, conn: sqlite3.Connection, **items: str) -> dict[str, int]:
        """Live booking totals as ``report_key=column`` pairs, in order."""
        return _booking_sums(conn, self.spec, tuple(items.items()))
