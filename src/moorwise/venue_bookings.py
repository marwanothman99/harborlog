"""Bound venue mechanics: one family's spec, its public operations.

Each venue module binds its :class:`~moorwise.venue_common.VenueSpec`
once in a :class:`VenueBookings` and re-exports the bound methods
under its own public names (``get_lane``, ``book_room`` and so on),
so the forwarding wrappers live here exactly once instead of being
copied per family. Family-specific shape hooks in explicitly:
``decorate_booking`` enriches a fetched booking (catering lines,
reserved equipment), ``list_extra_select`` adds a computed column
to booking lists, and ``invoice_extra_lines`` appends invoice lines
after the hourly hire line. The unbound mechanics stay in
``venue_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import cast

from moorwise import booking_common, store, venue_common, venue_reports
from moorwise.errors import ValidationError
from moorwise.venue_columns import BOOKING_COLUMNS
from moorwise.venue_common import VenueSpec
from moorwise.venue_guards import BoundGuards
from moorwise.venue_spec import (
    BookingMethods,
    Decorator,
    ExtraLines,
    QuantityLines,
    VenueMethods,
    hire_lines,
    quantity_lines,
    venue_spec,
)
from moorwise.venue_sport_guards import SportGuards
from moorwise.venue_tables import FILTER_COLUMNS, VENUE_TABLES

__all__ = [
    "BookingMethods",
    "QuantityLines",
    "VenueBookings",
    "VenueMethods",
    "bind_venue",
    "hire_lines",
    "quantity_lines",
    "venue_spec",
]


class VenueBookings(BoundGuards, SportGuards, venue_reports.VenueReports):
    """The shared venue mechanics bound to one family's spec.

    Each venue module binds its spec once and re-exports the bound
    methods under its own public names (``get_lane``, ``book_room``
    and so on), so the forwarding wrappers live here exactly once.
    Family-specific shape hooks in explicitly: ``decorate_booking``
    enriches a fetched booking (catering lines, reserved equipment),
    ``list_extra_select`` adds a computed column to booking lists,
    and ``invoice_extra_lines`` appends invoice lines after the
    hourly hire line.
    """

    def __init__(
        self,
        spec: VenueSpec,
        *,
        decorate_booking: Decorator | None = None,
        list_extra_select: str = "",
        invoice_extra_lines: ExtraLines | None = None,
        venue_filters: tuple[tuple[str, tuple[str, ...]], ...] = (),
        choices: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.spec = spec
        self._decorate = decorate_booking
        self._list_extra_select = list_extra_select
        self._invoice_extra_lines = invoice_extra_lines
        self._venue_filters = venue_filters
        self._choices = choices or {}

    def parse_booking_window(self, starts_at: str, ends_at: str) -> None:
        """Bound a booking window to this family's maximum length."""
        venue_common.parse_booking_window(self.spec, starts_at, ends_at)

    def fields(self, values: Mapping[str, object], names: str) -> dict[str, object]:
        """Pick a family's columns out of its caller's locals, in order.

        A create/book leaf forwards most of its parameters to
        :meth:`create`/:meth:`insert_booking` under their own
        names, the cleaned choices under the column name; that
        forwarding is declared once as a space-separated string
        (``kind:clean_kind surface:clean_surface dugouts`` -- a
        ``column:local`` token where the spellings differ, as in
        the handler routes' ``same=``) instead of a page of
        ``field=field`` lines. A name the caller does not hold is
        a programming error, refused loudly rather than stored
        as a default.
        """
        picked: dict[str, object] = {}
        for token in names.split():
            column, _, local = token.partition(":")
            if (local or column) not in values:
                raise TypeError(f"fields() got no local value for {token!r}")
            picked[column] = values[local or column]
        return picked

    def create(
        self,
        conn: sqlite3.Connection,
        actor: str,
        shell: venue_common.VenueShell,
        *,
        prices: dict[str, object] | None = None,
        **fields: object,
    ) -> dict[str, object]:
        """Create a venue with its family columns as keyword fields,
        in column order; the ``prices`` mapping carries the hire
        prices (validated non-negative, stored after the checked
        fields in mapping order), the rest the caller has already
        checked."""
        priced = prices or {}
        overlap = sorted(set(priced) & set(fields))
        if overlap:
            raise ValidationError("unknown_table", f"no venue writer for {overlap[0]}")
        extra = tuple(
            [
                (column, int(value) if isinstance(value, bool) else value, "checked")
                for column, value in fields.items()
            ]
            + [(column, value, "non_negative") for column, value in priced.items()]
        )
        return venue_common.create_venue(conn, actor, self.spec, shell, extra=extra)

    def create_from(
        self,
        values: Mapping[str, object],
        fields: str = "",
        *,
        capacity: int | None = None,
        prices: str | None = None,
    ) -> dict[str, object]:
        """Create a venue from a create leaf's own locals.

        The shell (``code``, ``name``, ``capacity``,
        ``hourly_cents`` and ``deposit_cents`` where the family
        takes one) and the connection/actor ride in ``values``
        under their parameter names, so the leaf declares only
        its family columns as a :meth:`fields` string. The hire
        prices default to the priced lines' price columns picked
        from the same locals, in declaration order; a family
        whose validated non-negative columns are not exactly
        those declares them as a ``prices`` fields string.
        ``capacity`` overrides the local of that name for the
        families whose shell capacity is a fixed maximum.
        """
        if prices is None:
            priced: dict[str, object] = {}
            if isinstance(self._invoice_extra_lines, QuantityLines):
                for _label, _quantity, cents in self._invoice_extra_lines.items:
                    if cents not in priced:
                        priced[cents] = values[cents]
        else:
            priced = self.fields(values, prices)
        deposit = values.get("deposit_cents")
        shell = venue_common.VenueShell(
            str(values["code"]),
            str(values["name"]),
            capacity if capacity is not None else store.as_int(values["capacity"]),
            store.as_int(values["hourly_cents"]),
            None if deposit is None else store.as_int(deposit),
        )
        conn = cast(sqlite3.Connection, values["conn"])
        return self.create(
            conn, str(values["actor"]), shell, prices=priced, **self.fields(values, fields)
        )

    def get_venue(self, conn: sqlite3.Connection, venue_id: int) -> dict[str, object]:
        return venue_common.get_venue(conn, self.spec, venue_id)

    def list_venues(
        self,
        conn: sqlite3.Connection,
        *,
        status: str = "",
        limit: int = 500,
        **filters: str,
    ) -> list[dict[str, object]]:
        """Coded venues of this family, filtered by status and the
        family columns bound as ``venue_filters`` (kind, surface,
        ...), passed under their own names; empty values match
        everything and unknown choices are refused."""
        if self.spec.venue_table not in VENUE_TABLES:
            raise ValidationError("unknown_table", f"no venue writer for {self.spec.venue_table}")
        unexpected = sorted(set(filters) - {column for column, _ in self._venue_filters})
        if unexpected:
            raise TypeError(f"list_venues() got an unexpected keyword argument {unexpected[0]!r}")
        for column, _choices in self._venue_filters:
            if column not in FILTER_COLUMNS:
                raise ValidationError("unknown_table", f"no venue writer for {column}")
        bound = tuple(
            (column, filters.get(column, ""), choices) for column, choices in self._venue_filters
        )
        store.require_list_options(
            limit,
            (status, "status", venue_common.VENUE_STATUSES),
            *((value, column, choices) for column, value, choices in bound),
        )
        clauses = ["(? = '' OR status = ?)"]
        params: list[object] = [status, status]
        for column, value, _choices in bound:
            clauses.append(f"(? = '' OR {column} = ?)")
            params.extend((value, value))
        query = (
            f"SELECT * FROM {self.spec.venue_table} WHERE "  # noqa: S608
            + " AND ".join(clauses)
            + " ORDER BY code LIMIT ?"
        )
        return store.fetch_all(conn, query, (*params, limit))

    def set_venue_status(
        self,
        conn: sqlite3.Connection,
        actor: str,
        venue_id: int,
        status: str,
        now: datetime | None = None,
    ) -> dict[str, object]:
        return venue_common.set_venue_status(conn, actor, self.spec, venue_id, status, now)

    def book(
        self, conn: sqlite3.Connection, actor: str, shell: venue_common.BookingShell
    ) -> dict[str, object]:
        return venue_common.book_exclusive(
            conn, actor, self.spec, shell, get_booking=self.get_booking
        )

    def fetch_bookable(
        self,
        conn: sqlite3.Connection,
        venue_id: int,
        customer_id: int,
        guests: int = 0,
        guest_label: str = "guests",
    ) -> dict[str, object]:
        """Re-read venue and customer inside the caller's write
        transaction, gate both, and hold the party to capacity."""
        venue = venue_common.fetch_bookable(conn, self.spec, venue_id, customer_id)
        if guests:
            booking_common.require_guests_fit(
                guests,
                venue["capacity"],
                f"{guests} {guest_label} exceed {self.spec.label} " f"capacity {venue['capacity']}",
            )
        return venue

    @contextmanager
    def bookable(
        self,
        conn: sqlite3.Connection,
        venue_id: int,
        customer_id: int,
        guests: int = 0,
        guest_label: str = "guests",
    ) -> Iterator[dict[str, object]]:
        """The bookable venue row, held inside the write transaction.

        A book leaf re-reads its venue and customer inside
        ``BEGIN IMMEDIATE`` so the gates and the insert see one
        state; binding the transaction and the fetch together
        keeps that order in one place instead of a two-line
        preamble per family.
        """
        with store.write_transaction(conn):
            yield self.fetch_bookable(conn, venue_id, customer_id, guests, guest_label)

    def insert_booking(
        self,
        conn: sqlite3.Connection,
        actor: str,
        venue: dict[str, object],
        shell: venue_common.BookingShell,
        **extra_fields: object,
    ) -> dict[str, object]:
        """Insert a custom booking inside the caller's transaction.

        The family gates have already run against ``venue``; this
        refuses an overlapping window whole, snapshots the hourly
        rate and deposit, audits the booking and returns it. Extra
        columns carry the family's own fields and are restricted
        to the allowlist above; the unit prices declared through
        ``quantity_lines`` are snapshotted from the venue row here
        unless the caller already supplied them.
        """
        extra = tuple(
            (column, int(value) if isinstance(value, bool) else value)
            for column, value in extra_fields.items()
        )
        if isinstance(self._invoice_extra_lines, QuantityLines):
            supplied = {column for column, _value in extra}
            snapshot = []
            for _label, _quantity, cents in self._invoice_extra_lines.items:
                if cents not in supplied:
                    supplied.add(cents)
                    snapshot.append((cents, store.as_int(venue[cents])))
            extra = extra + tuple(snapshot)
        for column, _value in extra:
            if column not in BOOKING_COLUMNS:
                raise ValidationError("unknown_table", f"no venue writer for {column}")
        spec = self.spec
        booking_common.require_window_free(
            conn,
            table=spec.booking_table,
            parent_key=spec.parent_key,
            parent_id=shell.venue_id,
            starts_at=shell.starts_at,
            ends_at=shell.ends_at,
            code=spec.occupied_code,
            message=f"{spec.label} {venue['code']} already has booking {{clash}} in that window",
        )
        columns = [spec.parent_key, "customer_id", "starts_at", "ends_at", "guests"]
        values: list[object] = [
            shell.venue_id,
            shell.customer_id,
            shell.starts_at,
            shell.ends_at,
            shell.guests,
        ]
        for column, value in extra:
            columns.append(column)
            values.append(value)
        columns.extend(("hourly_cents", "deposit_cents"))
        values.extend((store.as_int(venue["hourly_cents"]), store.as_int(venue["deposit_cents"])))
        placeholders = ", ".join("?" for _ in values)
        booking_id = store.insert_row(
            conn,
            f"INSERT INTO {spec.booking_table} ({', '.join(columns)}, "  # noqa: S608
            "deposit_status, status, created_at) "
            f"VALUES ({placeholders}, 'held', 'booked', ?)",
            (*values, store.utc_now()),
        )
        store.audit(conn, actor, "book", spec.booking_entity, booking_id, str(venue["code"]))
        return self.get_booking(conn, booking_id)

    def book_from(
        self,
        values: Mapping[str, object],
        venue: dict[str, object],
        guests: int,
        fields: str = "",
        **extra: object,
    ) -> dict[str, object]:
        """Insert a booking from a book leaf's own locals.

        The connection, actor, customer and window ride in
        ``values`` under their parameter names and the party
        size is passed as ``guests`` (its parameter name is the
        family's own: players, archers, readers), so the leaf
        declares only its family columns as a :meth:`fields`
        string. The venue row was re-read inside the caller's
        write transaction, as :meth:`insert_booking` requires.
        """
        shell = venue_common.BookingShell(
            store.as_int(venue["id"]),
            store.as_int(values["customer_id"]),
            str(values["starts_at"]),
            str(values["ends_at"]),
            guests,
        )
        conn = cast(sqlite3.Connection, values["conn"])
        return self.insert_booking(
            conn,
            str(values["actor"]),
            venue,
            shell,
            **self.fields(values, fields),
            **extra,
        )

    def get_booking(self, conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
        booking = venue_common.get_booking_row(conn, self.spec, booking_id)
        if self._decorate is not None:
            booking = self._decorate(conn, booking)
        return booking

    def list_bookings(
        self, conn: sqlite3.Connection, *, status: str = "", limit: int = 500
    ) -> list[dict[str, object]]:
        return venue_common.list_booking_rows(
            conn, self.spec, status=status, limit=limit, extra_select=self._list_extra_select
        )

    def transition_booking(
        self, conn: sqlite3.Connection, actor: str, booking_id: int, target: str
    ) -> dict[str, object]:
        return venue_common.transition_booking(
            conn, actor, self.spec, booking_id, target, self.get_booking
        )

    def settle_deposit(
        self, conn: sqlite3.Connection, actor: str, booking_id: int, outcome: str
    ) -> dict[str, object]:
        """Return or forfeit a held deposit once the booking is finished.

        A cancelled booking's deposit can only be returned; forfeiting
        is for damage or mess left by a party that actually used the
        venue. Double settlement is refused, never silently repeated.
        """
        return venue_common.settle_deposit(
            conn, actor, self.spec, booking_id, outcome, self.get_booking
        )

    def invoice_booking(
        self, conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
    ) -> dict[str, object]:
        """Draft invoice per started hour at the snapshotted rate, once."""
        return venue_common.invoice_hourly(
            conn,
            actor,
            self.spec,
            booking_id,
            due_date,
            self.get_booking,
            extra_lines=self._invoice_extra_lines,
        )

    def venues(self) -> VenueMethods:
        """Bound venue operations, for one-line re-export by the family."""
        return VenueMethods(self.get_venue, self.list_venues, self.set_venue_status)

    def bookings(self) -> BookingMethods:
        """Bound booking operations, for one-line re-export by the family."""
        return BookingMethods(
            self.get_booking,
            self.list_bookings,
            self.transition_booking,
            self.settle_deposit,
            self.invoice_booking,
        )


def bind_venue(
    family: str,
    unit: str,
    max_hours: int,
    *,
    kinds: tuple[str, ...] = (),
    choices: dict[str, tuple[str, ...]] | None = None,
    extra_filters: tuple[tuple[str, tuple[str, ...]], ...] = (),
    priced_lines: tuple[tuple[str, str, str], ...] = (),
    hire: str = "",
    decorate_booking: Decorator | None = None,
    list_extra_select: str = "",
    invoice_extra_lines: ExtraLines | None = None,
    venue_table: str = "",
    booking_table: str = "",
    label: str = "",
    duplicate_code: str = "",
    occupied_code: str = "",
    deposits: bool = True,
) -> VenueBookings:
    """Bind one family's venue mechanics in a single declaration.

    The spec derives from the family/unit naming convention (see
    :func:`~moorwise.venue_spec.venue_spec`); ``kinds`` is the
    family's kind choices for the venue list filter and its
    ``kind`` report grouping, ``choices`` its other choice
    columns for report groupings by name, ``hire`` its
    snapshotted quantity invoice lines by item stem (see
    :func:`~moorwise.venue_spec.hire_lines`), ``priced_lines`` any
    further such lines whose columns break the stem convention,
    and the remaining keywords carry the genuine exceptions.
    """
    filters = ((("kind", kinds),) if kinds else ()) + extra_filters
    return VenueBookings(
        venue_spec(
            family,
            unit,
            timedelta(hours=max_hours),
            venue_table=venue_table,
            booking_table=booking_table,
            label=label,
            duplicate_code=duplicate_code,
            occupied_code=occupied_code,
            deposits=deposits,
        ),
        decorate_booking=decorate_booking,
        list_extra_select=list_extra_select,
        invoice_extra_lines=(
            quantity_lines(*hire_lines(hire), *priced_lines)
            if hire or priced_lines
            else invoice_extra_lines
        ),
        venue_filters=filters,
        choices={"kind": kinds, **(choices or {})} if kinds else choices,
    )
