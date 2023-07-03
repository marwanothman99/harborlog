# Changelog

All notable changes to Moorwise are documented here. The format follows
Keep a Changelog, and versions follow Semantic Versioning.

## [Unreleased]

## [0.2.0] - 2026-12-22

### Added

- `--verbose` structured command logging to stderr.
- Expanded README covering features, usage, configuration, and architecture.

## [0.1.1] - 2026-12-22

### Fixed

- Formatting gate: the CLI sweep test now passes `ruff format --check`.

## [0.1.0] - 2026-12-22

### Added

- Customers, vessels, and berths registry with audit trail.
- Reservations with berth-fit, insurance, and overlap checks; long-term
  contracts sharing the same occupancy rules; waitlist matching.
- Invoicing with derived totals, payments, void rules, and utility meters.
- Maintenance work orders with urgency queue; occupancy, arrears, and
  revenue reports.
- JSON export/import (all-or-nothing), verified backup and restore.
- CLI with `--json` output and a documented exit-code contract.
