# Security

## Reporting

Report vulnerabilities privately to the maintainer named in `pyproject.toml`.
Do not open a public issue for an unpatched vulnerability.

## Data handling

- The database and backups are created with mode `0600`; they contain
  customer contact details and payment history.
- Every mutation is recorded in the audit trail with a required, non-blank
  actor (`--actor` / `MOORWISE_ACTOR`). On its own that name is
  **attribution, not authentication**: anyone with shell access to the
  database file can claim any actor name. Per-actor tokens (below) close
  that gap for actors who have one, but protect the file and the host
  regardless.
- Audit entries are hash-chained (SHA-256 over the previous entry's
  hash and the entry's fields); `audit verify` detects edits, deletions,
  and reordering of hashed entries and names the first broken one.
  Entries predating the chain are reported as legacy, not silently
  trusted, and tail truncation is only detectable against a
  `chain_head` value recorded outside the database. The chain makes
  tampering evident, not impossible: file and host controls still apply.
- No network access and no telemetry. Environment variables read are
  `MOORWISE_DB`, `MOORWISE_ACTOR`, `MOORWISE_ACTOR_TOKEN`,
  `MOORWISE_CONFIG`, `MOORWISE_ERROR_LOG`, and
  `MOORWISE_BACKUP_PASSPHRASE`.
- `backup --encrypt` encrypts the verified backup with a passphrase
  taken only from `$MOORWISE_BACKUP_PASSPHRASE` (never argv, never
  stored or audited; minimum 12 characters). The runtime is
  standard-library only, so there is no AES-GCM/ChaCha20-Poly1305:
  the format is PBKDF2-HMAC-SHA256 (600,000 iterations, random salt)
  deriving separate encryption and MAC keys, an HMAC-SHA256
  counter-mode keystream, and encrypt-then-MAC verified before any
  plaintext is written. That is a sound construction from a reviewed
  primitive, but it is not a standard AEAD and has had no external
  audit; the header is versioned so it can be replaced. A wrong
  passphrase and a tampered file are refused identically, and a lost
  passphrase means a lost backup.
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


## Strict actor mode and actor tokens

Registering actors with roles (`admin`, `operator`, `viewer`) and enabling
`actor strict on` makes the CLI authorize every command: viewers are
read-only, operators may write, and only admins manage actors.

An admin can also give an actor a token with
`actor set-token --name NAME --token-file PATH`, reading the new token
(16-256 characters; a passphrase is fine) from a private file (mode
`0600` or stricter, one token line). Only the token's SHA-256 hash is
stored, and the token is never written to the audit trail or printed.
While strict mode
is on, an actor with a token must present it on every command, via
`--actor-token-file PATH` (preferred: mode `0600` or stricter, one
token line) or `$MOORWISE_ACTOR_TOKEN`; a missing or
wrong token is refused before the command runs. Actors without a token
keep the claimed-name behaviour, so tokens can be rolled out one person
at a time -- but until every actor has one, anyone who can run the CLI
can still claim a tokenless actor's name. Setting a token again rotates
it; the old token stops working immediately. `--expires-on YYYY-MM-DD`
bounds a token's life: it is valid through that date and refused
afterwards (`actor_token_expired`) until an admin rotates or clears it
(`actor clear-token --name NAME`, which returns the actor to
claimed-name behaviour). Rotating without `--expires-on` clears the
previous expiry rather than inheriting it, and `actor report` counts
expired tokens so they can be chased before they lock someone out.

Limits, plainly: a token is a bearer credential, not a signature. It is
never accepted on argv, where it would leak into shell history and the
process list -- neither when presenting it (`--actor-token-file` or
`$MOORWISE_ACTOR_TOKEN`) nor when setting it (`actor set-token
--token-file PATH`; breaking change: the former `--token TOKEN` flag
is removed, so scripts must write the new token to a private file
first, and any token previously set via argv should be rotated if
that exposure matters).
Token hashes are part of the database and of JSON exports, so protect
exports like the database itself (both are created `0600`); the minimum
token length makes offline guessing of a leaked hash expensive, not
impossible. And none of this replaces operating-system account controls:
anyone who can write the database file can rewrite the registry itself.
