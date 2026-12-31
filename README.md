# Leasewright

Lease administration and rent-roll engine for small commercial property managers.

Leasewright keeps the money chain of a leased portfolio in one place: properties,
units, tenants, leases with their escalation schedules, recurring charges, monthly
billing with exact proration, payment application, aging, late fees, CAM
allocation, renewals and terminations, with an audit trail on every mutation.

## Why it exists

A manager running twenty to two hundred units outgrows a spreadsheet the moment a
lease escalates mid-month, a tenant pays a partial invoice, or a CAM pool has to
be re-allocated after one tenant vacates. Leasewright models those cases as rules
instead of formulas typed into cells, and it refuses input it cannot represent
exactly rather than rounding quietly.

Three decisions shape the whole tool:

* **Money is integer cents, always.** No float, no half cent. Parsing refuses a
  third decimal place, a thousands separator and an exponent instead of guessing
  what the writer meant.
* **Proration is explicit.** Every lease names a day-count convention, and rent,
  charges and CAM allocations for that lease use the same one, so an invoice
  reconciles with itself.
* **A refusal is an answer.** Invalid input, a missing reference, an illegal
  state change and a partial batch all exit with a documented status and a
  stable error code, never with a silent default.

## Install

```bash
pip install -e .[dev]
```

Python 3.10 or newer. The database is a single SQLite file, created `0600`.

## Quickstart

Every command takes `--db` (default `leasewright.db`), `--actor` (or
`LEASEWRIGHT_ACTOR`) and `--json`.

```bash
leasewright --db demo.db --actor trial property create --code P1 --name "Depot North" --street "1 Main St" --city Springfield --country-code US --timezone America/Chicago
leasewright --db demo.db --actor trial unit create --property P1 --code A-1 --area-milli-sqm 125500 --market-rent-cents 320000
leasewright --db demo.db --actor trial party create --code T1 --legal-name "Acme Ltd" --email ops@acme.test
leasewright --db demo.db --actor trial charge-code create --code RENT --name "Base rent" --kind rent
leasewright --db demo.db --actor trial charge-code create --code CAM --name "Common area maintenance" --kind cam --taxable
leasewright --db demo.db --actor trial lease create --code L-1 --property P1 --unit A-1 --tenant T1 --start 2026-01-01 --end 2030-12-31 --base-rent-cents 300000 --deposit-cents 600000
leasewright --db demo.db --actor trial lease activate L-1
leasewright --db demo.db --actor trial lease escalation add L-1 --effective 2026-07-01 --kind fixed_percent --percent-bp 300
leasewright --db demo.db --actor trial lease charge add L-1 --charge-code CAM --amount-cents 25000 --frequency monthly --start 2026-01-01
leasewright --db demo.db --actor trial invoice generate --lease L-1 --day 2026-01-15 --tax-rate-bp 2000
leasewright --db demo.db --actor trial invoice issue L-1/2026-01
leasewright --db demo.db --actor trial payment record --lease L-1 --received-on 2026-01-20 --amount-cents 100000
leasewright --db demo.db --actor trial report rent-roll --as-of 2026-08-01
leasewright --db demo.db --actor trial report aging --as-of 2026-03-05
leasewright --db demo.db --actor trial admin doctor
```

The full command surface is in [docs/COMMANDS.md](docs/COMMANDS.md).

## What it models

| Record | What it carries |
| --- | --- |
| Property | address, currency, timezone, fiscal year start |
| Unit | area in thousandths of a square metre, status, market rent |
| Tenant | legal name, contact, tax id, billing address |
| Charge code | kind (rent, CAM, tax, ...), taxable flag, allocation basis |
| Lease | term, billing day, proration convention, base rent, deposit, notice |
| Escalation | fixed percent, fixed amount, or CPI with floor and cap |
| Lease charge | recurring amount with its own frequency and window |
| Invoice | period, lines, tax, total, status |
| Payment | amount, method, reference, unapplied remainder |
| CAM pool | fiscal year total and per-lease share |
| Audit entry | actor, action, entity, JSON detail |

## How the money is computed

An invoice is derived, never typed. The service reads the lease, its escalation
schedule, its recurring charges and the abatements that are running, and the
domain layer turns them into lines:

1. **Rent** is split at every escalation date inside the billing period and
   prorated per month chunk on the lease's own day-count convention, so a lease
   that escalates on the 16th pays the old rent for fifteen days and the new one
   for the rest, and the two parts add up to the month.
2. **Recurring charges** (CAM, insurance, parking) are prorated on the same
   convention, each with its own frequency and window.
3. **Abatements** arrive as credit lines: the rent schedule keeps saying what the
   lease earns, and the concession shows where an auditor looks for it.
4. **Tax** is applied once to the taxable subtotal rather than line by line, so
   the invoice agrees with the tax authority's arithmetic instead of drifting a
   cent per line.

A payment is applied oldest invoice first and keeps its unapplied remainder, so a
partial payment is a state the tool can describe rather than a rounding error.
Aged receivables, late fees and CAM true-ups are all read from those same rows.

## Operations

A nightly run is one command per step, and every step is safe to repeat:

```bash
leasewright --db demo.db --actor trial invoice generate-all --day 2026-02-01
leasewright --db demo.db --actor trial invoice late-fees --grace-days 5 --percent-bp 100
leasewright --db demo.db --actor trial admin backup demo.db.bak
leasewright --db demo.db --actor trial admin healthcheck
```

In production each line runs against the live database and the backup lands on a
different disk.

`admin healthcheck` exits 1 when the install is not fit to run, which is what the
container healthcheck and the CI job read. Logs are JSON on stderr and silent by
default; `LEASEWRIGHT_LOG_LEVEL=INFO` turns on the per-command trace when a run
misbehaves. See [docs/RUNBOOK.md](docs/RUNBOOK.md).

## What a run refuses

The tool is built to say no in the cases where a spreadsheet says nothing:

* a rent that cannot be represented in whole cents,
* a billing period that overlaps a live invoice of the same lease; once that invoice is void the
  period can be billed again, under a new number,
* a termination before the lease started, or a refund before the termination,
* an abatement that starts outside the term,
* a void of an invoice that already carries payments,
* a portfolio run where one lease is misconfigured: the other invoices are still
  created and the failure is reported per lease with its code.

## Data model and invariants

The database is one SQLite file with a schema applied by append-only migrations.
A migration is never edited once it has been applied: each one carries a checksum
and a mismatch is an environment problem the tool refuses to work around, because
a database that disagrees with the binary about its own history cannot be trusted
with money.

Three invariants hold across every table:

* **Amounts are integer cents.** A column holding money is `INTEGER`, and every
  derived amount is rounded once, at the end, with a named mode.
* **Every mutation is audited.** A write records the actor, the action, the
  entity and a JSON detail in the same transaction as the change, so an audit
  entry cannot describe a write that rolled back, and a write cannot land without
  one.
* **References are enforced by the database.** Deleting a lease that has invoices
  is refused by the foreign key, not by a check the application might forget.

The layers are one-way: `cli` calls `service`, `service` calls `store` and
`domain`, and `domain` is pure. Nothing in `domain` opens a database or reads the
clock, which is why the money rules are tested without a fixture.

## Exit statuses

| Status | Meaning |
| --- | --- |
| 0 | the question was answered |
| 1 | the answer is negative or partial (a rule refused, some rows failed) |
| 2 | the input or the environment cannot be used |

Error codes are stable and appear in every message, e.g. `E_NOT_FOUND`,
`E_CONFLICT`, `E_RULE_VIOLATION`, `E_UNUSABLE_INPUT`, `E_PARTIAL_RESULT`.

## Documentation

* [docs/COMMANDS.md](docs/COMMANDS.md) — every command, option and exit status
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — layers, invariants, data flow
* [docs/SECURITY.md](docs/SECURITY.md) — what the audit trail does and does not prove
* [docs/RUNBOOK.md](docs/RUNBOOK.md) — backup, restore, migration and recovery
* [CONTRIBUTING.md](CONTRIBUTING.md) — how to change the code and keep the gates green
* [CHANGELOG.md](CHANGELOG.md) — released versions

## Development

```bash
uv sync --locked --extra dev
uv run pytest --cov=leasewright --cov-fail-under=88
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests
uv run python scripts/duplication.py src --max-filtered 26 --max-blocks 12
```

## Testing and the gates

The suite is behaviour-first: it drives the real entry point for the command
surface and calls the domain functions directly for the money rules. Every gate
below is enforced in CI and can be run locally exactly as CI runs it:

| Gate | What it catches |
| --- | --- |
| `pytest --cov-fail-under=88` | an untested path, not just a missing test |
| `ruff check` and `ruff format --check` | style drift and unused imports |
| `mypy src tests` | a wrong type on a money path |
| `scripts/duplication.py` | copy-pasted logic, measured on logic lines only (reported, not blocking) |
| `ruff check --select S src` | a shell call, a weak hash, a hardcoded secret |
| `admin healthcheck` | a database the build cannot serve |

The duplication measure reports every number it knows - raw repeated lines, the
filtered figure that carries logic, repeated six-line blocks, similar function
pairs and the five worst pairs - and it runs in CI with `continue-on-error`, so a
red number is printed and written in the CHANGELOG without failing the build.
Brackets, imports, decorators and lone parameters are excluded from the filtered
figure, because counting them measures the formatter rather than the author. The
ceiling only ever moves down, and no one lowers a ceiling to turn the number green.

## Licence

MIT. See [LICENSE](LICENSE).
