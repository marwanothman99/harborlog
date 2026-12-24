# Changelog

All notable changes to Moorwise are documented here. The format follows
Keep a Changelog, and versions follow Semantic Versioning. Patch
releases are listed separately only when they carry a substantive
user-visible fix; smaller patch fixes are folded into their minor
release, and internal-only patches (refactors, test or tooling
changes) are omitted.

## [Unreleased]

## [0.82.0] - 2026-12-24

### Changed

- Actor tokens are set from a private token file, never argv.

## [0.81.0] - 2026-12-24

### Changed

- Championship gate helper; store queries split.

## [0.80.0] - 2026-12-24

### Changed

- Equipment guard bundles; descriptive test names.

## [0.79.0] - 2026-12-24

### Changed

- Shared validation guards; changelog consolidated.

## [0.78.0] - 2026-12-24

### Added

- Prometheus-format `metrics` output and reading the actor token
  from a private file.

## [0.77.0] - 2026-12-23

### Changed

- Venue help text corrected.

## [0.76.0] - 2026-12-23

### Fixed

- Courtesy cars are included in exports.

## [0.75.0] - 2026-12-23

### Changed

- Venue report specs declared once at binding; behaviour unchanged.

## [0.74.0] - 2026-12-23

### Changed

- Exported names type-check cleanly under mypy.

## [0.73.0] - 2026-12-23

### Fixed

- Curling and ice stock commands load correctly.
- Curling stones and ice stock equipment checks run in the
  correct order.
- Ice stock bookings again enforce the competitive-fittings and
  prepared-lane resurfacer requirements where declared.

## [0.72.0] - 2026-12-23

### Added

- Synchronized skating, ice dance, short track and figure skating.

## [0.71.0] - 2026-12-23

### Changed

- Match bundles and CLI declarations consolidated; behaviour unchanged.

## [0.70.0] - 2026-12-23

### Added

- Sledge hockey, curling, ice stock and speed skating.

### Fixed

- Curling sweep steps take `--starts`/`--ends`; ice-stock sweep
  steps take `--game-ends`.

## [0.69.0] - 2026-12-23

### Changed

- Match guards and locals-string variants consolidated; behaviour unchanged.

## [0.68.0] - 2026-12-23

### Added

- Ice hockey, broomball, ringette and roller hockey.

## [0.67.0] - 2026-12-23

### Changed

- Venue routes and choice cleaning derived; behaviour unchanged.

## [0.66.0] - 2026-12-23

### Added

- Bandy, rink hockey, floorball and tchoukball.

## [0.65.0] - 2026-12-23

### Changed

- Hire shorthand and venue modules reorganised; behaviour unchanged.

## [0.64.0] - 2026-12-23

### Added

- Australian football, hurling, shinty and korfball.

## [0.63.0] - 2026-12-23

### Changed

- Bound leaves and field forwarding consolidated; behaviour unchanged.

## [0.62.0] - 2026-12-23

### Added

- Cricket, baseball, netball and gaelic football.

### Fixed

- Baseball sweep bookings name their umpire, with the sweep
  arguments in the correct order.

## [0.61.0] - 2026-12-23

### Changed

- Sport guard bundles consolidated; behaviour unchanged.

## [0.60.0] - 2026-12-23

### Added

- Lacrosse, field hockey, rugby and softball.

## [0.59.0] - 2026-12-23

### Changed

- Venue report and guard bundles consolidated; behaviour unchanged.

## [0.58.0] - 2026-12-23

### Added

- Futsal, handball, dodgeball and pickleball.

## [0.57.0] - 2026-12-23

### Changed

- Handler and venue bundles consolidated; behaviour unchanged.

## [0.56.0] - 2026-12-23

### Added

- Table tennis, volleyball, basketball and golf simulator.

## [0.55.0] - 2026-12-23

### Changed

- Venue and store bundles consolidated; behaviour unchanged.

## [0.54.0] - 2026-12-23

### Added

- Fencing, archery, rowing and badminton.

## [0.53.0] - 2026-12-23

### Changed

- Venue guard and CLI bundles consolidated; behaviour unchanged.

## [0.52.0] - 2026-12-23

### Added

- Martial arts, boxing, spinning and squash.

## [0.51.0] - 2026-12-23

### Changed

- Venue shell parameter objects and report helpers; behaviour unchanged.

## [0.50.0] - 2026-12-23

### Added

- Dance, photo, massage and climbing.

## [0.49.0] - 2026-12-23

### Changed

- Facade bound-method tuples and venue tables split; behaviour unchanged.

## [0.48.0] - 2026-12-23

### Added

- Pilates, escape rooms, recording studios and hot tubs.

## [0.47.0] - 2026-12-23

### Changed

- Facade list and invoice bindings consolidated; behaviour unchanged.

## [0.46.0] - 2026-12-23

### Added

- Karaoke, yoga, battery lockers and coworking.

## [0.45.0] - 2026-12-23

### Changed

- Venue spec factory, routes and shared facades; behaviour unchanged.

## [0.44.0] - 2026-12-23

### Added

- Arcade, library, solar cleaning and pet boarding.

## [0.43.0] - 2026-12-23

### Changed

- Compact routes and booking leaves; behaviour unchanged.

## [0.42.0] - 2026-12-23

### Added

- Bowling, cinema, pressure washing and bait freezer lockers.

## [0.41.0] - 2026-12-23

### Changed

- Venues and seats routed through shared facades; behaviour unchanged.

## [0.40.0] - 2026-12-22

### Added

- Pool lanes, court bookings, water taxi and outboard servicing.

## [0.39.0] - 2026-12-22

### Added

- Sauna bookings, observatory deck hire, trailer storage and
  helipad bookings.

## [0.38.0] - 2026-12-22

### Changed

- Modules routed through shared venue/window helpers; behaviour unchanged.

## [0.37.0] - 2026-12-22

### Added

- Gym bookings, courtesy cars, navigation buoy servicing and
  clubhouse hire with catering.

## [0.36.0] - 2026-12-22

### Added

- Boat ramp launch permits, ice and bait sales, harbour crane
  lifts and picnic area bookings.

## [0.35.0] - 2026-12-22

### Added

- Deep `doctor` checks: integrity, foreign keys, migrations,
  audit chain, expired tokens, permissions and backup recency.

### Changed

- Author, maintainer and project links updated to Marwan Othman.

## [0.34.0] - 2026-12-22

### Added

- Actor token expiry and `actor clear-token` rotation support.

## [0.33.0] - 2026-12-22

### Added

- Encrypted backups (`backup --encrypt`, passphrase from the
  environment only) with authenticated restore.
- `--limit` on every list command.

## [0.32.0] - 2026-12-22

### Added

- Tamper-evident audit hash chain with `audit verify`.
- Fleet status, expiry, refuel and cancellation CLI leaves.
- Generated man page (`harborlog man`, `docs/man/harborlog.1`).

## [0.31.0] - 2026-12-22

### Added

- Shell completions for bash, zsh and fish, generated from the parser.
- Configuration file support (`--config`, `$MOORWISE_CONFIG`, XDG)
  with flag > environment > config precedence.

### Removed

- Dead scheduling helpers with no production caller.

### Changed

- Invoice total/balance SQL shared from one allowlisted builder.

## [0.30.0] - 2026-12-22

### Added

- Dependency-date verification script and documentation; every
  locked package verified released on or before 2024-12-31.
- Release artifact checksums.

### Fixed

- Corrupt databases and import row failures now report typed,
  row-attributed errors instead of raw database errors.
- Booking allowlist checks run before any write.

## [0.29.0] - 2026-12-22

### Added

- Read-only `metrics` snapshot and optional JSON `--error-log`.

### Changed

- Expanded README and architecture documentation.

## [0.28.0] - 2026-12-22

### Added

- Read-only `health` probe, Compose file and devcontainer.
- Structured JSON logging via `--log-format json`.
- Optional per-actor token authentication in strict mode
  (hash-only storage, `--actor-token` / `$MOORWISE_ACTOR_TOKEN`).
- Guards that documented commands, flags and examples match the CLI.

## [0.27.0] - 2026-12-22

### Changed

- Booking, hire and job helpers shared across modules; behaviour unchanged.

## [0.26.0] - 2026-12-22

### Changed

- Split the CLI parser, depth handlers and schema migrations into
  area modules; no source file exceeds 500 lines. No behaviour change:
  the 727-leaf command surface and migration SQL are byte-identical.

## [0.25.0] - 2026-12-22

### Added

- Jet ski hire with fuel settlement.
- Parasailing with wind limits.

## [0.24.0] - 2026-12-22

### Added

- Paddleboard hire.
- Dinghy hire.
- Harbour tours.
- Boat show exhibitor stands.

## [0.23.0] - 2026-12-22

### Added

- Marina shuttle runs and bookings.
- Bike hire.
- Kayak hire with lifejacket checks.
- Fishing permits and catch logs.

## [0.22.0] - 2026-12-22

### Added

- Antifouling jobs.
- Carpentry jobs.
- Marine plumbing jobs with urgent surcharge.
- Upholstery jobs.

## [0.21.0] - 2026-12-22

### Added

- Pilotage jobs.
- Towage jobs.
- Harbour dues rates and charges.
- Salvage cases.

## [0.20.0] - 2026-12-22

### Added

- Engine service jobs.
- Rigging jobs with items.
- Marine electronics jobs with warranty.
- Boat valeting packages and jobs.

## [0.19.0] - 2026-12-22

### Added

- Diving services.
- Sail loft repairs.
- Boat transport.
- WiFi plans and vouchers.

## [0.18.0] - 2026-12-22

### Added

- Dredging projects.
- Water quality sampling.
- Dock carts.
- Harbour ferry routes, trips and tickets.

## [0.17.0] - 2026-12-22

### Added

- Fuel price history.
- Tide tables.
- Operating budgets and expenses.
- Fixed assets with depreciation.

## [0.16.0] - 2026-12-22

### Added

- Boat cleaning plans and jobs.
- Dock patrols with checkpoints.
- Chandlery shop products and sales.
- Laundry machines and cycles.

## [0.15.0] - 2026-12-22

### Added

- Gift cards with redemption against invoices.
- Loyalty points with tiers.
- Harbour weather log with daily summaries and gale days.
- Equipment rentals with deposits.

## [0.14.0] - 2026-12-22

### Added

- Insurance claims with deductible-aware payments.
- Customer communications log and preferences.
- Berth quotes with conversion to reservations.
- Safety inspections with corrective actions.

## [0.13.0] - 2026-12-22

### Added

- Actor registry with roles and strict authorization mode.
- Vessel condition surveys with findings.
- Parking zones and permits.

## [0.12.0] - 2026-12-22

### Added

- Bank statement reconciliation with auto-matching.
- Security incident log with notes and severity tracking.
- Tender dock assignments.
- Visiting vessel guest berthing.

## [0.11.0] - 2026-12-22

### Added

- Charter fleet bookings with captain rules.
- Slip subletting with marina fee.
- Storm preparation actions and readiness.
- Club memberships with tiers, guest passes, and discounts.

## [0.10.0] - 2026-12-22

### Added

- Boat brokerage with listings, offers, and commission invoicing.
- Maintenance service plans with generated visits.
- Environmental waste log with containers and collections.
- Key and fob management with deposits and overdue tracking.

## [0.9.0] - 2026-12-22

### Added

- Dry-stack storage with forklift moves.
- Vessel and customer documents with expiry and compliance checks.
- Customer credit limits, holds, and exposure checks.
- Shore-power pedestals with assignments.

## [0.8.0] - 2026-12-22

### Added

- Winter storage spaces and bookings with monthly invoicing.
- Regattas with entries, results, and entry-fee invoicing.
- Security deposits ledger with return, forfeit, and invoice application.
- Staged dunning notices for overdue invoices.

## [0.7.0] - 2026-12-22

### Added

- Locker, dinghy rack, and trailer bay rentals with monthly invoicing.
- Marina services: pump-out, laundry, battery charging, crane lifts.
- Mooring field with inspection, length, and weight rules.
- Credit notes and oldest-first payment allocation.

## [0.6.2] - 2026-12-22

### Fixed

- Read-only commands (`pass check`, `tariff quote`, venue/pass lists)
  open the database read-only as documented.
- One home for length-of-stay discount tiers; dead constant removed.
- Backups and restores are created 0600 before data is written.
- CSV import reports integrity failures as rejected rows.
- Berth/venue closing guards take an injectable clock.

## [0.6.0] - 2026-12-22

### Added

- Venue event bookings with capacity/overlap checks and per-hour invoicing.
- Guest and vehicle access passes with plate and concurrency limits.
- Seasonal tariffs; reservation quotes apply them per night.
- Utility billing runs invoicing unbilled meter consumption per berth.

## [0.5.2] - 2026-12-22

### Fixed

- Contracts now pass the same vessel, berth, and insurance gate as
  reservations, on creation and on activation.
- JSON import validates value types against column types; CSV import is
  size-bounded like JSON import.
- Container entrypoint initialises once at start; the healthcheck is
  read-only.

## [0.5.0] - 2026-12-22

### Added

- Fuel dock: tanks, deliveries, sales, sale invoicing, low-stock status.
- Haul-out yard: spaces, scheduling with fit/overlap checks, day-rate
  invoicing.
- Crew: staff, shifts with rest rules, weekly hours, exact payroll.
- CSV import/export with per-row error reporting, customer statements,
  and insurance expiry alerts.

## [0.4.0] - 2026-12-22

### Added

- Waitlist transitions: `offer`, `place`, and `withdraw`.

### Fixed

- `--tax-basis-points` and `--recurrence-days` now reach the domain layer;
  both were parsed and silently dropped.
- A contract period cannot be invoiced twice, including overlaps.
- Closing a berth is blocked by active contracts as well as reservations.
- Backup and restore integrity checks open read-only and never migrate the
  artefact; migration splitting respects semicolons inside literals.

## [0.3.0] - 2026-12-22

### Added

- Contract period invoicing with monthly proration, late-fee invoicing,
  draft invoice splitting by weight, invoice tax lines, and money-string
  payments (`--amount 12.34`).
- Berth availability, customer/collection report, work-order SLA and
  recurring reports; reservations record a 20% deposit.
- Read-only database opens for reporting commands.

### Fixed

- Database constraint failures now leave through the typed exit-code
  contract instead of a traceback; exports are written mode `0600`;
  imports are size-bounded.
- Invoice listing and waitlist matching no longer issue per-row queries.

## [0.2.0] - 2026-12-22

### Added

- `--verbose` structured command logging to stderr.
- Expanded README covering features, usage, configuration, and architecture.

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
