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
from datetime import datetime, timedelta

from moorwise import booking_common, store, validate, venue_common, venue_reports
from moorwise.errors import ValidationError
from moorwise.venue_common import VenueSpec
from moorwise.venue_spec import (
    BookingMethods,
    Decorator,
    ExtraLines,
    QuantityLines,
    VenueMethods,
    quantity_lines,
    venue_spec,
)
from moorwise.venue_tables import BOOKING_COLUMNS, FILTER_COLUMNS, VENUE_TABLES

__all__ = [
    "BookingMethods",
    "QuantityLines",
    "VenueBookings",
    "VenueMethods",
    "bind_venue",
    "quantity_lines",
    "venue_spec",
]


class VenueBookings:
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
    ) -> None:
        self.spec = spec
        self._decorate = decorate_booking
        self._list_extra_select = list_extra_select
        self._invoice_extra_lines = invoice_extra_lines
        self._venue_filters = venue_filters

    def require_range(self, value: int, low: int, high: int, field: str) -> None:
        """Refuse a whole number outside ``low..high`` for this family."""
        venue_common.require_range(self.spec, value, low, high, field)

    def require_flag(self, value: bool, field: str) -> bool:
        """Refuse a non-boolean flag for this family."""
        return venue_common.require_flag(self.spec, value, field)

    def require_ceiling(self, kind: str, ceiling_cm: int, low: int, high: int) -> None:
        """Indoor ceiling held to the hall; none recorded outdoors."""
        venue_common.require_ceiling(self.spec, kind, ceiling_cm, low, high)

    def require_floodlit(self, kind: str, floodlit: bool) -> None:
        """Floodlights only outdoors, as a real boolean flag."""
        venue_common.require_floodlit(self.spec, kind, floodlit)

    def require_wind(self, venue: dict[str, object], wind_knots: int, limit: int) -> None:
        """No declared wind indoors; play stops over the limit."""
        venue_common.require_wind(self.spec, venue, wind_knots, limit)

    def require_daylight(self, venue: dict[str, object], starts_at: str, ends_at: str) -> None:
        """An unlit outdoor venue closes at dusk, same day only."""
        venue_common.require_daylight(self.spec, venue, starts_at, ends_at)

    def require_inventory(
        self, value: int, capacity: int, field: str, *, low: int = 0, noun: str = ""
    ) -> None:
        """Refuse inventory outside this venue's capacity."""
        venue_common.require_inventory(self.spec, value, capacity, field, low=low, noun=noun)

    def require_held(self, venue: dict[str, object], **items: venue_common.HeldItem) -> None:
        """Refuse equipment asks beyond what this venue holds."""
        venue_common.require_held(self.spec, venue, **items)

    def require_asked(self, venue: dict[str, object], **items: venue_common.HeldItem) -> None:
        """Refuse equipment asks beyond what this venue holds."""
        venue_common.require_asked(self.spec, venue, **items)

    def require_used(self, guests: int, guest_label: str, **fields: int) -> None:
        """Refuse equipment counts beyond the party asking for them,
        each ``field=value`` in order."""
        for field, value in fields.items():
            venue_common.require_used(self.spec.family, guest_label, value, guests, field)

    def optional_name(self, value: str, field: str) -> str:
        """An optional coach/instructor name under this family's
        ``invalid_<family>_<field>`` code."""
        return validate.require_optional_name(value, f"invalid_{self.spec.family}_{field}", field)

    def require_room_for(self, venue: dict[str, object], guests: int, noun: str) -> None:
        """Refuse a party beyond this venue's capacity."""
        venue_common.require_room_for(self.spec, venue, guests, noun)

    def require_advanced_instructor(self, label: str, instructor: str, *, needed: bool) -> None:
        """Refuse an advanced class with no named instructor."""
        venue_common.require_advanced_instructor(self.spec, label, instructor, needed=needed)

    def parse_booking_window(self, starts_at: str, ends_at: str) -> None:
        """Bound a booking window to this family's maximum length."""
        venue_common.parse_booking_window(self.spec, starts_at, ends_at)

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
            [(column, value, "checked") for column, value in fields.items()]
            + [(column, value, "non_negative") for column, value in priced.items()]
        )
        return venue_common.create_venue(conn, actor, self.spec, shell, extra=extra)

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
        extra = tuple(extra_fields.items())
        if isinstance(self._invoice_extra_lines, QuantityLines):
            supplied = {column for column, _value in extra}
            extra = extra + tuple(
                (cents, store.as_int(venue[cents]))
                for _label, _quantity, cents in self._invoice_extra_lines.items
                if cents not in supplied
            )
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

    def report(
        self,
        conn: sqlite3.Connection,
        head: dict[str, object] | None = None,
        *,
        count: str = "",
        venue_by: dict[str, tuple[str, ...]] | None = None,
        flagged: dict[str, str] | None = None,
        venue_sums: tuple[str | tuple[str, str], ...] = (),
        booking_sums: tuple[str | tuple[str, str], ...] = (),
        booking_by: dict[str, tuple[str, ...]] | None = None,
        deposits: bool = True,
    ) -> dict[str, object]:
        """The family report head plus the shared booking tail.

        The head is declared, in report order: the venue ``count``
        key, ``venue_by`` groupings (reported as
        ``<count>_by_<column>``), ``flagged`` venue counts under
        their own keys, venue and booking ``*_sums`` (a bare column
        name totals under itself; a ``(key, column)`` pair renames
        it), and ``booking_by`` groupings (``bookings_by_<column>``).
        Families with figures outside that shape pass a ready
        ``head`` dict instead. The tail is status counts, deposit
        totals (unless the family takes no deposit) and invoiced
        revenue by month.
        """
        figures: dict[str, object] = {}
        if count:
            figures[count] = venue_reports.venue_count(conn, self.spec)
        for column, choices in (venue_by or {}).items():
            figures[f"{count}_by_{column}"] = venue_reports.venues_by(
                conn, self.spec, column, choices
            )
        for key, column in (flagged or {}).items():
            figures[key] = venue_reports.venues_flagged(conn, self.spec, column)
        if venue_sums:
            figures.update(venue_reports.venue_sums(conn, self.spec, _sum_items(venue_sums)))
        if booking_sums:
            figures.update(venue_reports.booking_sums(conn, self.spec, _sum_items(booking_sums)))
        for column, choices in (booking_by or {}).items():
            figures[f"bookings_by_{column}"] = venue_reports.bookings_by(
                conn, self.spec, column, choices
            )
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
        return venue_reports.venue_count(conn, self.spec)

    def venues_flagged(self, conn: sqlite3.Connection, column: str) -> int:
        return venue_reports.venues_flagged(conn, self.spec, column)

    def venue_sum(self, conn: sqlite3.Connection, column: str) -> int:
        return venue_reports.venue_sum(conn, self.spec, column)

    def venues_by(
        self, conn: sqlite3.Connection, column: str, choices: tuple[str, ...]
    ) -> dict[str, int]:
        return venue_reports.venues_by(conn, self.spec, column, choices)

    def bookings_by(
        self, conn: sqlite3.Connection, column: str, choices: tuple[str, ...]
    ) -> dict[str, int]:
        return venue_reports.bookings_by(conn, self.spec, column, choices)

    def venue_sums(self, conn: sqlite3.Connection, **items: str) -> dict[str, int]:
        """Inventory totals as ``report_key=column`` pairs, in order."""
        return venue_reports.venue_sums(conn, self.spec, tuple(items.items()))

    def booking_sums(self, conn: sqlite3.Connection, **items: str) -> dict[str, int]:
        """Live booking totals as ``report_key=column`` pairs, in order."""
        return venue_reports.booking_sums(conn, self.spec, tuple(items.items()))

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


def _sum_items(
    sums: tuple[str | tuple[str, str], ...],
) -> tuple[tuple[str, str], ...]:
    """Normalise report sums: a bare column totals under itself."""
    return tuple((item, item) if isinstance(item, str) else item for item in sums)


def bind_venue(
    family: str,
    unit: str,
    max_hours: int,
    *,
    kinds: tuple[str, ...] = (),
    extra_filters: tuple[tuple[str, tuple[str, ...]], ...] = (),
    priced_lines: tuple[tuple[str, str, str], ...] = (),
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
    family's kind choices for the venue list filter, ``priced_lines``
    its snapshotted quantity invoice lines, and the remaining
    keywords carry the genuine exceptions.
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
            quantity_lines(*priced_lines) if priced_lines else invoice_extra_lines
        ),
        venue_filters=filters,
    )
