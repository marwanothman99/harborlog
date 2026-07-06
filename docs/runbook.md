# Runbook

## Daily operation

The database is one file. Point `--db` (or `MOORWISE_DB`) at it and set
`MOORWISE_ACTOR` per operator so the audit trail attributes changes.
Per-operator defaults can live in `~/.config/moorwise/config.toml`
(keys `db`, `actor`, `json`, `log_format`, `error_log`; flags and
environment variables override it), so daily commands stay short.

## Backup

```bash
moorwise --db marina.db backup backups/marina-2026-12-22.db
```

Backup refuses to overwrite, verifies integrity, and writes mode `0600`.
Keep backups off the same disk. Test a restore before you need one:

```bash
moorwise restore backups/marina-2026-12-22.db /tmp/restore-check.db
moorwise --db /tmp/restore-check.db doctor
```

Restore refuses an existing target so a live database is never clobbered.

For backups that leave the building, encrypt them. The passphrase is
read only from the environment (at least 12 characters), never from a
command-line flag:

```bash
MOORWISE_BACKUP_PASSPHRASE='a long example passphrase' moorwise --db marina.db backup --encrypt backups/marina.enc
MOORWISE_BACKUP_PASSPHRASE='a long example passphrase' moorwise restore backups/marina.enc restored-enc.db
```

Restore detects the encrypted format itself; a wrong passphrase (or a
tampered file) is refused before anything is written. There is no
recovery if the passphrase is lost. The construction is documented in
[SECURITY.md](../SECURITY.md).

## Moving data

`export` writes every table as JSON; `import` loads it into an empty
database in one transaction. Use export/import to move between machines or
to inspect data; use backup/restore for disaster recovery.

## When something looks wrong

- `doctor` runs the deep checks: integrity, foreign keys, migration
  state, audit hash chain, expired actor tokens, strict mode's
  active-admin invariant, and database-file permissions. It exits 1
  naming every problem it found; warnings (for example legacy audit
  entries) do not fail it. Add `--backup-dir backups/` (and
  `--max-backup-age-days N`, default 7) to also fail when the newest
  backup file there is overdue; without a directory it reports the
  backup check as not checked rather than guessing. An integrity or
  foreign-key failure means restore from backup.
- `health` is the read-only probe for container healthchecks and
  monitors: exit 0 healthy, 1 unhealthy (schema behind or integrity
  failed), 2 database missing. It never creates or migrates anything,
  so it is safe to poll. `--verbose --log-format json` gives one
  structured JSON log line per command outcome on stderr.
- `metrics` is the read-only numbers snapshot (entity counts, open
  invoice balance, audit events, schema version, database bytes) for
  dashboards and capacity checks; `--format prometheus` emits
  `moorwise_<key>` gauges for a scraper/textfile collector. It never
  creates or migrates.
- Shell completions for bash, zsh, and fish are generated from the
  parser by the `completions` command (no database needed); redirect
  its output to your shell's completion directory, as each script's
  header comment describes.
- The manual page is likewise generated: `moorwise man` prints
  moorwise(1) in roff (no database needed); redirect it into a
  manpath directory to install. The committed copy is
  `docs/man/moorwise.1`.
- `--error-log PATH` (or `$MOORWISE_ERROR_LOG`) appends one JSON line
  per failed command to a local file — code, message, command, exit
  status, no secrets — for later review; successes write nothing.
- `audit list --entity reservation` shows who changed what, in order.
- `audit verify` recomputes the audit trail's SHA-256 hash chain and
  exits 1 naming the first broken entry if a hashed entry was edited,
  deleted, or reordered. Entries written before the chain existed are
  reported as legacy and are not covered; deleting the newest entries
  is only detectable by comparing the reported `chain_head` with a
  value recorded elsewhere, so note it down after important changes.
- Typed error codes (for example `berth_occupied`, `overpayment`) are stable
  and safe to script against; messages are for humans and may change.
