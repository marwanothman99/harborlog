# Runbook

## Daily operation

The database is one file. Point `--db` (or `MOORWISE_DB`) at it and set
`MOORWISE_ACTOR` per operator so the audit trail attributes changes.
Per-operator defaults can live in `~/.config/harborlog/config.toml`
(keys `db`, `actor`, `json`, `log_format`, `error_log`; flags and
environment variables override it), so daily commands stay short.

## Backup

```bash
harborlog --db marina.db backup backups/marina-2026-12-22.db
```

Backup refuses to overwrite, verifies integrity, and writes mode `0600`.
Keep backups off the same disk. Test a restore before you need one:

```bash
harborlog restore backups/marina-2026-12-22.db /tmp/restore-check.db
harborlog --db /tmp/restore-check.db doctor
```

Restore refuses an existing target so a live database is never clobbered.

For backups that leave the building, encrypt them. The passphrase is
read only from the environment (at least 12 characters), never from a
command-line flag:

```bash
MOORWISE_BACKUP_PASSPHRASE='a long example passphrase' harborlog --db marina.db backup --encrypt backups/marina.enc
MOORWISE_BACKUP_PASSPHRASE='a long example passphrase' harborlog restore backups/marina.enc restored-enc.db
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
  `harborlog_<key>` gauges for a scraper/textfile collector. It never
  creates or migrates.
- Shell completions for bash, zsh, and fish are generated from the
  parser by the `completions` command (no database needed); redirect
  its output to your shell's completion directory, as each script's
  header comment describes.
- The manual page is likewise generated: `harborlog man` prints
  harborlog(1) in roff (no database needed); redirect it into a
  manpath directory to install. The committed copy is
  `docs/man/harborlog.1`.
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
## Error codes

Every failure carries a typed error code (for example `berth_occupied`,
`overpayment`) in the JSON `error` field and in the `--error-log` line.
The code is the contract and is safe to script against; the message is
for humans and may change. There is no separate registry file, because
most codes are generated from a naming scheme rather than listed:

- Outside the venue families, codes are literals at the raise site in
  `src/harborlog/*.py`.
- Each venue family binds once with `bind_venue(family, unit, ...)` in
  its own module, and `venue_spec.py` derives its spec codes from those
  two names: `duplicate_<family>_code`, `<entity>_occupied`,
  `<entity>_not_available`, `<entity>_has_future_bookings`,
  `invalid_<family>_transition`, `invalid_<family>_interval`,
  `<family>_booking_too_long`, `<family>_booking_not_completed`,
  `<family>_booking_already_invoiced`, and (where deposits apply)
  `<family>_booking_not_finished`, `<family>_deposit_already_settled`
  and `<family>_deposit_forfeit_needs_completed`. The entity is
  `<family>_<unit>`, or just `<family>` when the two are the same, so
  the arcade family (`bind_venue("arcade", "room", ...)`) raises
  `duplicate_arcade_code` and `arcade_room_occupied`.
- Booking-guard codes in `venue_guards.py` and the `venue_*_guards.py`
  modules follow the same prefixing: `<family>_<suffix>` for a declared
  requirement (for example `<family>_wind_too_strong`),
  `invalid_<family>_<field>` for a bad field value, and
  `<family>_<field>_exceed_<unit>` or `<family>_not_enough_<field>`
  when a booking asks for more than the venue holds.
- The few codes that break the pattern are passed explicitly at the
  bind site, never derived differently in secret: clubhouse uses
  `duplicate_room_code`, and gym uses `duplicate_gym_room_code` and
  `gym_room_full`.

Stability policy: within a major version a code is never renamed,
removed, or reused for a different failure; new families, fields, and
guards only add codes. Renaming a family or unit would rename its
codes, so it is a breaking change for a major release, not a refactor.

To enumerate the codes a checkout can raise, list the families, the
generation templates, and the literal codes the tests pin:

```
grep -rn 'bind_venue(' src/harborlog/
grep -rhoE 'f"[^"]*\{(spec\.family|self\.spec\.family|family|entity|prefix)[^"]*"' src/harborlog/venue_*.py | sort -u
grep -rhoE 'code == "[a-z0-9_]+"' tests/ | sort -u
```

The template list also shows the derived table and entity names; the
test list is the literal codes actually asserted, family by family.
