# Security

## What the audit trail proves

Every mutation writes an audit row inside the same transaction as the change:
who, what, which record, and a JSON detail payload. A write cannot land without
one, and `AuditTrail.record` refuses a blank actor.

**The actor is attribution, not authentication.** Leasewright runs on one
machine against one database file and trusts the caller to say who it is; there
is no login, no session and no signature. Treat the actor field as a record of
who claims to have made a change, and use operating-system accounts and file
permissions for real separation of duties.

## Files and permissions

* The database file is created `0600` and the mode is set on every open.
* Backups are written `0600`, and `admin backup` refuses to overwrite an
  existing file.
* `admin restore` verifies the source with `PRAGMA integrity_check` and refuses a
  file that is not a leasewright database, then keeps the replaced database as
  `<target>.pre-restore` rather than deleting it.

## SQL

Values are always bound parameters. Identifiers never come from input: `ORDER BY`
columns and update fields go through a closed allowlist (`checked_column`) and an
unknown name raises a typed error. `IN` lists are bound as one JSON parameter for
`json_each` where a list is needed, which keeps statement text constant.

## Secrets

Leasewright needs no credentials to run. Configuration is injected by the caller;
the CLI reads only `LEASEWRIGHT_ACTOR` and the `--db` path. No secret is read from
or written to the database, and the repository's hygiene test fails the build if
a secret-shaped string is ever tracked.

## Input handling

* Money is parsed from decimal text and refuses a third decimal place, thousands
  separators, exponents and magnitudes past the documented limit.
* Dates are ISO `YYYY-MM-DD`; anything else is refused by the parser.
* CSV and JSON imports (see the import layer) refuse unparseable rows rather than
  guessing, and report partial results with an explicit code.

## Reporting a problem

Open an issue with the command, the expected outcome and the actual one. Do not
attach a database file: it contains tenant names and money.
