# Security

## Reporting

Report vulnerabilities privately to the maintainer named in `pyproject.toml`.
Do not open a public issue for an unpatched vulnerability.

## Data handling

- The database and backups are created with mode `0600`; they contain
  customer contact details and payment history.
- Every mutation is recorded in the audit trail with a required, non-blank
  actor (`--actor` / `MOORWISE_ACTOR`). This is **attribution, not
  authentication**: anyone with shell access to the database file can claim
  any actor name. Protect the file and the host accordingly.
- No network access, no telemetry, no secrets in configuration. The only
  environment variables read are `MOORWISE_DB` and `MOORWISE_ACTOR`.
- All SQL values are bound parameters. Table and column names in import and
  export come from a closed allowlist in `transfer.py`, never from input.
- Search terms escape LIKE wildcards, so `%` and `_` match literally.
- Money is integer cents; parsing refuses fractional cents rather than
  rounding silently.

## Dependency freeze policy

Every library, direct and transitive, is capped at its last release line of
December 2024 or earlier. `pyproject.toml` sets
`exclude-newer = "2024-12-31T23:59:59Z"` for uv, the lockfile is committed,
CI installs with `uv sync --locked`, and Dependabot is configured to ignore
versions past the caps. The runtime itself has no third-party dependencies;
the freeze applies to the development toolchain.

This is a deliberate policy choice with a real cost: security fixes released
after December 2024 are not taken. `pip-audit` runs in CI so known
advisories against the frozen set are visible rather than silent.


## Strict actor mode

Registering actors with roles (`admin`, `operator`, `viewer`) and enabling
`actor strict on` makes the CLI authorize every command: viewers are
read-only, operators may write, and only admins manage actors. This is
authorization over a claimed name, not authentication; pair it with operating
system account controls on the database file.
