"""Reports, data transfer, backup, and the audit trail."""

from __future__ import annotations

import argparse

from moorwise.cli_common import actions, subcommand


def add_admin_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    report = actions(subcommand(commands, "report", "reports"))
    occupancy = report.add_parser("occupancy", help="berth occupancy for a window")
    occupancy.add_argument("--start", required=True)
    occupancy.add_argument("--end", required=True)
    report.add_parser("arrears", help="unpaid balances by age")
    report.add_parser("revenue", help="paid revenue by month")
    customers = report.add_parser("customers", help="top customers and collection rate")
    customers.add_argument("--limit", type=int, default=5)
    statement = report.add_parser("statement", help="one customer's statement")
    statement.add_argument("--customer-id", type=int, required=True)
    insurance = report.add_parser("insurance", help="insurance expiry alerts")
    insurance.add_argument("--within-days", type=int, default=30)

    export = subcommand(commands, "export", "export all data as JSON")
    export.add_argument("--out", default="")
    import_cmd = subcommand(commands, "import", "import an export into an empty database")
    import_cmd.add_argument("file")
    backup = subcommand(commands, "backup", "back up the database")
    backup.add_argument("destination")
    backup.add_argument(
        "--encrypt",
        action="store_true",
        help="encrypt with $MOORWISE_BACKUP_PASSPHRASE (never a command-line value)",
    )
    restore = subcommand(commands, "restore", "restore a backup to a new path")
    restore.add_argument("source")
    restore.add_argument("destination")

    audit = actions(subcommand(commands, "audit", "audit trail"))
    listing = audit.add_parser("list", help="recent audit entries")
    listing.add_argument("--entity", default="")
    listing.add_argument("--limit", type=int, default=100)
    audit.add_parser("verify", help="verify the audit hash chain")
