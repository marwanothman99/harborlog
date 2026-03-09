"""Table-driven dispatch for the depth command handlers.

Most depth commands are a pure forwarding call: the parsed arguments go
to one domain function as ``handler(conn, ...)`` and its return value is
the payload. Those routes are declared once per handler module as a
table instead of an if-chain per command:

.. code-block:: python

    _ROUTES = {
        ("tour", "list"): route(tours.list_tours, limit="limit"),
        ("tour", "board"): route(tours.board_ticket, "@actor", "id"),
        ("tour", "add"): route(
            tours.create_tour, "@actor", same="code name duration_minutes capacity price_cents"
        ),
    }

Positional entries name attributes of the parsed namespace;
``same="code name customer_id:customer"`` forwards each named
attribute under its own name, or under the name before the colon
where the parser and domain spellings differ, the common case for
create/book leaves. ``"@actor"`` passes
the acting user, ``"@today"`` passes
``date.today()`` evaluated at dispatch time, and ``"=completed"``
passes the literal after the equals sign, matching the hand-written
calls they replaced. Commands needing real logic (parsing, branching,
file handling) stay as explicit code in the handler module and run
when no route matches.
"""

from __future__ import annotations

import argparse
import inspect
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from types import ModuleType
from typing import cast

Handler = Callable[..., object]

# Returned by dispatch_route when no route matched, so a routed
# payload of None stays distinguishable from falling through.
UNROUTED = object()


@dataclass(frozen=True)
class Route:
    """One forwarding route: a domain handler plus its argument map."""

    handler: Handler
    positional: tuple[str, ...]
    keywords: tuple[tuple[str, str], ...]


Routes = Mapping[tuple[str, str], Route]


def route(handler: Handler, *positional: str, same: str = "", **keywords: str) -> Route:
    forwarded = tuple((token.split(":", 1)[0], token.split(":", 1)[-1]) for token in same.split())
    return Route(handler, positional, forwarded + tuple(keywords.items()))


def _value(name: str, actor: str, args: argparse.Namespace) -> object:
    if name == "@actor":
        return actor
    if name == "@today":
        return date.today()
    if name.startswith("="):
        return name[1:]
    return getattr(args, name)


def route_commands(routes: Routes, *extra: str) -> frozenset[str]:
    """The commands a route table serves, plus any impure extras.

    Deriving the set from the table keeps dispatch routing and the
    table itself from drifting apart when a command is added.
    """
    return frozenset(command for command, _action in routes) | frozenset(extra)


def dispatch_route(
    routes: Routes,
    conn: sqlite3.Connection,
    actor: str,
    args: argparse.Namespace,
) -> object:
    """Run the route for ``args.command``/``args.action`` if one exists.

    Returns the routed payload, or ``UNROUTED`` when the caller
    should fall through to its explicit handling.
    """
    matched = routes.get((args.command, args.action))
    if matched is None:
        return UNROUTED
    positional = [_value(name, actor, args) for name in matched.positional]
    keywords = {key: _value(name, actor, args) for key, name in matched.keywords}
    return matched.handler(conn, *positional, **keywords)


def venue_routes(
    command: str,
    module: ModuleType,
    unit: str,
    *,
    list_same: str = "status kind limit",
    plural: str = "",
    deposits: bool = True,
) -> dict[tuple[str, str], Route]:
    """The routes every venue family shares.

    Venue modules name their operations after the unit they hire
    (``create_room``, ``list_rooms``, ``book_room`` and so on) and
    their report after the command, so the add/list/show/status/
    book/list/show/invoice/report leaves are declared here once.
    The create and book leaves forward every parameter of
    ``create_<unit>``/``book_<unit>`` under its own name, so
    those argument lists derive from the signatures instead of
    being restated per family; the parser leaves declare the
    same names, which the CLI sweep exercises end to end.
    Cancel/complete forward to ``transition_booking`` and, unless
    the family takes no deposit (``deposits=False``, the gym),
    the deposit leaves to ``settle_deposit``.
    """

    def handler(name: str) -> Handler:
        return cast(Handler, getattr(module, name))

    def forwarded(name: str, skip: frozenset[str]) -> str:
        parameters = inspect.signature(handler(name)).parameters
        return " ".join(parameter for parameter in parameters if parameter not in skip)

    create_same = forwarded(f"create_{unit}", frozenset({"conn", "actor"}))
    book_same = forwarded(
        f"book_{unit}",
        frozenset({"conn", "actor", f"{unit}_id", "customer_id", "starts_at", "ends_at"}),
    )

    routes = {
        (command, f"add-{unit}"): route(handler(f"create_{unit}"), "@actor", same=create_same),
        (command, plural or f"{unit}s"): route(
            handler(f"list_{plural or unit + 's'}"), same=list_same
        ),
        (command, f"show-{unit}"): route(handler(f"get_{unit}"), "id"),
        (command, f"{unit}-status"): route(handler(f"set_{unit}_status"), "@actor", "id", "status"),
        (command, "book"): route(
            handler(f"book_{unit}"),
            "@actor",
            same=f"{book_same} {unit}_id:{unit} customer_id:customer "
            "starts_at:starts ends_at:ends",
        ),
        (command, "list"): route(handler("list_bookings"), same="limit"),
        (command, "show"): route(handler("get_booking"), "id"),
        (command, "cancel"): route(handler("transition_booking"), "@actor", "id", "=cancelled"),
        (command, "complete"): route(handler("transition_booking"), "@actor", "id", "=completed"),
        (command, "invoice"): route(
            handler("invoice_booking"), "@actor", same="booking_id:id due_date:due"
        ),
        (command, "report"): route(handler(f"{command.replace('-', '_')}_report")),
    }
    if deposits:
        routes[(command, "return-deposit")] = route(
            handler("settle_deposit"), "@actor", "id", "=returned"
        )
        routes[(command, "forfeit-deposit")] = route(
            handler("settle_deposit"), "@actor", "id", "=forfeited"
        )
    return routes
