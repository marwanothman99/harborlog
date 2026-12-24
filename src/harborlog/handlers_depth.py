"""Thin dispatcher over the grouped depth command handlers."""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Callable, Iterable

from harborlog import (
    handlers_customer,
    handlers_finance,
    handlers_harbour,
    handlers_jobs,
    handlers_leisure,
    handlers_marina,
    handlers_site,
)
from harborlog.errors import ValidationError

_Handler = Callable[[sqlite3.Connection, str, argparse.Namespace], object]

_ROUTES: tuple[tuple[Iterable[str], _Handler], ...] = (
    (handlers_marina.COMMANDS, handlers_marina.dispatch_marina),
    (handlers_finance.COMMANDS, handlers_finance.dispatch_finance),
    (handlers_site.COMMANDS, handlers_site.dispatch_site),
    (handlers_customer.COMMANDS, handlers_customer.dispatch_customer),
    (handlers_harbour.COMMANDS, handlers_harbour.dispatch_harbour),
    (handlers_jobs.COMMANDS, handlers_jobs.dispatch_jobs),
    (handlers_leisure.COMMANDS, handlers_leisure.dispatch_leisure),
)


COMMANDS = frozenset().union(*(commands for commands, _handler in _ROUTES))


def dispatch_depth(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    for commands, handler in _ROUTES:
        if args.command in commands:
            return handler(conn, actor, args)
    raise ValidationError("unknown_command", f"unknown command: {args.command} {args.action}")
