# Moorwise

Marina berth and vessel operations from the command line: customers, vessels,
berths, reservations with fit and overlap checks, long-term contracts,
invoicing and payments, utility meters, maintenance work orders, a waitlist,
reporting, import/export, backup/restore, and a full audit trail.

Money is stored as integer USD cents. Dates are ISO `YYYY-MM-DD`.
A reservation occupies `[start, end)`: the checkout day is free.

## Install

```bash
uv sync --locked
uv run moorwise --help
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

Every command accepts `--json` for machine-readable output and `--actor`
to attribute mutations in the audit trail (default: `local-owner`).

Exit codes: `0` answered, `1` negative/partial answer, `2` unusable input.

## Development

```bash
uv sync --locked
uv run pytest
uv run ruff check .
uv run mypy
```

Dependency policy: every library, direct and transitive, is capped at its
last release line of December 2024 or earlier (`exclude-newer = "2024-12-31T23:59:59Z"`).
See `SECURITY.md`.
