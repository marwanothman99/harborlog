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
from collections.abc import Callable
from datetime import datetime

from moorwise import store, venue_common
from moorwise.errors import ValidationError
from moorwise.venue_common import VenueSpec

# Venue tables the bound facade may list by status.
_VENUE_TABLES = {
    "picnic_areas",
    "clubhouse_rooms",
    "gym_rooms",
    "observatory_decks",
    "sauna_rooms",
    "pool_lanes",
    "courts",
    "bowling_lanes",
    "arcade_rooms",
    "library_rooms",
}

Decorator = Callable[[sqlite3.Connection, dict[str, object]], dict[str, object]]
ExtraLines = Callable[[sqlite3.Connection, dict[str, object]], list[tuple[str, int, int]]]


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
    ) -> None:
        self.spec = spec
        self._decorate = decorate_booking
        self._list_extra_select = list_extra_select
        self._invoice_extra_lines = invoice_extra_lines

    def create(
        self,
        conn: sqlite3.Connection,
        actor: str,
        *,
        code: str,
        name: str,
        capacity: int,
        hourly_cents: int,
        deposit_cents: int | None = None,
        extra: tuple[tuple[str, object, str], ...] = (),
    ) -> dict[str, object]:
        return venue_common.create_venue(
            conn,
            actor,
            self.spec,
            code=code,
            name=name,
            capacity=capacity,
            hourly_cents=hourly_cents,
            deposit_cents=deposit_cents,
            extra=extra,
        )

    def get_venue(self, conn: sqlite3.Connection, venue_id: int) -> dict[str, object]:
        return venue_common.get_venue(conn, self.spec, venue_id)

    def list_venues(
        self, conn: sqlite3.Connection, *, status: str = "", limit: int = 500
    ) -> list[dict[str, object]]:
        """Coded venues of this family, optionally filtered by status."""
        if self.spec.venue_table not in _VENUE_TABLES:
            raise ValidationError("unknown_table", f"no venue writer for {self.spec.venue_table}")
        store.require_list_options(limit, (status, "status", venue_common.VENUE_STATUSES))
        query = (
            f"SELECT * FROM {self.spec.venue_table} "  # noqa: S608
            "WHERE (? = '' OR status = ?) ORDER BY code LIMIT ?"
        )
        return store.fetch_all(conn, query, (status, status, limit))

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
        self,
        conn: sqlite3.Connection,
        actor: str,
        *,
        venue_id: int,
        customer_id: int,
        starts_at: str,
        ends_at: str,
        guests: int,
    ) -> dict[str, object]:
        return venue_common.book_exclusive(
            conn,
            actor,
            self.spec,
            venue_id=venue_id,
            customer_id=customer_id,
            starts_at=starts_at,
            ends_at=ends_at,
            guests=guests,
            get_booking=self.get_booking,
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

    def report(
        self,
        conn: sqlite3.Connection,
        head: dict[str, object],
        *,
        deposits: bool = True,
    ) -> dict[str, object]:
        """Family ``head`` figures plus the shared booking tail:
        status counts, deposit totals (unless the family takes no
        deposit) and invoiced revenue by month."""
        counts = venue_common.booking_counts(conn, self.spec)
        tail: dict[str, object] = {
            "booked": counts["booked"],
            "completed": counts["completed"],
            "cancelled": counts["cancelled"],
        }
        if deposits:
            held, forfeited = venue_common.deposit_totals(conn, self.spec)
            tail["deposits_held_cents"] = held
            tail["deposits_forfeited_cents"] = forfeited
        tail["revenue_by_month"] = venue_common.revenue_by_month(conn, self.spec)
        return {**head, **tail}
