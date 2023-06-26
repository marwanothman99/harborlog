# Command reference

Global options come before the command: `--db PATH` (or `$MOORWISE_DB`),
`--json`, `--actor NAME` (or `$MOORWISE_ACTOR`, default `local-owner`).

Exit codes: `0` answered, `1` negative/partial answer (not found, conflict,
wrong state), `2` unusable input or environment.

## Setup

- `init` — create or migrate the database.
- `doctor` — integrity check and table count.

## Registry

- `customer add|list|show|status`
- `vessel add|list|show`
- `berth add|list|show|status`

Dimensions are centimetres. A vessel fits a berth when length and beam plus
50 cm clearance fit, and draft fits exactly.

## Bookings

- `reservation book|list|show|check-in|check-out|cancel|no-show`
  Interval `[start, end)`; the quote applies length-of-stay discounts
  (5% at 7 nights, 10% at 14, 20% at 30). Insurance must cover the stay.
- `contract create|list|show|activate|end|terminate`
  Draft contracts do not block a berth; activation re-checks occupancy.
- `waitlist join|matches`

## Billing

- `invoice create|list|show|issue|void|pay`
  Lines are `--line 'description:quantity:unit_cents'`, repeatable.
  Overpayment is refused, never clamped.
- `meter record` — electricity (38 cents/kWh) and water (210 cents/m3);
  readings that go backwards or repeat a date are refused.

## Operations

- `work create|queue|show|start|block|reopen|done|cancel`
  Closing requires `--actual-cents`.
- `report occupancy|arrears|revenue`

## Data

- `export [--out FILE]`, `import FILE` (empty database only),
  `backup DESTINATION`, `restore SOURCE DESTINATION` (target must not exist),
  `audit list [--entity NAME] [--limit N]`
