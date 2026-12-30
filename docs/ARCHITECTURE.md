# Architecture

Leasewright is one Python package with four layers and one direction of
dependency. Anything that decides whether an operation is allowed lives in the
domain layer; anything that persists lives in the store layer; the command line
only parses, calls and formats.

```
cli/        parse -> call -> format            (thin, no rules)
  |
service/    combine several stores in one action (invoice run, reports, backup)
  |
domain/     rules: state machine, schedules, proration, allocation, late fees
  |
store/      one module per entity family, bound SQL, audit on every write
  |
db/         connection, pragmas, append-only migrations, schema
```

`models/` holds the frozen dataclasses the store returns and the domain reasons
over. `wiring.py` gives every store and service the same two collaborators: the
database handle and the audit trail.

## Invariants

1. **Money is `int` cents.** `money.py` parses, rounds and allocates. Allocation
   uses largest remainder and always sums back to the total, including for
   negative totals (credits and refunds).
2. **Every write is one transaction.** `Database.transaction()` opens
   `BEGIN IMMEDIATE` and nested calls join the outer transaction, so a rule that
   reads before it writes re-reads under the write lock.
3. **Every mutation is audited, inside the same transaction.** `AuditTrail.record`
   refuses a blank actor and refuses to run outside a transaction.
4. **Values are bound, identifiers are allowlisted.** Column names for `ORDER BY`
   and updates go through `checked_column`; an unknown name raises rather than
   reaching SQL.
5. **Schedules are derived, never stored.** Rent comes from the base rent plus
   escalations, so a corrected escalation changes every future period at once.
6. **Proration has one home.** `calendar_math.period_fraction` is the only place
   a day-count convention becomes a fraction.

## Data flow of an invoice

1. `InvoiceService` loads the lease, its escalations, its recurring charges and
   the charge codes.
2. `domain.escalations.build_schedule` produces dated rent steps.
3. `domain.billing.rent_lines` splits the period at step boundaries and prorates
   each month chunk.
4. `domain.billing.recurring_lines` decides which recurring charges fall due.
5. `domain.billing.assemble_invoice` totals the lines, applies tax once to the
   taxable subtotal, and refuses an empty invoice.
6. `InvoiceStore.create_from_draft` writes the invoice and its lines in one
   transaction, with the audit entry.

## Schema and migrations

`db/migrations.py` holds an append-only list. A migration is never edited after
it ships: each carries a checksum, and a mismatch is an environment problem
rather than something to patch around. Versions must stay contiguous from 1.

## Error contract

`errors.py` defines the whole vocabulary. Every class carries a stable `code` and
one of three exit statuses, and `LeasewrightError.to_payload()` renders the JSON
body the CLI prints. Partial work is reported as `E_PARTIAL_RESULT` with the
applied and refused counts, never as success.
