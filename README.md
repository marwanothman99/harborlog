# Moorwise

Marina berth and vessel operations from the command line, for a small marina
that wants one dependable tool instead of a spreadsheet per pontoon.

Moorwise tracks customers, vessels, and berths; books reservations with
fit, insurance, and overlap checks; runs long-term contracts under the same
occupancy rules; invoices and records payments; reads utility meters;
queues maintenance work by urgency; matches a waitlist to free berths; and
reports occupancy, arrears, and revenue. Every mutation is written to an
audit trail in the same transaction as the change itself.

Money is stored as integer USD cents, never floats. Dates are ISO
`YYYY-MM-DD`. A reservation occupies `[start, end)`: the checkout day is
free for the next vessel.

## Features

- **Registry** — customers (individual/company, active/suspended/closed),
  vessels with dimensions and insurance expiry, berths with power/water and
  nightly rates.
- **Bookings** — a vessel must fit its berth (length and beam plus 50 cm
  clearance, draft exact), insurance must cover the stay, and a berth-night
  can be promised only once across reservations and active contracts.
  Length-of-stay discounts: 5% at 7 nights, 10% at 14, 20% at 30.
- **Billing** — invoice totals derived from lines, payments that move an
  invoice issued → partial → paid, overpayment refused rather than clamped,
  void rules, and electricity/water meter readings with consumption.
- **Operations** — maintenance work orders with an urgency queue, waitlist
  matching, and occupancy/arrears/revenue reports.
- **Events, passes, tariffs** — venue bookings, guest/vehicle passes,
  seasonal berth pricing.
- **Fuel, yard, crew** — fuel tanks/deliveries/sales, haul-out scheduling,
  staff shifts with rest rules and payroll.
- **Data** — CSV import/export, JSON export/import (all-or-nothing, into an empty database),
  verified backup and restore, and a full audit trail.

## Install

Requires Python 3.10 or newer. The runtime has no third-party dependencies.

```bash
uv sync --locked
uv run moorwise --help
```

Or run it in a container:

```bash
docker build -t moorwise .
docker run --rm -v moorwise-data:/data moorwise init
# or, with the database on a named Compose volume:
docker compose run --rm moorwise init
docker compose run --rm moorwise customer list
```

## Quick start

```bash
moorwise --db marina.db init
moorwise --db marina.db customer add --name "Ada Lovelace" --email ada@example.com
moorwise --db marina.db berth add --code A1 --pontoon A --length-cm 1200 --beam-cm 450 --draft-cm 250 --nightly-cents 4500
moorwise --db marina.db vessel add --customer-id 1 --name "Analytical" --registration REG-1 --length-cm 1000 --beam-cm 350 --draft-cm 180
moorwise --db marina.db reservation book --vessel-id 1 --berth-id 1 --start 2027-01-10 --end 2027-01-17
moorwise --db marina.db report occupancy --start 2027-01-01 --end 2027-02-01
```

## Usage

Global options come before the command:

- `--db PATH` — database file (or `$MOORWISE_DB`, default `moorwise.db`)
- `--json` — machine-readable output; errors are JSON on stderr too
- `--actor NAME` — who is making the change, recorded in the audit trail
  (or `$MOORWISE_ACTOR`, default `local-owner`)
- `--verbose` — log each command and its outcome to stderr
- `--log-format text|json` — log line format (default `text`; `json` is
  one structured object per line for log collectors)
- `--version` — print the version and exit
- `--actor-token TOKEN` — actor token, required in strict mode when the
  actor has one set (prefer `$MOORWISE_ACTOR_TOKEN` over the command line)

Exit codes, applied by every command: `0` answered, `1` negative or partial
answer (not found, conflict, wrong state), `2` unusable input or
environment. Errors carry stable codes such as `berth_occupied` and
`overpayment`, safe to script against.

The full command list is in [docs/commands.md](docs/commands.md); day-to-day
operation, backup, and restore are in [docs/runbook.md](docs/runbook.md).

## Configuration

Configuration is two environment variables; there are no secrets to manage.
See `.env.example`:

```bash
MOORWISE_DB=marina.db
MOORWISE_ACTOR=front-desk
```

## Architecture

Layered, standard-library-only Python over SQLite: a thin CLI over domain
modules (registry, bookings, billing, operations), pure pricing/scheduling/
reporting maths, and a store layer owning migrations, transactions, and the
audit trail. Details and invariants are in
[docs/architecture.md](docs/architecture.md).

## Development

```bash
uv sync --locked
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run coverage run -m pytest && uv run coverage report
```

CI runs lint, format, strict type checking, a duplication gate, and a
dependency audit, plus the test suite with a coverage floor across
Python 3.10/3.11/3.12 on Linux, macOS, and Windows.

## Security and dependency policy

The database and backups are created mode `0600`. The actor name is
attribution, not authentication — protect the database file. Every library,
direct and transitive, is capped at its last release line of December 2024
or earlier (`exclude-newer = "2024-12-31T23:59:59Z"`), the lockfile is
committed, and CI installs with `uv sync --locked`. See
[SECURITY.md](SECURITY.md) for the reasoning and its cost.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes are recorded in
[CHANGELOG.md](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE).
