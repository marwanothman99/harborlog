# Architecture

Moorwise is layered so each rule has one home:

```
cli.py        parse flags, map typed errors to exit codes, print
handlers.py   registry/booking commands: arguments -> domain call
handlers_operations.py billing/operations/report/data commands
render.py     text/JSON formatting only, no derivations
registry.py   customers, vessels, berths
bookings.py   reservations (shared occupancy check)
contracts.py  long-term contracts under the same occupancy rules
waitlist.py   waitlist entries and berth matching
billing.py    invoices, payments, utility meters
contract_billing.py contract periods, late fees, invoice splits
fuel.py       fuel dock tanks, deliveries, sales
yard.py       haul-out spaces and scheduling
crew.py       staff, shifts, payroll
csv_io.py     CSV import/export with per-row savepoints
statements.py customer statements, insurance alerts
operations.py work orders and marina reports
transfer.py   export/import, backup/restore, audit listing
pricing.py    exact-cent money maths (pure)
scheduling.py fit, overlap, occupancy maths (pure)
reporting.py  arrears/revenue aggregation (pure)
maintenance.py urgency scoring and SLA planning (pure)
store.py      SQLite connection, transactions, audit
schema.py     append-only migrations
validate.py   shared input validation
errors.py     typed errors with stable codes and exit statuses
```

## Invariants

- A berth-night is promised once. Reservations and active contracts share
  one occupancy check, executed inside `BEGIN IMMEDIATE` so concurrent
  operators cannot both pass the check and both insert.
- Invoice totals are derived from lines, never stored, so they cannot
  disagree with the lines. Status is recomputed from payments in the same
  transaction that records the payment.
- Every mutation writes an audit row in the same transaction.
- Migrations are append-only and contiguity-checked; each applies atomically.
- Import applies the whole file in one transaction into an empty database;
  unknown tables or columns fail the import. Import files are size-bounded
  and exports are written mode `0600`.
- Read-only commands open the database with SQLite `mode=ro`: they never
  create, migrate, or write. Database errors leave through the same typed
  exit-code contract as validation errors, never as tracebacks.

## Data and egress

All data lives in one SQLite file (mode `0600`). Moorwise makes no network
calls and sends nothing anywhere. Export is a JSON document the operator
chooses to write; backup is a verified copy of the database file.

## Module layout (0.26)

No source file exceeds 500 lines. The CLI parser is split by area
(`cli_core`, `cli_operations`, `cli_services`, `cli_facilities`,
`cli_jobs`, `cli_leisure`, `cli_admin`, shared `cli_common`); depth
handlers are split the same way (`handlers_marina`, `handlers_finance`,
`handlers_site`, `handlers_customer`, `handlers_harbour`,
`handlers_jobs`, `handlers_leisure`) behind the thin
`handlers_depth.dispatch_depth` router; migrations live in
`schema_migrations_1` … `schema_migrations_6`, concatenated in order
by `schema.py`. New migrations append to the last chunk.
