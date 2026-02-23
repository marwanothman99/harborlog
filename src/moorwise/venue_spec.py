"""One venue family's spec derivation and bound-method shapes.

Families name their tables, entities and error codes after the
family and unit, so :func:`venue_spec` derives the whole
:class:`~moorwise.venue_common.VenueSpec` from that convention and
only genuine exceptions are passed explicitly. The method-shape
protocols and tuples describe what a family re-exports under its
own public names; :class:`~moorwise.venue_bookings.VenueBookings`
carries the operations themselves.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import NamedTuple, Protocol

from moorwise import store
from moorwise.venue_common import VenueSpec

Decorator = Callable[[sqlite3.Connection, dict[str, object]], dict[str, object]]
ExtraLines = Callable[[sqlite3.Connection, dict[str, object]], list[tuple[str, int, int]]]
Row = dict[str, object]
Getter = Callable[[sqlite3.Connection, int], Row]
Transition = Callable[[sqlite3.Connection, str, int, str], Row]


class ListVenues(Protocol):
    """Coded venues filtered by status and the bound family columns."""

    def __call__(
        self, conn: sqlite3.Connection, *, status: str = "", limit: int = 500, **filters: str
    ) -> list[Row]: ...


class SetVenueStatus(Protocol):
    """Move a venue to a new status, guarding future bookings."""

    def __call__(
        self,
        conn: sqlite3.Connection,
        actor: str,
        venue_id: int,
        status: str,
        now: datetime | None = None,
    ) -> Row: ...


class ListBookings(Protocol):
    """Bookings filtered by status, newest window first."""

    def __call__(
        self, conn: sqlite3.Connection, *, status: str = "", limit: int = 500
    ) -> list[Row]: ...


class InvoiceBooking(Protocol):
    """Draft invoice for a completed booking, once only."""

    def __call__(
        self, conn: sqlite3.Connection, actor: str, *, booking_id: int, due_date: str
    ) -> Row: ...


class VenueMethods(NamedTuple):
    """The venue-side operations a family re-exports under its own names."""

    get_venue: Getter
    list_venues: ListVenues
    set_venue_status: SetVenueStatus


class BookingMethods(NamedTuple):
    """The booking-side operations a family re-exports under its own names."""

    get_booking: Getter
    list_bookings: ListBookings
    transition_booking: Transition
    settle_deposit: Transition
    invoice_booking: InvoiceBooking


def venue_spec(
    family: str,
    unit: str,
    max_booking: timedelta,
    *,
    venue_table: str = "",
    booking_table: str = "",
    label: str = "",
    duplicate_code: str = "",
    occupied_code: str = "",
    deposits: bool = True,
) -> VenueSpec:
    """Derive one family's spec from its naming convention.

    Families name their tables ``<family>_<unit>s`` /
    ``<family>_bookings``, their entities ``<family>_<unit>`` /
    ``<family>_booking`` and their error codes after the family and
    unit, so only genuine exceptions (the courts tables, the
    clubhouse and gym duplicate codes, the gym's full-room code and
    its lack of a deposit) are passed explicitly.
    """
    entity = family if family == unit else f"{family}_{unit}"
    text = label or entity.replace("_", " ")
    return VenueSpec(
        venue_table=venue_table or f"{family}_{unit}s",
        booking_table=booking_table or f"{family}_bookings",
        parent_key=f"{unit}_id",
        venue_entity=entity,
        booking_entity=f"{family}_booking",
        id_field=f"{unit}_id",
        code_alias=f"{unit}_code",
        label=text,
        booking_label=f"{family} booking",
        duplicate_code=duplicate_code or f"duplicate_{family}_code",
        not_available_code=f"{entity}_not_available",
        occupied_code=occupied_code or f"{entity}_occupied",
        has_future_code=f"{entity}_has_future_bookings",
        invalid_transition_code=f"invalid_{family}_transition",
        interval_code=f"invalid_{family}_interval",
        too_long_code=f"{family}_booking_too_long",
        max_booking=max_booking,
        invoice_label=text.capitalize(),
        family=family,
        unit=unit,
        not_finished_code=f"{family}_booking_not_finished" if deposits else "",
        deposit_settled_code=f"{family}_deposit_already_settled" if deposits else "",
        forfeit_code=f"{family}_deposit_forfeit_needs_completed" if deposits else "",
        not_completed_code=f"{family}_booking_not_completed",
        already_invoiced_code=f"{family}_booking_already_invoiced",
    )


class QuantityLines:
    """Invoice lines for snapshotted quantities on the booking row.

    Each item is ``(label, quantity field, unit-price field)``; a
    zero quantity contributes no line. The unit-price fields are
    also the price columns ``insert_booking`` snapshots from the
    venue row, so a family declares its priced extras once here
    instead of repeating the snapshot at every booking site.
    """

    def __init__(self, items: tuple[tuple[str, str, str], ...]) -> None:
        self.items = items

    def __call__(
        self, conn: sqlite3.Connection, booking: dict[str, object]
    ) -> list[tuple[str, int, int]]:
        del conn  # quantities and unit prices ride on the booking row
        return [
            (label, store.as_int(booking[quantity]), store.as_int(booking[cents]))
            for label, quantity, cents in self.items
            if store.as_int(booking[quantity])
        ]


def quantity_lines(*items: tuple[str, str, str]) -> QuantityLines:
    """Bind priced quantity extras for one venue family."""
    return QuantityLines(items)


_UNCOUNTABLE_HIRE = {"eyewear", "headgear"}


def hire_lines(hire: str) -> tuple[tuple[str, str, str], ...]:
    """Derive priced hire lines from their item stems.

    Most families hire equipment by the same naming convention:
    a ``ball`` stem is the ``Ball hire`` invoice line over the
    ``balls_used`` quantity at ``ball_cents``, a ``shin_guard``
    stem the ``Shin guard hire`` line over ``shin_guards_used``
    at ``shin_guard_cents``. Declaring the stems once
    (``hire="ball bib shoe"``) keeps that convention in one
    place instead of a tuple per item per family. A stem whose
    label breaks the convention carries it after ``=`` with
    underscores for spaces (``ball=Balls``,
    ``keeper_kit=Goalkeeper_kit_hire``); items whose quantity
    or price column breaks it stay explicit ``priced_lines``.
    """
    lines = []
    for token in hire.split():
        stem, _, label = token.partition("=")
        if stem in _UNCOUNTABLE_HIRE:
            quantity = f"{stem}_used"
        elif stem.endswith("harness"):
            quantity = f"{stem}es_used"
        else:
            quantity = f"{stem}s_used"
        lines.append(
            (
                label.replace("_", " ") or f"{stem.replace('_', ' ').capitalize()} hire",
                quantity,
                f"{stem}_cents",
            )
        )
    return tuple(lines)
