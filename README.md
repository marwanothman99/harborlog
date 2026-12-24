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


### Feature map

| Area | What it covers |
|---|---|
| Berths and stays | Registry, reservations, long-term contracts, waitlist, seasonal tariffs, berth quotes, slip subletting, visiting vessels, swing moorings |
| Money | Invoices and payments, contract billing periods, utility metering, credit notes and allocation, credit limits and holds, security deposits, dunning, bank reconciliation, gift cards, loyalty points, memberships, budgets and expenses, fixed assets |
| Site operations | Fuel dock and price history, yard haul-outs, dry-stack, winter and trailer storage, lockers, bait freezer lockers, pet boarding kennels, battery charging lockers, tender dock, parking permits, dock carts, laundry, chandlery shop, ice and bait sales, equipment rentals, WiFi vouchers, shore-power pedestals, waste log |
| People and safety | Crew shifts and payroll, access passes, key/fob management, dock patrols, security incidents, safety inspections, condition surveys, storm preparation, documents and compliance, insurance claims, communications log |
| Harbour | Ferry, shuttle and water taxi seats, harbour tours, tides, weather log, dredging, water quality, pilotage, towage, crane lifts, helipad bookings, harbour dues, salvage, regattas, events and venues, fishing permits |
| Workshop | Engine and outboard motor service, rigging, marine electronics, valeting, pressure washing, solar panel cleaning, diving, sail repair, boat transport, antifouling, carpentry, plumbing, upholstery, cleaning plans, service plans, work orders |
| Leisure hire | Bikes, kayaks, paddleboards, dinghies, jet skis, parasailing, picnic areas, gym rooms, clubhouse rooms with catering, observatory decks, sauna and steam rooms, swimming pool lanes, tennis and padel courts, bowling lanes, arcade and game rooms, karaoke rooms, hot tubs, escape rooms, recording studios, library reading rooms, yoga studios, pilates studios, dance studios, photo studios, massage rooms, climbing walls, squash courts, spinning studios, martial arts studios, boxing rings, rowing erg studios, fencing halls, archery ranges, badminton courts, basketball courts, volleyball courts, dodgeball courts, pickleball courts, handball courts, table tennis halls, indoor golf simulator bays, futsal courts, lacrosse fields, softball diamonds, rugby pitches, field hockey pitches, baseball diamonds, gaelic football pitches, cricket grounds, netball courts, australian football ovals, shinty pitches, hurling pitches, korfball courts, tchoukball courts, floorball rinks, rink hockey rinks, roller hockey rinks, bandy rinks, broomball rinks, ice hockey rinks, ringette rinks, curling sheets, sledge hockey rinks, ice stock lanes, speed skating ovals, figure skating rinks, short track rinks, synchronized skating rinks, ice dance rinks, bobsleigh tracks, luge tracks, skeleton tracks, ski jumping hills, coworking desk zones, cinema screenings, boat-show stands, charters, brokerage |
| Data and admin | CSV and JSON import/export, verified backup/restore (optionally passphrase-encrypted), audit trail, actor registry with roles and tokens, health probe, deep `doctor` checks, shell completions, generated man page, occupancy/arrears/revenue reports |

## Install

Requires Python 3.10 or newer. The runtime has no third-party dependencies.

```bash
uv sync --locked
uv run harborlog --help
```

Or run it in a container:

```bash
docker build -t harborlog .
docker run --rm -v harborlog-data:/data harborlog init
# or, with the database on a named Compose volume:
docker compose run --rm harborlog init
docker compose run --rm harborlog customer list
```

## Quick start

```bash
harborlog --db marina.db init
harborlog --db marina.db customer add --name "Ada Lovelace" --email ada@example.com
harborlog --db marina.db berth add --code A1 --pontoon A --length-cm 1200 --beam-cm 450 --draft-cm 250 --nightly-cents 4500
harborlog --db marina.db vessel add --customer-id 1 --name "Analytical" --registration REG-1 --length-cm 1000 --beam-cm 350 --draft-cm 180
harborlog --db marina.db reservation book --vessel-id 1 --berth-id 1 --start 2027-01-10 --end 2027-01-17
harborlog --db marina.db report occupancy --start 2027-01-01 --end 2027-02-01
```

## Usage

Global options come before the command:

- `--config PATH` — config file (or `$MOORWISE_CONFIG`; default
  `~/.config/harborlog/config.toml` when present, see Configuration)
- `--db PATH` — database file (or `$MOORWISE_DB`, default `harborlog.db`)
- `--json` — machine-readable output; errors are JSON on stderr too
- `--no-json` — human-readable output, overriding config `json = true`
- `--actor NAME` — who is making the change, recorded in the audit trail
  (or `$MOORWISE_ACTOR`, default `local-owner`)
- `--verbose` — log each command and its outcome to stderr
- `--log-format text|json` — log line format (default `text`; `json` is
  one structured object per line for log collectors)
- `--version` — print the version and exit
- `--actor-token-file PATH` — read the actor token from a private
  (mode `0600`) file, or set `$MOORWISE_ACTOR_TOKEN`; strict mode
  requires the token when the actor has one set, and it is never
  accepted on argv, where it would leak into shell history
- `--error-log PATH` — append one JSON line per failed command to PATH
  (or `$MOORWISE_ERROR_LOG`; code/message/command only, no secrets)

Exit codes, applied by every command: `0` answered, `1` negative or partial
answer (not found, conflict, wrong state), `2` unusable input or
environment. Errors carry stable codes such as `berth_occupied` and
`overpayment`, safe to script against (see
[Error codes](docs/runbook.md#error-codes) for how they are formed).

The full command list is in [docs/commands.md](docs/commands.md); day-to-day
operation, backup, and restore are in [docs/runbook.md](docs/runbook.md).

## Configuration

An optional TOML config file sets the global options so they do not
have to be repeated on every command. It is read from `--config PATH`,
else `$MOORWISE_CONFIG`, else `~/.config/harborlog/config.toml` when
that file exists (a missing default file is fine; a named file that
does not exist is an error). Precedence, highest first: command-line
flag, environment variable, config file, built-in default.

```toml
db = "marina.db"
actor = "front-desk"
json = false
log_format = "text"
error_log = "harborlog-errors.jsonl"
```

Those five keys are the only ones accepted; unknown keys, wrong types,
and malformed TOML are typed errors (`config_unknown_key`,
`config_invalid_value`, `config_invalid`), never silently ignored.
The actor token is deliberately not a config key: it stays in
`$MOORWISE_ACTOR_TOKEN`, out of files that get shared or committed.
Environment variables alone also work; see `.env.example`:

```bash
MOORWISE_DB=marina.db
MOORWISE_ACTOR=front-desk
```

## Architecture

Layered, standard-library-only Python over SQLite. A command flows one way:
the CLI modules parse flags and map typed errors to exit codes, thin
handlers turn arguments into one domain call, domain modules hold the rules
(fit and overlap checks, state machines, invoice-once billing, capacity
limits), and the store layer owns the connection, `BEGIN IMMEDIATE`
transactions, migrations, and the audit trail. Renderers format only;
pricing, scheduling, and reporting maths are pure functions with no database
access. Shared mechanics for the workshop-job, hire-fleet, and seat-booking
module families live in `jobs_common`, `hire_common`, and `booking_common`,
so each rule has exactly one home. No source file exceeds 500 lines.

Details, invariants, and the full module map are in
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

The workflow that keeps the codebase honest:

1. **Domain first.** New behaviour lands in a domain module with its rules
   and state machine, then a thin handler, then CLI flags, then a sweep
   entry so every leaf command is exercised end to end.
2. **Exact tests.** Tests assert values, error codes, audit rows, and exit
   codes, not shapes. Guards fail the suite if a documented command or flag
   drifts from the parser, if a documented example stops running, or if a
   list silently truncates past its page size.
3. **Green at every commit.** Lint, format, strict mypy, the duplication
   gate, and the full suite with its coverage floor all pass before a
   change is committed; releases are tagged and recorded in the changelog.
4. **No new dependencies.** The runtime is standard library only and the
   dev toolchain is frozen (below), so `uv sync --locked` is the whole
   setup. A devcontainer and a Compose file are included for editors and
   containers respectively.

CI runs lint, format, strict type checking, a duplication gate, and a
dependency audit (`pip-audit`) in a quality job, plus the test suite with
a 98% branch-coverage floor across Python 3.10/3.11/3.12 on Linux, macOS,
and Windows (nine combinations, none allowed to fail silently).
Superseded runs are cancelled automatically and every job has a timeout.
Tagged releases rerun the suite, build the sdist and wheel with SHA-256
checksums, and smoke-test the container image.

## Security and dependency policy

The security model in one paragraph: Moorwise is a single-operator tool
whose database file is the trust boundary. The database, backups, restores,
and exports are created mode `0600`, backups can be passphrase-encrypted
(`backup --encrypt`, passphrase from the environment only); there is no
network access and no
telemetry. Every mutation is audited under a required actor name — by
itself that name is attribution, not authentication. Offices that need
segregation of duties can register actors with roles (`admin`, `operator`,
`viewer`), enable strict mode so every command is authorized, and give
actors tokens (only SHA-256 hashes are stored, optionally with an
expiry date) that must be presented on each command. All SQL values are bound parameters, imports are
size-bounded and transactional, and read-only commands physically cannot
write (`mode=ro`). Protect the host and the database file regardless; the
full reasoning and limits are in [SECURITY.md](SECURITY.md).

Every library, direct and transitive, is capped at its last release line of
December 2026 or earlier (`exclude-newer = "2026-12-01T23:59:59Z"`), the
lockfile is committed, CI installs with `uv sync --locked`, and Dependabot
ignores versions past the caps. `pip-audit --strict` runs in CI against the
exported dev requirements to keep known advisories visible rather than silent.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes are recorded in
[CHANGELOG.md](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE).

## Author

Marwan Othman — [github.com/marwanothman99](https://github.com/marwanothman99) · othmanmarwan472@gmail.com
