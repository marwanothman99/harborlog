"""One venue family's spec derivation and bound-method shapes.

Families name their tables, entities and error codes after the
family and unit, so :func:`venue_spec` derives the whole
:class:`~harborlog.venue_common.VenueSpec` from that convention and
only genuine exceptions are passed explicitly. The method-shape
protocols and tuples describe what a family re-exports under its
own public names; :class:`~harborlog.venue_bookings.VenueBookings`
carries the operations themselves.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Collection, Mapping
from datetime import datetime, timedelta
from typing import NamedTuple, Protocol

from harborlog import store
from harborlog.booking_tables import COUNT_TABLES
from harborlog.venue_common import VenueSpec
from harborlog.venue_tables import VENUE_TABLES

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


# Columns whose cleaned local breaks the ``clean_<column>``
# convention: a size is ``clean_size`` whatever unit it sizes,
# the ball a game declares is ``clean_ball`` whether the column
# records its size or its type, and the second official, the
# technical officials and the music operator shorten likewise.
# ``ends`` and ``guide_requested`` are not cleaned at all: the
# book leaf's parameter names them ``game_ends`` (the shared
# book leaf owns ``--ends`` for the window) and ``guide``.
_FIELD_ALIASES = {
    "rink_size": "clean_size",
    "court_size": "clean_size",
    "sheet_size": "clean_size",
    "pitch_size": "clean_size",
    "lane_size": "clean_size",
    "oval_size": "clean_size",
    "ball_size": "clean_ball",
    "ball_type": "clean_ball",
    "shuttle_type": "clean_shuttle",
    "bat_material": "clean_bat",
    "sliotar_type": "clean_sliotar",
    "net_type": "clean_net",
    "second_referee": "clean_second",
    "second_umpire": "clean_second",
    "technical_specialist": "clean_specialist",
    "technical_controller": "clean_controller",
    "music_operator": "clean_operator",
    "goal_judge": "clean_judge",
    "ends": "game_ends",
    "guide_requested": "guide",
}

_VENUE_SHELL = frozenset(
    "id code name capacity hourly_cents deposit_cents status created_at".split()
)
_BOOKING_SHELL = frozenset(
    "id customer_id starts_at ends_at guests hourly_cents deposit_cents "
    "deposit_status status invoiced_invoice_id created_at".split()
)


def derived_fields(
    conn: sqlite3.Connection,
    table: str,
    values: Mapping[str, object],
    fields: str = "",
    *,
    booking: bool,
    priced: Collection[str] = (),
    supplied: Collection[str] = (),
    parent_key: str = "",
) -> dict[str, object]:
    """A family's columns picked out of its leaf's own locals.

    The table's own schema is the declaration: every column
    beyond the shared shell, the priced columns (stored through
    the prices mapping or snapshotted from the venue row) and
    any column the caller supplies separately rides in the
    leaf's locals under its own name, or under ``clean_<column>``
    where the leaf cleaned the choice or name first (the few
    shortened spellings are ``_FIELD_ALIASES``). Columns come
    back in schema order, the order the declared fields strings
    restated. A column the leaf does not hold is a programming
    error, refused loudly rather than stored as a default. The
    table name is the bound spec's own, never caller input;
    PRAGMA cannot bind it, so it is checked against the closed
    venue and booking table allowlists first. A leaf that
    declares its columns as a ``fields`` string (``column`` or
    ``column:local`` tokens) keeps that declaration instead.
    """
    if fields:
        picked: dict[str, object] = {}
        for token in fields.split():
            column, _, local = token.partition(":")
            if (local or column) not in values:
                raise TypeError(f"fields() got no local value for {token!r}")
            picked[column] = values[local or column]
        return picked
    if table not in VENUE_TABLES and table not in COUNT_TABLES:
        raise ValueError(f"no derived fields for {table}")
    shell = _BOOKING_SHELL if booking else _VENUE_SHELL
    excluded = shell | set(priced) | set(supplied) | {parent_key}
    picked = {}
    for row in conn.execute(f"PRAGMA table_info({table})"):
        column = str(row[1])
        if column in excluded:
            continue
        source = _FIELD_ALIASES.get(column, f"clean_{column}")
        if source in values:
            picked[column] = values[source]
        elif column in values:
            picked[column] = values[column]
        else:
            raise TypeError(f"derived_fields() got no local value for {column!r}")
    return picked
