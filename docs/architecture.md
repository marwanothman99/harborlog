# Architecture

Moorwise is layered so each rule has one home:

```
cli.py        parse flags, map typed errors to exit codes, print
handlers.py   one branch per leaf command: arguments -> domain call
render.py     text/JSON formatting only, no derivations
registry.py   customers, vessels, berths
bookings.py   reservations and contracts (shared occupancy check)
waitlist.py   waitlist entries and berth matching
billing.py    invoices, payments, utility meters
contract_billing.py contract periods, late fees, invoice splits
operations.py work orders and marina reports
transfer.py   export/import, backup/restore, audit listing
pricing.py    exact-cent money maths (pure)
scheduling.py fit, overlap, occupancy maths (pure)
reporting.py  arrears/revenue aggregation (pure)
maintenance.py urgency scoring and SLA planning (pure)
store.py      SQLite connection, migrations, transactions, audit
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
