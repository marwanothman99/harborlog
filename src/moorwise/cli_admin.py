"""Reports, data transfer, backup, and the audit trail."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    optional,
    optional_int,
    positional,
    required,
    required_int,
    subcommand,
)


def add_admin_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    report = actions(subcommand(commands, "report", "reports"))
    occupancy = report.add_parser("occupancy", help="berth occupancy for a window")
    required(occupancy, "--start", "--end")
    report.add_parser("arrears", help="unpaid balances by age")
    report.add_parser("revenue", help="paid revenue by month")
    customers = report.add_parser("customers", help="top customers and collection rate")
    optional_int(customers, "--limit", default=5)
    statement = report.add_parser("statement", help="one customer's statement")
    required_int(statement, "--customer-id")
    insurance = report.add_parser("insurance", help="insurance expiry alerts")
    optional_int(insurance, "--within-days", default=30)

    export = subcommand(commands, "export", "export all data as JSON")
    optional(export, "--out")
    import_cmd = subcommand(commands, "import", "import an export into an empty database")
    positional(import_cmd, "file")
    backup = subcommand(commands, "backup", "back up the database")
    positional(backup, "destination")
    backup.add_argument(
        "--encrypt",
        action="store_true",
        help="encrypt with $MOORWISE_BACKUP_PASSPHRASE (never a command-line value)",
    )
    restore = subcommand(commands, "restore", "restore a backup to a new path")
    positional(restore, "source")
    positional(restore, "destination")

    audit = actions(subcommand(commands, "audit", "audit trail"))
    listing = audit.add_parser("list", help="recent audit entries")
    optional(listing, "--entity")
    optional_int(listing, "--limit", default=100)
    audit.add_parser("verify", help="verify the audit hash chain")
