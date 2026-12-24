"""Bound seat-departure mechanics for the ticketed crossings.

Ferries, the marina shuttle, harbour tours, parasailing slots and
the water taxi all run the same lifecycle: a scheduled departure
departs, completes, or is cancelled with every seat booking still
holding seats; a booked passenger boards before departure or
cancels to free the seat, and bookings list by departure, customer
and status. Each module binds its tables, codes, labels, getters
and booking select once in a :class:`SeatBookings` and re-exports
the bound methods under its own public names, so the forwarding
wrappers live here exactly once. The unbound mechanics stay in
``booking_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import NamedTuple, Protocol

from harborlog import booking_common, store, window_common

Getter = Callable[[sqlite3.Connection, int], dict[str, object]]
Row = dict[str, object]
Transition = Callable[[sqlite3.Connection, str, int], Row]


class ListSeatBookings(Protocol):
    """Seat bookings filtered by departure, customer and status."""

    def __call__(
        self,
        conn: sqlite3.Connection,
        *,
        customer_id: int = 0,
        status: str = "",
        limit: int = 500,
        **parent: int,
    ) -> list[Row]: ...


class SeatMethods(NamedTuple):
    """The operations a crossing family re-exports under its own names."""

    depart: Transition
    complete: Transition
    cancel_departure: Transition
    board: Transition
    cancel_booking: Transition
    list_bookings: ListSeatBookings


@dataclass(frozen=True)
class SeatSpec:
    """One crossing family's tables, labels and stable error codes."""

    departure_table: str
    booking_table: str
    departure_code: str
    departure_label: str
    booking_code: str
    booking_label: str
    # Audit detail recorded on each booking a cancellation frees.
    booking_detail: str
    parent_status_key: str
    parent_id_key: str
    not_boarding_code: str
    # May use {parent_id} and {parent_status}.
    not_boarding_message: str


class SeatBookings:
    """Departure and seat-booking transitions bound to one family."""

    def __init__(
        self,
        spec: SeatSpec,
        *,
        get_departure: Getter,
        get_booking: Getter,
        booking_select: str = "",
        booking_parent_column: str = "",
        booking_order: str = "",
    ) -> None:
        self.spec = spec
        self._get_departure = get_departure
        self._get_booking = get_booking
        self._booking_select = booking_select
        self._booking_parent_column = booking_parent_column
        self._booking_order = booking_order

    def list_bookings(
        self,
        conn: sqlite3.Connection,
        *,
        customer_id: int = 0,
        status: str = "",
        limit: int = 500,
        **parent: int,
    ) -> list[dict[str, object]]:
        """Seat bookings filtered by departure, customer and status,
        in departure order. The departure filter keeps the family's
        own keyword (``trip_id``, ``run_id``, ...); a zero id or
        empty status means "no filter" and an unknown status is
        refused."""
        if not self._booking_select:
            raise RuntimeError("list_bookings bound without a booking select")
        unexpected = sorted(set(parent) - {self.spec.parent_id_key})
        if unexpected:
            raise TypeError(f"list_bookings() got an unexpected keyword argument {unexpected[0]!r}")
        store.require_list_options(limit, (status, "status", booking_common.TICKET_STATUSES))
        alias = self._booking_parent_column.split(".", 1)[0]
        return window_common.list_filtered(
            conn,
            self._booking_select,
            [
                (self._booking_parent_column, parent.get(self.spec.parent_id_key, 0)),
                (f"{alias}.customer_id", customer_id),
                (f"{alias}.status", status),
            ],
            self._booking_order,
            limit,
        )

    def depart(self, conn: sqlite3.Connection, actor: str, record_id: int) -> dict[str, object]:
        return booking_common.transition_departure(
            conn,
            actor,
            get=self._get_departure,
            table=self.spec.departure_table,
            record_id=record_id,
            allowed="scheduled",
            target="departed",
            action="depart",
            code=self.spec.departure_code,
            label=self.spec.departure_label,
        )

    def complete(self, conn: sqlite3.Connection, actor: str, record_id: int) -> dict[str, object]:
        return booking_common.transition_departure(
            conn,
            actor,
            get=self._get_departure,
            table=self.spec.departure_table,
            record_id=record_id,
            allowed="departed",
            target="completed",
            action="complete",
            code=self.spec.departure_code,
            label=self.spec.departure_label,
        )

    def cancel_departure(
        self, conn: sqlite3.Connection, actor: str, record_id: int
    ) -> dict[str, object]:
        """Cancel a scheduled departure and every booking holding seats."""
        return booking_common.cancel_departure(
            conn,
            actor,
            get=self._get_departure,
            table=self.spec.departure_table,
            booking_table=self.spec.booking_table,
            record_id=record_id,
            code=self.spec.departure_code,
            label=self.spec.departure_label,
            booking_detail=self.spec.booking_detail,
        )

    def board(self, conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
        """Board a booked passenger; boarding closes at departure."""
        return booking_common.board_booking(
            conn,
            actor,
            get=self._get_booking,
            table=self.spec.booking_table,
            booking_id=booking_id,
            code=self.spec.booking_code,
            label=self.spec.booking_label,
            parent_status_key=self.spec.parent_status_key,
            parent_id_key=self.spec.parent_id_key,
            not_boarding_code=self.spec.not_boarding_code,
            not_boarding_message=self.spec.not_boarding_message,
        )

    def cancel_booking(
        self, conn: sqlite3.Connection, actor: str, booking_id: int
    ) -> dict[str, object]:
        """Cancel a booked booking, freeing its seats for resale.

        A boarded passenger is already aboard and cannot cancel.
        """
        return booking_common.cancel_booking(
            conn,
            actor,
            get=self._get_booking,
            table=self.spec.booking_table,
            booking_id=booking_id,
            code=self.spec.booking_code,
            label=self.spec.booking_label,
        )

    def bound_methods(self) -> SeatMethods:
        """Bound operations, for one-line re-export by the family."""
        return SeatMethods(
            self.depart,
            self.complete,
            self.cancel_departure,
            self.board,
            self.cancel_booking,
            self.list_bookings,
        )
