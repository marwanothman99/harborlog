# Runbook

## Daily operation

The database is one file. Point `--db` (or `MOORWISE_DB`) at it and set
`MOORWISE_ACTOR` per operator so the audit trail attributes changes.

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

## Moving data

`export` writes every table as JSON; `import` loads it into an empty
database in one transaction. Use export/import to move between machines or
to inspect data; use backup/restore for disaster recovery.

## When something looks wrong

- `doctor` reports integrity. A failure means restore from backup.
- `health` is the read-only probe for container healthchecks and
  monitors: exit 0 healthy, 1 unhealthy (schema behind or integrity
  failed), 2 database missing. It never creates or migrates anything,
  so it is safe to poll. `--verbose --log-format json` gives one
  structured JSON log line per command outcome on stderr.
- `audit list --entity reservation` shows who changed what, in order.
- Typed error codes (for example `berth_occupied`, `overpayment`) are stable
  and safe to script against; messages are for humans and may change.
