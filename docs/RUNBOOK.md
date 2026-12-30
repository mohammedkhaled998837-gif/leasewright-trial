# Runbook

## Daily

```bash
leasewright --db live.db admin doctor
leasewright --db live.db --actor ops invoice generate-all
leasewright --db live.db report aging
```

`invoice generate-all` exits `1` with `E_PARTIAL_RESULT` when some leases were
refused. The refused list names each lease and its error code; fix those leases
and run the command again. Invoices already created are not duplicated, because
a lease can only carry one invoice per period.

## Weekly

```bash
leasewright --db live.db --actor ops lease expire-sweep
leasewright --db live.db report rent-roll
leasewright --db live.db report forecast --months 3
```

`expire-sweep` moves leases whose term has run out to `expired` and audits each
one. A lease that should have continued into holdover must be moved before the
sweep runs.

## Backup

```bash
leasewright --db live.db admin backup /backups/leasewright-2026-01-31.db
leasewright --db live.db admin verify-backup /backups/leasewright-2026-01-31.db
```

Take a backup before every upgrade. The file is written `0600` and the command
refuses to overwrite an existing one, so a daily job needs a dated filename.

## Restore

```bash
leasewright --db live.db admin verify-backup /backups/leasewright-2026-01-31.db
leasewright --db live.db admin restore /backups/leasewright-2026-01-31.db
leasewright --db live.db admin doctor
```

The previous database is kept as `live.db.pre-restore`. Restore replaces the
whole file: any change made after the backup is gone.

## Upgrading

1. Take a backup.
2. Install the new version.
3. Run `leasewright --db live.db admin migrate`.
4. Run `admin doctor`; it reports the schema version and the migration count.

Migrations are append-only and each runs in its own transaction. A checksum
mismatch means the binary and the file disagree about history: stop, restore the
backup, and report it.

## Recovering from a half-finished batch

Every multi-row write is one transaction, so a crash leaves either the whole
batch or none of it. If `invoice generate-all` reports refusals, the created
invoices are committed; re-running only fills the gaps.

## When a rule refuses

| Code | Meaning | What to do |
| --- | --- | --- |
| `E_NOT_FOUND` | a referenced record does not exist | check the code or id |
| `E_CONFLICT` | the write collides with an existing record | inspect the existing row |
| `E_RULE_VIOLATION` | the domain refused the operation | read the message; the state machine or a term is in the way |
| `E_UNUSABLE_INPUT` | the input cannot be interpreted | fix the value; the message names the field |
| `E_PARTIAL_RESULT` | some rows applied, some refused | fix the listed rows and re-run |


## Watching a run

Every command writes JSON log lines to stderr through structlog. The default
level is `WARNING`, so a healthy run says nothing at all; when a nightly job
misbehaves, run it again with `LEASEWRIGHT_LOG_LEVEL=INFO` and each command
records its path, actor, duration and outcome.

```bash
LEASEWRIGHT_LOG_LEVEL=INFO leasewright --db /data/leasewright.db invoice generate-all
```

`leasewright admin healthcheck` answers whether the install is fit to run and
exits 1 when it is not; the container's `HEALTHCHECK` and the CI job both call
it, so a broken deploy fails loudly instead of quietly.

One of its checks is the renewal pipeline: an exercised renewal whose successor
lease should have started and is still in draft fails the check by name and lease
code. The tenant in that state stops being billed the day the old term ends, and
nothing else in the install complains, so this is the check that catches it before
the month turns over.

What an operator has, beyond the healthcheck and the JSON log lines:

- `leasewright admin metrics` prints the counters the work itself bumps - invoices
  raised, payments applied, letters sent, renewals exercised, CAM true-ups,
  percentage-rent adjustments - either as a table or with `--format prometheus` in the
  text format a scraper reads. Each counter is bumped inside the transaction that does
  the work, so a rolled-back action is never counted.
- `leasewright admin errors` prints the journal an unexpected crash writes to. The
  healthcheck fails while anything landed there in the last seven days, so a crash is
  not only in a log nobody kept.
- Setting `LEASEWRIGHT_SENTRY_DSN` reports those same crashes to Sentry through its
  SDK. The DSN is read at run time, so the same image reports for whichever install
  sets it, and an install without one keeps the local journal as its record.
