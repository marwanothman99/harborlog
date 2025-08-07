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

Positional entries and keyword values name attributes of the parsed
namespace; ``same="code name"`` forwards each named attribute under its
own name, the common case for create/book leaves. ``"@actor"`` passes
the acting user and ``"@today"`` passes
``date.today()`` evaluated at dispatch time, matching the hand-written
calls they replaced. Commands needing real logic (parsing, branching,
file handling) stay as explicit code in the handler module and run
when no route matches.
"""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from types import ModuleType
from typing import cast

Handler = Callable[..., object]


@dataclass(frozen=True)
class Route:
    """One forwarding route: a domain handler plus its argument map."""

    handler: Handler
    positional: tuple[str, ...]
    keywords: tuple[tuple[str, str], ...]


def route(handler: Handler, *positional: str, same: str = "", **keywords: str) -> Route:
    identity = tuple((name, name) for name in same.split())
    return Route(handler, positional, identity + tuple(keywords.items()))


def _value(name: str, actor: str, args: argparse.Namespace) -> object:
    if name == "@actor":
        return actor
    if name == "@today":
        return date.today()
    return getattr(args, name)


def dispatch_route(
    routes: Mapping[tuple[str, str], Route],
    conn: sqlite3.Connection,
    actor: str,
    args: argparse.Namespace,
) -> tuple[bool, object]:
    """Run the route for ``args.command``/``args.action`` if one exists.

    Returns ``(True, payload)`` when a route matched, ``(False, None)``
    when the caller should fall through to its explicit handling.
    """
    matched = routes.get((args.command, args.action))
    if matched is None:
        return False, None
    positional = [_value(name, actor, args) for name in matched.positional]
    keywords = {key: _value(name, actor, args) for key, name in matched.keywords}
    return True, matched.handler(conn, *positional, **keywords)


def venue_routes(
    command: str,
    module: ModuleType,
    unit: str,
    *,
    create_same: str,
    book_same: str,
    list_same: str = "limit",
) -> dict[tuple[str, str], Route]:
    """The nine routes every venue family shares.

    Venue modules name their operations after the unit they hire
    (``create_room``, ``list_rooms``, ``book_room`` and so on) and
    their report after the command, so the add/list/show/status/
    book/list/show/invoice/report leaves are declared here once;
    only the create and book argument lists differ per family.
    Cancel/complete and deposit leaves stay with the dispatcher's
    transition tables.
    """

    def handler(name: str) -> Handler:
        return cast(Handler, getattr(module, name))

    return {
        (command, f"add-{unit}"): route(handler(f"create_{unit}"), "@actor", same=create_same),
        (command, f"{unit}s"): route(handler(f"list_{unit}s"), same=list_same),
        (command, f"show-{unit}"): route(handler(f"get_{unit}"), "id"),
        (command, f"{unit}-status"): route(handler(f"set_{unit}_status"), "@actor", "id", "status"),
        (command, "book"): route(
            handler(f"book_{unit}"),
            "@actor",
            same=book_same,
            **{
                f"{unit}_id": unit,
                "customer_id": "customer",
                "starts_at": "starts",
                "ends_at": "ends",
            },
        ),
        (command, "list"): route(handler("list_bookings"), limit="limit"),
        (command, "show"): route(handler("get_booking"), "id"),
        (command, "invoice"): route(
            handler("invoice_booking"), "@actor", booking_id="id", due_date="due"
        ),
        (command, "report"): route(handler(f"{command.replace('-', '_')}_report")),
    }
