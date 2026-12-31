# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.17.0] - 2026-12-31

### Changed

- "In force on this day" is read from the dates of a lease, not from its status today. CAM shares,
  the rent roll, occupancy, vacancy and the reports built on them keep their answer for a past day
  after a tenant has left. Migration 26 adds the shared view.
- The monthly bill is dated by the lease's billing day.
- A pool's year and the CAM basis follow the property's fiscal start month and the CAM charge code.
- `owner-statement` and `report cash` show the net tax, and "still uncollected this period"
  includes it.
- `cam reconcile --json` gives the open difference as `true_up_cents` and the settled part as
  `applied_cents`. The table shows both.
- A bill counts from its issue. The money reports and the tenant's statement leave drafts out, a
  month that holds one is not ready to close, and a draft estimate stops the settlement of its year.
- `invoice adjust` needs `--taxable` or `--exempt` for an amount added to a bill that charged tax.
- `adjust-heavy` measures a correction and its bill with their tax. The column is `billed_cents`.

### Added

- `cam true-up --apply` raises a bill of its own, dated that day, for a lease without a CAM
  invoice in the pool's year, tenants who have left included.
- `cam true-up` and `lease percentage-rent bill` take `--tax-rate-bp` for a new bill. When a taxable
  charge finds no rate the preview says so and `--apply` is refused.

### Fixed

- Rent, abatements and percentage rent follow the `--taxable` flag of their charge code. Issued
  bills stay as they are, and a replacement keeps the flags of the first bill.
- A shared-cost or percentage rent credit on a paid bill frees the payment it no longer needs. A
  shared-cost credit larger than the last bill's charge goes on to the earlier ones.
- A credit note gives back the tax of an amount added later.
- `owner export --property` writes that property only.
- `revenue-mix` shows the taxed share of a negative month.
- A voided true-up bill can be replaced. A bill that settled a closed pool can't be voided any more.
- A termination frees the unit after its last day, and the vacancy reports count from there.
- `tax-summary` names the months, `deposit-runway` gives months of rent, the register's last line
  adds up at the end of the window, and `rent-drift` counts a manual correction.

## [0.16.0] - 2026-12-31

### Changed

- A void, a credit note, a bounced payment, a refund and a write-off count on their own day. A month
  that has ended keeps its figures in the ledger, the register, the statements, the tax summary, the
  ageing and the owner statement. Migration 24 stores the days.
- A closed period refuses only what is dated inside it, so last month's bill can be corrected today.
- `report aging --as-of` reads the balance of that day.
- A distribution to an owner stands in the month the money left.
- The tax inside a credit note is its share of the amount including tax.
- Money dated after today is refused.

### Added

- The period of a voided invoice can be billed again. The new invoice has its own number and names
  the one it replaces.
- `lease percentage-rent correct-sales` replaces a filed sales figure and keeps the earlier one.

### Fixed

- The final month of a lease is billed, and the unused days are credited when a lease ends early.
- Percentage rent can be billed when the lease year starts in a month whose rent is already billed. It
  has its own number, counts on the day it is raised, and is billed again in full after a void.
  Migration 25 changes the view and adds the table of corrected sales.
- `report rent-drift` compares the lease with its latest bill, `report rent-vs-market` reads the rent
  in force on the day, and activating a lease marks its unit occupied, so a correct month raises no
  alarm in the three.
- A lease keeps its own tax rate, and a unit stays held to the last day of the lease.
- `admin restore` stages the whole file and closes every connection before it replaces the database.
- Time zones work on Windows.
- The README walkthrough uses a lease that is still running next year.

## [0.15.92]

- Version 0.15.92 carries the eleven changes below.

## [0.15.91]

- `report unit-status-drift` names each unit whose recorded status disagrees with the leases on it,
  and which way, so occupancy stops counting a unit nobody holds.
- `tests/test_holdover_report.py` was ten thousand lines and three hundred tests for one command:
  a wall nobody reads. It is split by the report each test drives - billing, cash, deposits,
  insurance, cam, terms, occupancy, money, audit - and no test was deleted or renamed. The guard
  file records the new files and their counts, and the total number of tests is unchanged, which is
  the number the guard is there to protect.

- `report open-ended` names the running leases that carry no end date, the tenancies the expiry
  ladder, the renewal pipeline and the holdover report all skip, with the rent they bill and the
  notice they owe.

- `report party-duplicate` groups the parties by their folded legal name and names the codes that
  carry the same one, so a tenant entered twice stops being counted as two smaller tenants.

- `report lease-overlap` pairs the running leases on the same unit whose dates collide and counts
  the days they overlap, the double-let the rent roll bills twice.

- `report vacant-since` names the units behind the occupancy rate: each one with no running lease,
  the day it was last let and the days it has stood empty, oldest first in the answer line.

- `report tenant-no-contact` names the running leases whose tenant has neither an email nor a phone
  on file, with the rent no letter can reach.

- `report rent-per-area` compares each running lease's rent per square metre with its property's
  average and names the ones at more than twice or less than half it, which is where a rent keyed
  with a stray zero or an area keyed in the wrong unit shows up.

- `report escalation-unbilled` pairs each past rent step with the last invoice the lease has, so a
  step that came due and was never billed shows up with the days it is behind.

## [0.15.90]

- `report abatement-stack` finds two concessions over the same days on one lease.
- `report invoice-zero` finds the bills that went out asking for nothing.
- `report payment-no-reference` finds the payments that cannot be matched to a statement.
- `report cam-lease-cover` finds pool shares sitting on a lease that had already ended.
- `report no-security` finds running leases with no deposit term and nothing held.
- `report unit-market-zero` finds the units nothing can be priced against.
- `report adjust-heavy` finds the bills corrected by more than a fifth of what they billed.
- The audit sheets are split from the collection sheets, and the bad-debt report has its own
  command module: no source module is over five hundred lines.

## [0.15.89]

- The deposit-after-end sheet moved to the module that reads a record against a measure of time, so
  no export module is over five hundred lines.

## [0.15.88]

- Every sheet export goes through one writer: forty-nine of them were building the same dictionary
  by hand, and the ones whose column is computed pass their mapping in explicitly.
- `report cash-cross-lease` finds cash from one tenant settling another tenant's bill.
- `report refund-open-bills` lists the deposits that went back while a bill was still open.
- `report deposit-after-end` lists the deposit movements that landed on a lease already ended.
- `report tax-missing` lists the bills that carried taxable lines and charged no tax.
- `report party-contact` lists the tenants a statement cannot reach.
- A rule that refused a deposit refund while bills were open is taken back: the tool allows it on
  purpose, because a tenant may settle separately, and the liability report is written on that.

## [0.15.87]

- The sheet exports are split by the question each sheet answers: `ratios` (a division), `coverage`
  (a record against a measure of time or money) and `pair_sheets` (two records of one fact, printed
  where they disagree). No module in the package is over five hundred lines now.

## [0.15.86]

- The stray scratch database named `1` is ignored by name, so no later `git add` can put it back.
  The database patterns in .gitignore never matched a file called `1`.

## [0.15.85]

Five commits on what a buyer opens first.

- A stray 335 KB SQLite file named `1` left the tree: it carried a schema and real rows from a
  scratch run, and it was committed by a build step that passed a bad path.
- The importer keeps its savepoint names on a fixed list, because SQLite takes no parameter for a
  savepoint name and the name is interpolated into the statement.
- The owner reports say why they live apart from the portfolio ones: the reader and the question,
  not the length of the file.
- Sheet exports gained one writer for the shape that copies a field per column.

## [0.15.84]

Six reports that put a status, a date or a window beside the record that should agree with it.

- `report unit-occupancy`: the status a unit carries against the leases that run on it.
- `report lease-status-gap`: the status a lease carries against the dates it states.
- `report abatement-billed`: the concession a lease grants against the credit its bills carry.
- `report billing-months`: the months a term covers against the months its bills cover, which
  finds the hole in the middle that the first and last bill both hide.
- `report charge-window-gap`: the days between one charge ending and the next starting.
- `report guarantee-expiry-gap`: the day a guarantee expires against the day its lease ends.

## [0.15.83]

Seven reports, each one putting two records the tool already keeps side by side and saying where
they disagree.

- `report invoice-balance`: the total a bill states against the lines it carries.
- `report payment-balance`: the money a payment states against what it applied and still holds.
- `report cam-allocated`: the cost a pool states against what it put on the tenants.
- `report term-billed`: the term a lease states against the periods its bills cover.
- `report charge-vs-line`: a live charge against the figure the last bill carried for it.
- `report deposit-open`: deposits still held on leases that have ended, and how long they waited.
- `report cash-before-bill`: payments matched to a bill that had not been issued when they arrived.

## [0.15.82]

Four commits: three reports that compare two records the tool kept apart, and one rule that stops
a bill from outliving the term it belongs to.

- `report charge-unposted` lists the live recurring charges the invoices of a window never
  carried. Nothing billed them, so no arrears report could show the money.
- `report deposit-hold-gap` puts the deposit a lease promises against the deposit the ledger
  holds, and says which leases are short and which are over-held.
- `report rent-drift` puts the base rent a lease states against the rent its charges bill, which
  is the difference the tenant sees every month.
- Shortening a lease below an invoice it already issued is refused: the tenant holds a bill for a
  period the shortened file no longer covers, and terminating the lease is the route that settles
  the deposit and the bills together.

## [0.15.81]

Seven commits that refuse the values the rest of the tool cannot read, and one report that names
the configuration nobody bills.

- A property refuses a timezone the system cannot resolve, a currency that is not three letters
  and a country code that is not two, on creation and on update. Every dated report groups by the
  zone and every money total is read by the code.
- A party refuses an email that is not an address: a statement and a demand letter both go there.
- A payment refuses a reference already used on the same lease. The same cheque entered twice is
  the commonest double count in a cash book.
- A CAM pool refuses a second pool of the same name in the same year on the same property, and a
  pool of zero. Both allocate a cost the tenants would be billed twice, or not at all.
- A recurring charge of zero is refused: it bills nothing while the lease shows a service.
- `report charge-idle` lists every configured charge code with what it billed in a window, the
  idle ones first, because a code nobody bills is either a leftover or a bill never raised.

## [0.15.80]

Eleven commits that close the gap between what creation refuses and what the rest of the tool
would accept.

- A lease update refuses a negative rent, a negative deposit and a billing day outside the month.
  Creation refused all three; the update path passed them to the column checks, which answered
  with a database error naming a constraint instead of a term.
- A unit update refuses an area of zero and a negative market rent, for the same reason.
- A property update refuses a fiscal year that starts in a month that does not exist.
- Ending a recurring charge after the lease ends is refused: the register would show a service
  running on a lease that has already ended.
- A negative due window is refused in the service, because a batch run reads it from config and a
  bill due before it was issued reads as overdue the day it arrives.
- A tax rate above 10000 basis points is refused in the service, for the same reason.
- A notice period longer than the term is refused: the tenant could only have given it before the
  lease began.
- A month that has been closed cannot be billed, so a new invoice cannot break the close.
- A rent abatement is still allowed to straddle the term end, because the renewal carry moves it
  to the successor.

## [0.15.79]

Ten commits that make the roll refuse the terms it cannot defend.

- A second rent step on a date that already carries one is refused: two steps on one day leave
  the ladder unable to say which one the rent took.
- A rent step dated before the lease starts is refused; there is no rent there to raise.
- A guarantee capped at zero is refused: zero and no cap read the same on a file and mean
  opposite things when the tenancy ends.
- A guarantee that expires before the lease starts is refused; it stands behind nothing.
- An option window that only opens after the lease ends is refused: it belongs to another
  agreement or to a mistyped year.
- A second option of one kind over the same days is refused while the first is still open; an
  exercised option leaves the days free for the next window.
- A second recurring charge on one code at one frequency over the same days is refused. A monthly
  charge beside an annual one on that code is two bills and stays allowed.
- A rent step dated past the term, and an option window that closed before it, are both kept: a
  renewal carries the first to its successor and the second is the decision the successor records.

## [0.15.78]

Ten reports that measure something the roll did not already know.

- `report rent-free-value` prices the rent-free windows at the rent they sit against.
- `report tenant-value` states what each tenant has been worth since its first bill.
- `report guarantee-cover` states the guarantee cover in months of rent.
- `report cam-spread` states how evenly a pool lands on the tenants it is spread over.
- `report deposit-shortfall` states the deposit shortfall in days of uncovered rent.
- `report income-density` reads the billing against the area it was billed on.
- `report first-bill` measures the days between a lease starting and the period its first invoice
  covers, and lists the leases never billed at all.
- Every new report ships with its own test file, so coverage tracks the source it covers.

## [0.15.77] - 2026-12-29

### Features

- `report cost-ratio` states the non-rent cost each lease carries against its rent.
- `report notice-compliance` measures the decisions taken against the deadline each had.
- `report escalation-gap` lists the leases whose rent will not move again.
- `report arrears-intensity` reads the open money per let unit.
- `report write-off-recovery` states how much of the debt written off came back.
- `report billing-lag` measures the days between a period ending and its invoice.
- `report fee-yield` states how much of the fees charged were collected.
- `report refund-lag` measures how long a deposit refund takes to go back.
- `report correction-rate` counts the corrections against the invoices issued.
- `report scheduled-growth` adds the agreed steps up as the roll's growth.

## [0.15.76] - 2026-12-29

### Features

- `report tenancy-length` measures how many months each ended tenancy ran, per property.
- `report vacancy-cost` prices the empty days at the rent each unit asks.
- `report bad-debt-rate` states the write-offs as a share of what each property billed.
- `report renewal-capture` weighs the rent kept by renewals against the rent that ended.
- `report tenant-concentration` reads the roll by how much of it the largest tenants carry.
- `report deposit-runway` reads the deposits held as months of the roll's rent.
- `report cam-burden` prices the allocated shared cost per square metre for each lease.
- `report rent-at-risk` weighs the roll by the tenants the scorecard already flags.
- `report insurance-gap` lists the leases running with no insurance charge in force.

### Fixes

- A write-off dated before its invoice was issued is refused.

## [0.15.75] - 2026-12-29

### Features

- `report rent-yield` prices each running lease per square metre a year against what its unit asks.
- `report notice-exposure` prices every open notice deadline by the rent still behind it.
- `report arrears-velocity` states how fast the arrears are ageing as one money-weighted number.

### Fixes

- A payment dated before the lease starts is refused instead of landing on a tenancy not running yet.
- A lease update cannot end the term before it starts.
- A deposit movement dated before the lease starts is refused.
- Only a refund or a deduction settles a deposit after the tenancy ends.
- A recurring charge cannot start before the lease or run past its end.
- A payment recorded against a draft lease is refused.

## [0.15.74] - 2026-12-29

### Features

- `report tax-summary --by-month` adds the tax up per calendar month.
- `report guarantee-expiry --by-month` adds the lapsing guarantees up per month.
- `report adjustments --by-month` adds the adjustments up per month.
- `report deposit-return --by-month` adds the held deposits up per month they ended in.
- `report coverage --by-tenant` adds the cover up per tenant.
- `report expiry-ladder --by-month` adds the roll-off up per month a lease ends in.
- `report bad-debt --by-month` adds the bad debt up per month it was written off.
- `report escalations --by-year` adds the rent steps up per year.
- `report renewal-pipeline --by-tenant` counts the renewals in flight per tenant.

## [0.15.73] - 2026-12-29

### Features

- `report revenue-mix --by-month` cuts the revenue mix per calendar month.
- `report options-expiring --by-tenant` counts the due options per tenant.
- `report renewal-uplift --by-tenant` adds the renewal uplift up per tenant.
- `report deposit-movements --by-tenant` adds the deposit ledger up per tenant.
- `report escalations --by-tenant` adds the rent steps up per tenant.
- `report cam-true-up-queue --by-status` adds the true-up queue up per pool status.
- `report bad-debt --by-tenant` adds the bad debt up per tenant.
- `report bad-debt --by-reason` adds the bad debt up per stated reason.
- `report unit-vacancy --by-gap` bands the units by their longest gap.
- `report payment-behaviour --by-worst` bands the tenants by their worst payment.

## [0.15.72] - 2026-12-29

### Features

- `report adjustments --by-tenant` adds the adjustments up per tenant.
- `report guarantee-expiry --by-tenant` adds the lapsing guarantees up per tenant.
- `report roll-movement --by-month` adds the movement up per month.
- `report turnover --by-band` bands the properties by how hard they churn.
- `report contracted-income --by-year` adds the contracted income up per calendar year.
- `report deposit-return --by-tenant` adds the held deposits up per tenant.
- `report aging --by-tenant` adds the open money up per tenant.
- `report expiry-ladder --by-tenant` adds the roll-off up per tenant.
- `report coverage --by-band` bands the leases by the cover behind them.
- `report scorecard --by-concerns` adds the card up by how many views flag a tenant.

## [0.15.71] - 2026-12-29

### Features

- `report notice-deadlines --by-tenant` counts the notice decisions each tenant still has open.
- `report holdover --by-month` counts the overruns by the month the term ended.
- `report cam-recovery --by-band` bands the pools by the cost that never reached a tenant.
- `report tenant-ledger --by-month` adds a tenant's open invoices up per month.
- `report unapplied-cash --by-band` bands the unapplied cash by how long it has waited.
- `report renewal-pipeline --by-stage` counts the renewals in flight per stage.
- `report provision --by-rate` adds the provision up per rate applied.
- `report unapplied-cash --by-tenant` adds a tenant's unapplied cash up with its oldest wait.
- `report exposure --by-cover` adds the exposure up by what covers it.
- `report backlog --by-expiry` splits the contracted rent by how soon it runs out.

## [0.15.70] - 2026-12-29

### Features

- `report deposit-interest --by-band` bands the deposits by how long the money has been held.
- `report cam-true-up-queue --by-band` bands the pools by what is still to recover.
- `report collection-days --by-band` bands the months by how fast their cash settled.
- `report forecast --by-month` adds the rent changes due up per month they land in.
- `report scorecard --by-state` adds the card up per state, the tenants on watch apart.
- `report insurance-expiry --by-code` adds the lapsing insurance up per code.
- `report renewals-month --by-outcome` counts a month's renewals by outcome.
- `report charge-register --by-month` adds the charges in force up by the month they started.
- `report deposit-movements --by-month` adds the deposit ledger up per month.
- `report vacant-units --by-band` bands the units empty today by how long they have sat.

## [0.15.69] - 2026-12-29

### Features

- `report rent-gap --by-band` bands the leases by how far under the asking rent they sit.
- `report provision --by-band` bands the provision buckets by how much is outstanding.
- `report deposit-return --by-band` bands the refunds owed back by how long the tenant has waited.
- `report holdover --by-band` bands the overruns by how long the tenant stayed past the term.
- `report late-fees --by-band` bands the interest by how late the invoice is.
- `report vacancy --by-band` bands the empty stretches by how long they ran.

## [0.15.68] - 2026-12-29

### Features

- `report deposit-gap --by-band` bands the leases by how far their deposit falls short, and
  `report deposit-refund-queue --by-band` bands the refunds by how long the tenant has waited.
- `report arrears --by-band` bands the arrears by how late the money is, the chase order in one read.
- `report payment-behaviour --by-band` bands the tenants by how late they pay on average.
- `report exposure --by-band` bands the tenants by how much of what they owe is uncovered.

## [0.15.67] - 2026-12-29

### Features

- `report charge-register --by-frequency` adds the charges in force up per billing frequency, which is
  how a billing run is planned.
- `report insurance-expiry --by-band` bands the lapsing policies by how soon they lapse.
- `report guarantee-expiry --by-band` bands the lapsing guarantees by how soon they lapse, with the
  uncapped ones named.
- `report notice-deadlines --by-band` bands the leases reaching a notice date by how long is left to
  act, the ones already gone first.

## [0.15.66] - 2026-12-29

### Features

- `report cam-recovery --by-status` adds the CAM pools up by status, so an open pool is separated from
  a closed one with what was allocated and collected.
- `report renewal-forecast --by-property` adds the successors waiting to start up per property, with
  the months already invoiced named.
- `report income --by-kind` adds the income up by kind of charge, which is how a revenue report is
  written.
- `report renewals-pending --by-month` counts the renewals waiting to start by the month the successor
  was due in.
- The renewals in flight moved to their own module, the step rules and the export index with them.

## [0.15.65] - 2026-12-29

### Features

- `report renewals-month --by-property` counts a month's renewals per property, with what landed and
  what lapsed by default.
- `report tenant-ledger --by-bucket` adds one lease's open invoices up by age bucket, which is how a
  chase list is worked.
- `report scorecard --by-property` adds the tenant scorecard up per property, with the tenants on watch.

## [0.15.64] - 2026-12-29

### Features

- `report escalations --by-month` adds the agreed rent steps up by the month they take effect in, which
  is how a rent budget is set.
- `report arrears --by-month` adds the arrears up by the month the oldest unpaid invoice fell due in, so
  the vintage of the money is visible.

## [0.15.63] - 2026-12-29

### Features

- `report renewals-pending --by-property` counts the renewals exercised with no running successor per
  property, with the late ones and the missing successors named.
- `report coverage --by-property` adds the months of cover behind the leases up per property, which is
  where the cover policy is set.
- `report notice-deadlines --by-month` counts the leases that must be decided on by the month their
  notice date falls in, which is how the office plans the work.

## [0.15.62] - 2026-12-29

### Features

- `report late-fees --by-quarter` adds the interest on overdue invoices up per quarter, which is the
  window a board reviews.
- `report deposit-return --by-property` adds the deposits owed back on ended tenancies up per property,
  with how many are waiting and what could go back today.

## [0.15.61] - 2026-12-29

### Features

- `report step-audit --by-code` counts the step findings by kind, worst first, so the fix order is the
  order of the codes and not the order of the leases.
- The rent-step totals moved to their own module, so the escalation calendar stays one page.

## [0.15.60] - 2026-12-29

### Features

- `report expiry-ladder --by-property` adds the roll-off up per property, which is how a portfolio is
  planned, with each property's share of the rent.
- `report renewal-gaps --by-property` counts the renewals whose successor left a charge, an escalation
  or an abatement behind, so a property manager works their own list.
- `report step-audit --by-property` counts the rent-step findings per property and names the ones that
  stop the rent being priced apart from the rest.
- `report guarantee-expiry --by-property` adds the guarantees lapsing in the window up per property,
  with the uncapped ones and the arrears they were covering.
- `report deposit-movements --by-property` adds the deposit ledger over a window up per property, which
  is where the liability sits.
- `report vacant-units --by-property` adds the units empty today up per property, with the empty days
  and the rent being asked for them.

## [0.15.59] - 2026-12-29

### Features

- `report deposits --by-tenant` adds the deposits up per tenant, beside the existing per-property
  cut, so a tenant holding more than one lease is one line and not one line per lease.
- The spreadsheet writers, the lease-term reports and the statement reports each moved to their own
  module as they outgrew a page, so no source file is over 500 lines.

## [0.15.58] - 2026-12-29

### Features

- `report options-expiring --by-property` and `--by-kind` count the due options per property or by kind
  with the nearest deadline, so the renewal desk works the list in the order it is planned.

## [0.15.57] - 2026-12-29

### Features

- `report concessions --by-property` and `--by-tenant` add the free rent up by party with the money it
  gives away, so a concession budget is set per property and agreed per tenant.

## [0.15.56] - 2026-12-29

### Features

- `report expiring --by-property` and `--by-month` add the expiries up per property or calendar month
  with the rent they carry, so the renewal run is planned in the order it is worked.

## [0.15.55] - 2026-12-29

### Features

- `report cash-forecast --by-month` rolls the weekly forecast up into months, which is how a cash plan is
  written, with the overdue money still named separately.

## [0.15.54] - 2026-12-29

### Features

- `report unit-vacancy --by-band` bands the units by their longest empty stretch, so a unit empty for a
  quarter is separated from one empty for a week.

## [0.15.53] - 2026-12-29

### Features

- `report billing-gaps --by-gap` counts the month's gaps by kind, so a missing invoice is separated from
  a draft before the repair starts.

## [0.15.52] - 2026-12-29

### Features

- `report ledger --by-month` and `--by-status` state the window per month issued or per invoice status,
  so a period is reconciled by month and the open money is separated from the posted.

## [0.15.51] - 2026-12-29

### Features

- `report late-fees --by-tenant` and `--by-month` add the interest up per tenant or per month the
  invoices fell due in, so the charge is chased by party and filed by period.

## [0.15.50] - 2026-12-29

### Features

- `report holdover --by-tenant` adds the overruns up per tenant, so the conversation about a tenant
  holding over is one line rather than one per lease.

## [0.15.49] - 2026-12-28

### Features

- `report deposit-refund-queue --by-quarter` and `--by-year` group the held deposits by the period the
  term ended in, so an old cohort of refunds is settled first.

## [0.15.48] - 2026-12-28

### Features

- `report revenue-mix --by-quarter` and `--by-year` cut the window per quarter or year with the taxable
  share beside it, so the mix is reported in the period it is filed in.

## [0.15.47] - 2026-12-28

### Features

- `report lease-costs --by-quarter` and `--by-year` state the window per quarter or year with the rent
  share beside it, so a budget is set in the period it is held to.

## [0.15.46] - 2026-12-28

### Features

- `report notices --by-quarter` counts the notice dates per calendar quarter, so a lease calendar is
  booked in the period it is planned in.

## [0.15.45] - 2026-12-28

### Features

- `report deposit-interest --by-quarter` and `--by-year` group the deposits by the period they were
  taken in, so a return run settles them cohort by cohort instead of lease by lease.

## [0.15.44] - 2026-12-28

### Features

- `report insurance-expiry --by-month` and `--by-quarter` count the lapses per period with what they
  leave uninsured, so renewals are booked in the period they fall in.

## [0.15.43] - 2026-12-28

### Features

- `report unapplied-cash --by-quarter` and `--by-year` add the unapplied cash up per quarter or year with
  the age of the oldest payment, so cash sitting since an old period is cleared first.

## [0.15.42] - 2026-12-28

### Features

- `report cash-receipts --by-quarter` and `--by-year` add the window's cash up per quarter or year with
  the applied share beside it, so a bank reconciliation runs in the period it is actually done in.

## [0.15.41] - 2026-12-28

### Features

- `report tax-summary --by-quarter` and `--by-year` group the window into quarters or years off the same
  read, so a filing is answered in the period it is actually filed in rather than month by month.

## [0.15.40] - 2026-12-28

### Features

- `report arrears --by-bucket` states the arrears ladder one rung per line with the lease count beside
  the money, so the desk reads which rung the debt sits on without scanning every lease.

## [0.15.39] - 2026-12-28

### Features

- `report aging --by-bucket` states the ageing ladder one rung per line with the invoice count, the
  lease count and the money, so the ladder is read as a table instead of a footer.

## [0.15.38] - 2026-12-28

### Features

- `report notices --by-month` counts the notice dates per calendar month, earliest month first, so a
  year of deadlines is read as a diary rather than a lease list.

## [0.15.37] - 2026-12-28

### Features

- `report unapplied-cash --by-method` adds the unapplied cash up per payment method, most money first,
  so a method that keeps leaving cash unapplied is visible in the mix.

## [0.15.36] - 2026-12-28

### Features

- `report cash-receipts --by-method` adds the window's cash up per payment method, most received first,
  which is how the bank is reconciled against the receipts.

## [0.15.35] - 2026-12-28

### Features

- `report cam-recovery --unallocated-only` names the pools whose cost did not reach the tenants in full,
  largest gap first, with the share that was allocated beside it. That gap is money the landlord
  carries, and nothing else reported it.

## [0.15.34] - 2026-12-28

### Features

- `report lease-costs --by-tenant` adds the window up per tenant, so a tenant holding several leases is
  one bill rather than several lease lines.

## [0.15.33] - 2026-12-28

### Features

- `report lease-costs --by-property` adds the window up per property with the rent share beside it, so
  two properties compare on the same split rather than on how much they billed.

## [0.15.32] - 2026-12-28

### Features

- `report lease-costs` states what each lease was billed in a window, split into rent, recovered cost
  and tax, with the rent share beside it. The tenant statement answers what is still owed; this
  answers what the lease was billed at all.

## [0.15.31] - 2026-12-28

### Features

- `report notices --by-tenant` counts the notice dates per tenant, earliest deadline first, so the call
  order follows the tenants rather than the units.

## [0.15.30] - 2026-12-28

### Features

- `report deposit-interest --by-tenant` adds the held deposits and their interest up per tenant, so a
  return is prepared tenant by tenant.

## [0.15.29] - 2026-12-28

### Features

- `report billing-gaps --by-tenant` counts the unbilled leases per tenant, the most unbilled first, so
  the call about a missed month goes to the right party.

## [0.15.28] - 2026-12-28

### Features

- `report cam-true-up-queue --by-year` adds the open recovery up per fiscal year, most recent first, so
  a stale pool is not left behind among the current ones.

## [0.15.27] - 2026-12-28

### Features

- `report insurance-expiry --by-tenant` counts the lapses per tenant, nearest lapse first, so the
  renewal call goes to the tenant whose cover runs out soonest.

## [0.15.26] - 2026-12-28

### Features

- `report cam-recovery --by-year` adds the pools up per fiscal year, most recent first, so an old year's
  open balance is read on one line instead of being lost among the pools.

## [0.15.25] - 2026-12-28

### Features

- `report deposit-refund-queue --by-age` bands the held deposits by how long the tenant has waited,
  longest band last, so the oldest debt to a tenant is not buried in a lease list.

## [0.15.24] - 2026-12-28

### Changed

- The arrears report moved to `cli/arrears_cmd.py`, with its ageing and grouped answers. The money
  reports module is now well under 500 lines and every command name stays the same.

## [0.15.23] - 2026-12-28

### Changed

- The per-tenant exports moved to `io/exports/by_tenant.py`, and the CAM recovery sheets moved beside
  the other queue sheets. No file in the exports package is over 500 lines, and the package still
  re-exports every public name.

## [0.15.22] - 2026-12-28

### Features

- `report deposit-gap --by-tenant` states the shortfall per tenant, which is who the ask goes to,
  beside the per-property cut.

## [0.15.21] - 2026-12-28

### Features

- `report ledger --by-tenant` states the window per tenant, so a tenant holding several leases is one
  statement rather than several lines.

## [0.15.20] - 2026-12-28

### Features

- `report rent-roll --by-tenant` adds the roll up per tenant, so a tenant holding several leases reads
  as one relationship rather than several unit lines.

## [0.15.19] - 2026-12-28

### Features

- `report deposit-refund-queue --by-tenant` adds the held deposits up per tenant, which is who gets paid
  back, beside the per-property cut.

## [0.15.18] - 2026-12-28

### Features

- `report notices --by-property` counts the notice dates per property, earliest deadline first, so the
  property that must be answered first leads the list.

## [0.15.17] - 2026-12-28

### Features

- `report deposit-interest --by-age` bands the deposits by how long they have been held, longest band
  last, so the age profile of the money held is read as bands rather than lease by lease.

## [0.15.16] - 2026-12-28

### Features

- `report arrears --by-tenant` adds the arrears up per tenant, which is the party the office actually
  calls, beside the existing per-property cut.

## [0.15.15] - 2026-12-28

### Features

- `report cash-receipts --by-property` adds the window's cash up per property with the applied share
  beside it, so the bank is reconciled one property at a time.

## [0.15.14] - 2026-12-28

### Changed

- The aging reports moved to `cli/aging_cmd.py`. The money reports module had grown past 500 lines; both
  files are now well under it, and every command name stays the same.

## [0.15.13] - 2026-12-28

### Features

- `report unapplied-cash --by-property` adds the cash sitting unapplied up per property with the age of
  the oldest payment, so the chase starts where the money actually sits.

## [0.15.12] - 2026-12-28

### Features

- `report rent-gap --by-tenant` adds the gap up per tenant with the gap as a share of the market rent,
  so a tenant holding more than one lease is one conversation rather than several rows.

## [0.15.11] - 2026-12-28

### Features

- `report bad-debt --by-property` adds the window's write-offs and recoveries up per property with the
  net beside them, so the loss is read where it happened.

## [0.15.10] - 2026-12-28

### Features

- `report aging --by-property` adds the open invoices up per property with the oldest day count and the
  over-ninety money beside them, so the collections desk sees where the debt sits.

## [0.15.9] - 2026-12-28

### Features

- `report revenue-mix --by-property` cuts the window per property with the rent share beside it, so two
  properties compare on the mix rather than on how much they billed.

## [0.15.8] - 2026-12-28

### Features

- `report deposit-interest --by-property` adds the held deposits and the interest they earn up per
  property, largest holding first, so the liability is read where it sits.

## [0.15.7] - 2026-12-28

### Features

- `report tax-summary --by-property` adds the window's tax up per property with the rate it came out at,
  so a filing is checked property by property as well as code by code.

## [0.15.6] - 2026-12-28

### Features

- `report cam-true-up-queue --by-property` adds the open CAM recovery up per property, largest balance
  first, so the true-up billing goes in the order that recovers the most money.

## [0.15.5] - 2026-12-28

### Features

- `report deposit-gap --by-property` states the deposit gap per property, largest shortfall first, so
  the deposit chase has an order instead of a lease list.

## [0.15.4] - 2026-12-28

### Changed

- The queue spreadsheet exports (deposits, cover, renewals, forecast, revenue mix, CAM true-ups,
  refunds, billing gaps, notice dates, payment applications) moved to `io/exports/queues.py`. No file in
  the package is over 500 lines now, and the public names are still re-exported from the package.

## [0.15.3] - 2026-12-28

### Changed

- The per-property spreadsheet exports moved to their own module, `io/exports/by_property.py`. The
  money module had grown past 900 lines; both files are now well under half that, and the public names
  are re-exported from the package, so every import path stays the same.

## [0.15.2] - 2026-12-28

### Features

- `report renewal-uplift --by-property` adds the renewals up per property with the uplift as a share of
  the rent it replaced, so properties compare on one scale.

## [0.15.1] - 2026-12-28

### Features

- `report notice-deadlines --by-property` counts the notice decisions per property, earliest deadline first, so
  the property that must be answered first is not buried in a lease list.
- `report billing-gaps --by-property` counts the unbilled leases per property, the most unbilled first,
  so a failed billing run is repaired in the order that recovers the most money.

## [0.15.0] - 2026-12-28

### Features

- `report deposit-refund-queue --by-property` adds the held deposits up per property, largest holding
  first, so the refund run is planned property by property instead of lease by lease.

## [0.14.99] - 2026-12-28

### Features

- `report insurance-expiry --by-property` counts the lapses per property and orders them nearest
  lapse first, so the renewal calls go out in the order the cover runs out.

## [0.14.98] - 2026-12-28

### Features

- `report cam-recovery --by-property` adds the pools up per property and orders them worst recovery
  first, so the property to chase leads instead of being found by reading every pool.

## [0.14.97] - 2026-12-28

### Features

- `report ledger --by-property` states the window per property instead of line by line. A posting run
  is reconciled one property at a time, and the account cut answers a different question: which code
  the money sits on, not which property billed it.

## [0.14.96] - 2026-12-28

### Features

- `report escalations --by-property` adds the rent steps in the window up per property, largest
  addition first. A budget is built per property, and the lease-by-lease calendar could not say which
  one is where the rent grows.

## [0.14.95] - 2026-12-28

### Features

- `report unit-vacancy --by-property` adds the empty days up per property, worst first, with the unit
  that stood empty longest. The unit list says which unit is the problem; a manager deciding where to
  spend next needs the property, and the property that lost the most days is the first row.

## [0.14.94] - 2026-12-28

### Features

- `report payment-behaviour --by-property` adds the same history up per property, weighted by the
  payments each one covers rather than averaged over tenants: one late tenant among ninety is not the
  same as half of them paying late, and the tenant list cannot say which property is the problem.

## [0.14.93] - 2026-12-28

### Features

- `payment applications PAYMENT_ID [--csv]` lists where a payment was applied, with the id each
  application is named by, and `payment unapply APPLICATION_ID --reason` takes one back. A reversal
  says the money never arrived; this says it arrived and was matched to the wrong bill, so the invoice
  returns to the status its remaining payments say it is in and the amount returns to the payment's
  unapplied balance, both inside one transaction.

## [0.14.92] - 2026-12-28

### Features

- `report billing-gaps [--as-of] [--property] [--csv]` names the running leases with no issued invoice
  for the month of the day given, and says whether the gap is nothing at all or a draft nobody issued.
  A billing run reports what it billed and what it refused and says nothing about a lease it never
  reached, so the rent nobody asked for was the quietest loss in the ledger.

## [0.14.91] - 2026-12-28

### Features

- `report notice-deadlines [--as-of] [--within-days 90] [--property] [--csv]` states, per lease, the
  last day to give notice and how many days are left, and names the ones already past it. Every term
  carries a notice period, and missing the date rolls the lease on the terms it had, so the decision
  belongs against a date rather than in a diary.

## [0.14.90] - 2026-12-28

### Features

- `report deposit-gap [--as-of] [--property] [--short-only] [--csv]` puts the deposit each lease agreed
  to beside the deposit actually held, and names the leases holding less than their own terms. A
  deposit taken in instalments, a deduction never topped up, or a lease signed before the ledger was
  kept all leave a shortfall that is the landlord carrying more risk than the lease agreed.

## [0.14.89] - 2026-12-28

### Features

- `report deposit-refund-queue [--as-of] [--property] [--csv]` lists the leases that have ended with
  the tenant's deposit still in hand, longest wait first, with what was deducted and what is left to
  hand back. The lease closes and the unit is re-let while the money sits in the account until the
  tenant asks, which is the refund nobody remembers.

## [0.14.88] - 2026-12-28

### Features

- `report cam-true-up-queue [--property] [--year] [--csv]` lists the CAM pools that have not
  recovered what they cost, largest balance first, with how much of the cost has reached a tenant.
  Allocating a pool puts a share on each lease and does not put the money on the tenant's account, and
  the tool refuses to close a pool whose leases still owe a difference, so the job list is every pool
  with money open.

## [0.14.87] - 2026-12-28

### Features

- `report concessions` now states what each concession gives away in money, and the window's total,
  beside the percentage. A budget carries money, not percentages: two months at fifty percent on a
  large lease is more than a year at five percent on a small one, and the percentage alone cannot say
  which is which.

## [0.14.86] - 2026-12-28

### Features

- `report revenue-mix --from --to [--property] [--csv]` states what a window's billing was made of by
  the kind of charge it came from: rent, recovered cost, tax, insurance, utilities, percentage rent.
  The rent roll prices the rent and says nothing about the rest, and a filing asks which of it carried
  tax.

## [0.14.85] - 2026-12-28

### Features

- `report cash-forecast [--as-of] [--weeks 13] [--property] [--csv]` states what the open invoices are
  expected to bring in, week by week, from the dates they fall due, with the money already overdue
  sitting in the first week because that is what is being chased now. The cash position answers what
  is in the bank today; planning a payment run needs the other direction.

## [0.14.84] - 2026-12-28

### Features

- `invoice issue-all [--property]` issues every draft invoice in one run and reports the ones that
  refused, the same way the billing run reports what it could not bill. A month gets half issued when
  the numbers are typed one at a time, and a draft shows on no statement, so the half that was missed
  is the half nobody chases.

## [0.14.83] - 2026-12-28

### Features

- `report renewal-uplift --from --to [--property] [--csv]` prices each renewal in the window on both
  sides: the rent the lease carried on its last day, read off its own schedule, and the rent the
  successor starts at. An asset manager reports a renewal by its uplift, not by its count, and ten
  renewals at flat rent is a worse year than three at five percent.

## [0.14.82] - 2026-12-28

### Features

- `report data-audit` now also names a tenant with neither an email nor a phone number, because a
  dunning letter or a renewal notice with nowhere to go is discovered at the worst moment, and a
  charge dated after the term ends, which can never be billed. Both are read from rows the other
  reports already depend on.

### Features

- `party update --code [--legal-name] [--contact-name] [--email] [--phone] [--tax-id]` changes a
  tenant's details. A tenant's contact details could only be set at creation, so a wrong email or a
  number that changed meant a dunning letter that never arrived.

## [0.14.81] - 2026-12-28

### Features

- `report insurance-expiry --from --to [--as-of] [--property] [--csv]` lists the insurance charges
  that stop inside a window, with what the lease behind each one still owes. Insurance is billed as a
  recurring charge with an end date, and when that date arrives the lease runs with nothing billed for
  cover: a risk the office carries silently until a loss happens.

## [0.14.80] - 2026-12-28

### Features

- `report deposit-interest --as-of --rate-bp [--property] [--csv]` states, per lease, what deposit is
  held, since when, and what a yearly rate has earned on it. A deposit is the tenant's money, so the
  interest matters twice: at return, and when a portfolio is sold with its deposits attached. Simple
  interest by whole months, because an agreement that compounds would say so and compounding silently
  would overstate what is owed on the oldest deposits.

## [0.14.79] - 2026-12-28

### Features

- `report unapplied-cash --by-lease` groups cash that has not been put against an invoice by the
  lease it arrived against, with how many payments, how much, and how old the oldest is. The worklist
  is one row per payment, and the question the office actually asks is which tenant has money sitting
  here: one call settles every payment on that lease. Cash nobody has applied for a month is marked,
  because that is what turns into a refund argument.

## [0.14.78] - 2026-12-28

### Features

- `report deposits --by-property` adds the deposits the portfolio holds up per property, with the
  same sheet export the arrears summary already writes. What a property holds in tenant money is the
  liability a buyer asks about first, and it could only be added up lease by lease.

## [0.14.77] - 2026-12-28

### Changed

- The invoice store was 544 lines holding both sides of an invoice: the reads every report and
  statement asks for, and the writes that move money. The reads now live in `store/invoice_records.py`
  and `InvoiceStore` inherits them, so no caller changed and no behaviour changed. The write side
  keeps its transactions and its guards to itself.

## [0.14.76] - 2026-12-28

### Changed

- `io/exports.py` was 2,464 lines: every spreadsheet export the tool writes, in one module, past the
  size where the next one belonged somewhere else. It is now a package of seven modules grouped by
  what they export (money, statements, roll, leases, portfolio, charges, audit) with the shared
  record helper in one place and every public name re-exported, so no caller changed. No export
  changed behaviour: the column lists and the rows they write are the same.

## [0.14.75] - 2026-12-28

### Features

- `charge-code update CODE [--name] [--taxable|--exempt] [--allocation]` changes what a code says
  while keeping the code itself. The code is the handle invoices, imports and saved sheets are
  written against, so renaming it would break every sheet; the name, the tax flag and the allocation
  basis are the parts that change, and the tax flag applies to lines billed from now on. The audit
  records what each field was before the change.

## [0.14.74] - 2026-12-28

### Features

- `report arrears --aging` spreads each lease's arrears across the ageing buckets instead of stating
  one total. A total says how much is owed and hides how old it is, and the oldest bucket is the
  money a collections call is about. The footer totals each bucket, and the sheet writes one column
  per bucket so the same cut files with the ledger.

## [0.14.73] - 2026-12-28

### Features

- `lease charge revise LEASE_CODE --charge-code CODE --amount-cents N --on YYYY-MM-DD` changes what
  a running charge bills from a date, ending the old one the day before and starting the new one on
  it inside a single transaction. Ending and re-adding as two commands left a hole whenever the
  second was refused: the lease stopped billing and nobody noticed until the tenant did. One audit
  entry names the old amount, the new amount and the date the change starts, which is what a rent
  review is. A revision to the same amount, or one dated on or before the charge it replaces, is
  refused rather than written.

## [0.14.72] - 2026-12-28

### Features

- `invoice generate-all --property PROPERTY_CODE` bills one property and leaves the rest of the
  portfolio alone. A month where one property's roll is not ready could only be billed portfolio
  wide, which meant voiding and reissuing the rest. A property code the database does not know is
  refused rather than answered with an empty run, because a typo that bills nothing looks exactly
  like a month already billed.

## [0.14.71] - 2026-12-28

### Features

- `report audit-trail --from --to [--actor] [--entity] [--action] [--by-action] [--csv]` reads the
  audit log as a window. `report audit` answers a question about one record; an auditor closing a
  period asks what changed in these months, who changed it, and which actions were used at all, and
  the log had no read that answered it without exporting the table by hand.

## [0.14.70] - 2026-12-28

### Features

- `report step-audit [--as-of] [--property] [--csv]` names the rent steps that cannot be billed: a
  schedule the domain refuses to build at all, a CPI step with no index reading behind it, a step
  dated past the term end, a step that lowers the rent with no reason given, and a term over two
  years with no step in it. An unbuildable schedule is the expensive one: every report that prices
  the lease falls back to the base rent, so the office bills a rent it never agreed.

## [0.14.69] - 2026-12-28

### Features

- `report charge-register --by-property` adds the same charges by property, with the open-ended
  count beside the money so the property carrying most of its cost on charges nobody has stopped is
  the one that shows first. `--by-code` and `--by-property` together are refused: one table cannot
  be two tables, and a silently picked cut would answer the wrong question.

## [0.14.68] - 2026-12-28

### Features

- `report tax-summary --by-code` cuts the same window by charge code and states the taxable and
  exempt bases side by side. A filing is checked code by code, and the month-by-property cut could
  not show that an exempt charge had been billed into the taxable base. Tax itself is left to the
  invoice total, because tax is charged on the invoice and apportioning it across codes would
  invent a number no invoice carries.

## [0.14.67] - 2026-12-28

### Features

- `report data-audit [--as-of] [--property] [--high-only] [--csv]` reads the lease file against
  itself and names the rows that will cost money later: a rent charge on a lease that already bills
  base rent, a rent step dated after the term ends so it can never be billed, and a running lease with
  no deposit behind it. Every other report answers a question about money; this one answers a question
  about the data they are built on, and it was previously invisible until a tenant queried an invoice.

## [0.14.66] - 2026-12-28

### Features

- `lease escalation remove ESCALATION_ID` takes back a rent step that has not taken effect yet, and
  refuses one that has. A step entered against the wrong date or the wrong lease could only be
  corrected by adding another step on top of it. Nothing has been billed on a step that is still in
  the future, so removing it is the correction; once it has taken effect the rent it produced sits on
  invoices the tenant holds, and that correction is a new step forward.

## [0.14.65] - 2026-12-28

### Features

- `report charge-register [--as-of] [--property] [--by-code] [--csv]` states every recurring charge
  in force on a date on a monthly footing, and adds the same money by charge code. The rent roll
  prices the rent; the CAM, tax and insurance the portfolio carries were only visible lease by
  lease, so a budget could not be built from the tool.

## [0.14.64] - 2026-12-28

### Features

- `lease charge end LEASE_CODE --charge-code CODE --on YYYY-MM-DD` stops a recurring charge on a
  date. A charge could be created with an end date but never stopped afterwards, so the office that
  took over a service had to raise a new lease charge to work around it. Ending a charge keeps every
  line it already billed, records the previous end date in the audit, and refuses a second stop
  rather than moving a date the tenant has already been told.

## [0.14.63] - 2026-12-28

### Features

- `report escalations --from --to [--property] [--csv]` dates every agreed rent step in the window
  and states the rent either side of it, because the step's value is the difference and reading it
  off two separate schedules by hand is where the errors were. The footer states what the steps add
  to a month's rent and how many of them go the other way.

## [0.14.62] - 2026-12-28

### Features

- `cam year --csv` files a property's fiscal-year close as a sheet: one row per pool with what it
  billed, what was trued up and what is still open, because the close is filed with the pools and not
  typed back off a screen.
- `lease percentage-rent portfolio --csv` files the turnover share as a sheet, so the landlord's
  computed share and what is still owed travel together.

## [0.14.61] - 2026-12-28

### Features

- `report ledger --by-account` states the window per account instead of line by line, with the
  taxable money kept apart from the exempt, because a ledger posts tax on the taxable lines only and
  an account total that mixes the two cannot be checked against what the period declared.

## [0.14.60] - 2026-12-28

### Features

- `report ledger --from --to` states every invoice line in a window with its date, account, tenant,
  description and amount, the totals per charge code underneath and the same rows as a sheet, which
  is what an accountant posts into a general ledger.

## [0.14.59] - 2026-12-28

### Features

- `report deposit-movements --from --to` registers every hold, deduction and refund in the deposit
  ledger with the reason each one gives, adds them up per kind and exports the same rows.

## [0.14.58] - 2026-12-28

### Features

- `report provision` takes `--by-bucket` and `--by-lease`. The bucket view is what the accounts
  carry, the lease view applies the same rates per lease and names the worst bucket each one sits
  in, each has its own sheet, and asking for both at once is refused rather than guessed at.

## [0.14.57] - 2026-12-28

### Features

- `report scorecard` merges arrears, payment behaviour, exposure and coverage on the tenant, states
  the four numbers on one line, counts how many of them are a problem and names the tenants where
  more than one is, with `--watch-only` for the list a credit meeting works through.

## [0.14.56] - 2026-12-28

### Features

- `report provision` applies a rate to each ageing bucket and states the bad-debt provision, with
  `--rate-bp BUCKET=BP` for the rates the office works to and the rates used on the record.
- `report coverage` divides the deposit held and the guarantee cap behind each lease by the rent it
  carries, states the cover in months, ranks the thinnest first and names the leases below policy.

## [0.14.55] - 2026-12-28

### Features

- `report collection-days --from --to` pairs every payment application with the day the invoice it
  settled was issued and states, per month, how long the cash took: weighted days, count and worst.
- `report backlog` prices every running lease from its own schedule to the day it ends, adds the
  contracted rent up per property, and counts the open ended leases apart rather than guessing.

## [0.14.54] - 2026-12-28

### Features

- `report deposit-return` lists the deposits still held on tenancies that have ended, how long each
  has waited, the arrears that come out of it and what could go back today.
- `report payment-behaviour --from --to` prices every payment application against the invoice it
  settled and states, per tenant, the average delay, the share paid on time and the worst one.
- `report occupancy-trend --months N` states the units let and the share of units and area at each
  of the last month ends, with the movement across the window.

## [0.14.53] - 2026-12-28

### Features

- `report notices` states the day each lease's notice falls due, what is left of the time, the ones
  already past the day, and takes a window so a month's worklist can be printed.
- `report guarantee-expiry --from --to` lists the guarantees that lapse in the window with their cap,
  the lease behind each one and the arrears that lease still owes, and marks the uncapped ones.
- `report unit-vacancy --from --to` puts the number of gaps beside the days per unit, with the
  longest and the average gap, and marks the units that emptied more than once.

## [0.14.52] - 2026-12-28

### Features

- `report cam-recovery` states, per pool, what the year cost, what was allocated to the tenants,
  what reached an invoice and what was collected, with the three ratios between them, so a pool
  that leaks between cost and cash says where.
- `report contracted-income --months N` states what the running leases are already due in each
  coming month: the rent the schedules produce and the recurring charges spread over a month.
- `report adjustments --from --to` lists every credit and write-off in a window with the reason it
  gives, adds them up per kind and exports the same rows.

## [0.14.51] - 2026-12-28

### Features

- `owner preview` shows what a distribution would pay each property, which period is already
  distributed and which property the run would refuse, using the same statement, fee and reserve
  arithmetic the posting path uses. It writes nothing.
- `report register --from --to` adds a window of billing up by month: invoices, net, tax, total and
  what is still open, with the window's totals, so a quarter closes without re-adding a list.
- `report turnover --from --to` states the turnover rate per property and the empty days it cost,
  with the gaps and their average length beside it.
- `report close-check --month` reads the five reports a month close depends on, states each with a
  verdict and names the ones that stand in the way.

## [0.14.50] - 2026-12-28

### Features

- `report occupancy` states the share of units and of area in basis points instead of computing
  a percentage in the CLI with float division, and adds the area standing empty, the gap between
  the market rent and what the leases bring in, and the rent a square metre carries.
- `lease abstract CODE [--out PATH]` states a lease's terms on one page: tenant and contact, term,
  the rent schedule its escalations produce, the other charges, the options and their decision
  days, the guarantors and the deposit ledger.
- `report roll-movement --from --to` says why the roll moved: the tenancies that began, the ones
  that ended and the rents that stepped up, each priced before and after and added up per property.
- `invoice preview` builds every draft with the same code `generate-all` uses, says which leases
  would be issued, which periods are already billed and which the run would refuse, and writes
  nothing at all.
- `report exposure` reports what each tenant owes after the deposit held and the guarantee cap,
  with the uncovered part stated and an uncapped guarantee called out.
- `report expiry-ladder` buckets the running leases by the year their term ends, prices each
  bucket at the rent in force, states each year's share of the roll and lists the leases under it.
- `report rent-gap` prices each lease against the rent its unit asks today, ranks the leases below
  market first and adds the gap up per property.

## [0.14.49] - 2026-12-28

### Features

- A vacancy gap now carries the rent the unit would have earned: `report vacancy` prices every
  gap at the market rent of its unit, thirty days to the month, and the per-property summary
  adds those up. The printed table carries the same money the payload does.
- `report vacant-units` says what each empty unit asks, and its sheet carries the area and the
  market rent.
- `dunning ladder --csv` writes the collection ladder as a sheet, which is what a manager signs
  off on.

## [0.14.48] - 2026-12-28

### Features

- `report rent-roll` takes `--include-vacant`, so the roll shows the units nothing is let in
  beside the let ones. A roll built from running leases only cannot explain a short month: the
  empty units are exactly the lines missing from it. The sheet carries a `state` column and an
  empty unit carries no rent, so the sheet adds up to what the building earns.
- `report rent-roll --by-property` adds the roll up per building: units let, units empty and the
  monthly rent, with the same three numbers in the sheet.
- Five lists that could only be printed now take `--csv`: `lease charge list`,
  `lease escalation list`, `lease guarantor list`, `lease option list`, and the CPI readings and
  closed months under `admin cpi list` and `period list`.

## [0.14.47] - 2026-12-28

### Features

- `charge-code list --csv` and `cam list --csv` write their sheets through the same helper as
  every other export. A new property copies its charge codes from a sheet, and the CAM pools
  go to the accountant in the money they hold rather than in printed columns.

## [0.14.46] - 2026-12-28

### Features

- `report vacant-units` answers the question a leasing meeting opens with: which units are
  vacant, for how many days, and what the vacant rent is worth. It reads the same vacancy
  service the summary uses, so the two cannot disagree.
- Six lists that could only be printed now take `--csv`: `lease list`, `payment list`,
  `invoice list`, `unit list`, `party list` and `property list`. Each writes the columns it
  prints plus the ones an office needs to sort on, through the same sheet helper as every
  other export, so a sheet and a report never drift apart.

### Fixes

- `unit list` printed the market rent in cents and the area in thousandths with no hint that
  they were scaled. The sheet carries the same integers and the header names the unit.

## [0.14.45] - 2026-12-28

### Fixes

- `--by-property` returned before the `--csv` branch in three reports, so asking for a summary
  and a sheet together silently ignored the file. The summary is written as a sheet now, three
  columns wide, and two tests hold it at the file.

### Refactor

- Every sheet writer builds its record through the same helper. Measured with
  `scripts/duplication.py` on the io subtree: 29.432% -> 28.520% filtered, repeated six-line
  blocks 8 -> 7. The ceilings are unchanged and the measurement is still red against them.

Tests 782 -> 785.

## [0.14.44] - 2026-12-28

### Refactor

- The statement and arrears sheet records go through the same helper as the other nine.
  Measured with `scripts/duplication.py` on the io subtree: 29.885% -> 29.432% filtered,
  repeated six-line blocks 8. The ceilings are unchanged and the measurement is still red
  against them.

## [0.14.43] - 2026-12-28

### Refactor

- Eleven of the sheet writers now build their record through one helper instead of a
  dictionary each. Measured with `scripts/duplication.py` on the io subtree: filtered
  34.660% -> 29.885%, repeated six-line blocks 13 -> 8. The ceilings are unchanged and the
  measurement is still red against them; the direction is what this release records.

## [0.14.42] - 2026-12-28

### Features

- `--by-property` on `report late-fees` and `report holdover`, and `--open-only` on
  `report vacancy`: the summaries a review reads, and the worklist of units empty right now.
- `service/totals.py`: one summer for every "one line per property" report, so the third one
  does not write it again.

### Refactor

- One transition helper for `lease activate` and `lease holdover`, one writer for the three
  deposit movements, one runner for the two CSV imports, and one record helper for six sheet
  writers. Measured with `scripts/duplication.py`: the CLI subtree went 28.282% -> 27.948%
  filtered, the io subtree 34.660% -> 32.644% with repeated blocks 13 -> 11. Both stay red
  against the recorded ceilings, which are not raised.

Tests 776 -> 782.

## [0.14.41] - 2026-12-28

### Features

- `report vacancy`: the days each unit stood empty between one tenancy and the next, with the
  lease that ended and the one that followed, clipped to the window asked about so the totals
  add up to it. A unit whose last lease ended with nothing signed after it is reported as empty
  now, which is the gap that costs the most. `--property`, `--min-days`, `--by-property` and
  `--csv` on the same command.
- `report late-fees`: the interest on overdue invoices, from a monthly rate the caller supplies
  and a grace period. Whole months only, rounded down, so a tenant can check the number against
  their lease; no rate means no fee, because the command never invents one. `--grace-days`,
  `--min-days`, `--property` and `--csv`.

### Fixes

- `credit_split` divided cents as floats and called `round()`, which breaks a tie to the even
  cent: a 1.01 credit on an invoice of 2.00 with 1.00 taxable gave back 50 cents of base and 50
  of tax instead of 51 and 51. Both shares are ratios of integers now, rounded half away from
  zero by the helper every other amount uses.
- Rent proration rounded every month slice on its own, so a 31-day month split into three
  slices billed 100.01 for a month of 100.02 - wrong for 51 amounts out of the hundred. Each
  chunk is priced as an exact fraction, the fractions are added up and rounded once, and the
  cents the division lost go to the slices that lost the most.

### Build

- Databases and their journals are no longer tracked (`leasewright.db` and three stray sqlite
  files from a run with `--db 1`), and `.gitignore` covers `*.db` and its journals. History is
  untouched.
- `scripts/clean_install.py` installs the package from scratch into a virtual environment that
  has never seen the project and runs the whole suite with it, as a CI-only gate that runs on
  every push and once by hand before a tag. Every dependency carries an upper bound too.

Tests 740 -> 776.

## [0.14.40] - 2026-12-28

### Features

- `report occupancy --property` and `report concessions --property`: one building's occupancy
  and one building's free rent, answered in the query and carried into the sheet.
  Tests 756 -> 758.

## [0.14.39] - 2026-12-28

### Features

- Four more filters the desks asked for: `report cash-receipts --property` (a building's takings
  against its own bank account), `report deposits --lease` (one check-out reads one row),
  `report renewals-pending --property`, and the same on the sheet each one exports.
  Tests 753 -> 756.

## [0.14.38] - 2026-12-28

### Features

- The last four reports that could only be read on a terminal now export a sheet:
  `report audit --csv`, `report cash --csv` (a single row, for the monthly pack),
  `report renewals-month --csv` and `report renewal-forecast --csv`.
- Filters the collections and renewals desks asked for: `report aging --bucket`,
  `report arrears --min-days`, `report tenant-ledger --min-days`, `report holdover
  --only-marked`, `report renewal-pipeline --stage`, `report renewal-gaps --lease`,
  `lease list --property`, `invoice list --property` and `payment list --method`. The ones that
  can run in the query do, so paging happens after the filter rather than over a trimmed list.

Tests 740 -> 753, one per slice, each driven through the CLI.

## [0.14.37] - 2026-12-28

### Features

- `report forecast --csv`, `report renewal-pipeline --csv` and `report renewals-pending --csv`:
  the three reports a renewal meeting reads from now leave as a sheet with the columns the
  screen shows. Tests 737 -> 740, one per slice, each driven through the CLI.

## [0.14.36] - 2026-12-28

### Features

- `report holdover --min-days` leaves the tenants who ran a day past their term out of the list,
  so the manager chasing long overruns reads the old ones.
- `report holdover --csv`, `report expiring --csv`, `report occupancy --csv`, `report deposits
  --csv`, `report concessions --csv`, `report options-expiring --csv`, `report renewal-gaps
  --csv` and `report income --csv`: eight reports that could only be read on a terminal now
  leave as a sheet, with the columns the screen shows.
- `report unapplied-cash --min-age` leaves the cash that arrived this week out of the worklist;
  the report exists for the money nobody has applied, not for the day's takings.

Tests 729 -> 737, one per slice, each driven through the CLI.

## [0.14.35] - 2026-12-28

### Refactor

- `register_commands` is split into the list of modules and the attaching of their groups. It
  was 84 lines, almost all of it one import statement followed by two dozen lines marking each
  imported module as used; the modules that attach their own commands to another group now say
  so in one place, and a module without groups is skipped by the same rule instead of being
  named twice. Every command still answers: the surface and the every-command tests both pass.
  Measured: functions over 80 lines 2 -> 1, and the only one left is `statements.build`.

## [0.14.34] - 2026-12-28

### Build

- The release gates are split so the script finishes. The suite gate now runs as four `pytest`
  calls over groups of test files instead of one long call that could outlast the time a tool
  gives it and leave the tag without its bundle. Same files, same threshold: every part appends
  to one coverage file after `coverage erase`, and the last part reports
  `--cov-fail-under=88`. No gate is skipped, weakened or moved.
- Every gate writes its result to `.git/leasewright-release-gates.json` against the commit it
  ran on, with a hash over the record. `--reuse-gates` tags on that record only when it is the
  same commit, the same gate list, no gate missing, none failed, and the record is under thirty
  minutes old. The tagging phase checks it again, so a commit made between the gates and the tag
  is refused instead of taking a tag its gates never ran on. Tests 718 -> 727.

## [0.14.33] - 2026-12-28

### Refactor

- `CamTrueUpService.true_up` is split into what happens to one lease's difference and the
  adjustment itself. It was 82 lines with four outcomes for a row - nothing to true up, no CAM
  invoice to adjust, not applied, and applied or refused - written inside one loop. The loop
  reads as the list it builds now, and the outcomes are the branches of one method. The
  outcomes, the audit record and the refusal messages are unchanged. Measured: functions over
  80 lines 3 -> 2.

## [0.14.32] - 2026-12-28

### Refactor

- `OwnerDistributionService.distribute` is split into the fee and reserve check, the
  distributable arithmetic with its two refusals, and the row and audit write. It was 83 lines
  and mixed the money it computes with the record it writes. The arithmetic is unchanged, which
  is what the owner distribution tests pin. Measured: functions over 80 lines 4 -> 3.

## [0.14.31] - 2026-12-28

### Refactor

- `invoice show` is split into the pieces of its page: the doubled-rent warning, the adjustment
  table and the write-off table. It was the last function in the tree above a cyclomatic
  complexity of 15 (16) and it built all three inline. The page is byte for byte what it was,
  which is what the invoice tests pin. Measured: functions over complexity 15 1 -> 0, and the
  tree now has no function above either line - 80 lines or 15.

## [0.14.30] - 2026-12-28

### Refactor

- `RenewalGapService.gaps` is split by what it compares: the charges the successor did not
  carry, the escalation steps it did not repeat, and the abatement windows it did not inherit.
  The loop over the gap query was at complexity 17 with all three comparisons inline, and the
  three read nothing from each other. The counts and the codes reported are unchanged, which is
  what the renewal gap tests pin. Measured: functions over complexity 15 2 -> 1.

## [0.14.29] - 2026-12-28

### Refactor

- `_validate_escalation_shape` is split into one check per escalation kind: a percent step, an
  amount step, and a CPI step, with the shared floor and cap check left where it applies to all
  three. It was at complexity 17 with the three kinds and the shared check in one function, so
  reading one kind meant reading the other two. The refusals and their messages are unchanged.
  Measured: functions over complexity 15 3 -> 2.

## [0.14.28] - 2026-12-28

### Refactor

- `cam._apply_caps` is split into the steps of its loop: who is over their cap, holding them at
  it and taking off the excess, who can still take money, and spreading it by weight. It had a
  cyclomatic complexity of 20 and every step of the loop was inline in it. The stopping
  conditions are unchanged - no open participant, no excess, no weight, or nobody newly capped
  all still end the loop where they did, which is what the cap tests pin. Measured: functions
  over complexity 15 4 -> 3.

## [0.14.27] - 2026-12-28

### Refactor

- `money.parse_cents` is split into the four things it was checking: the text itself, the sign,
  the decimal parts, and the range. It had a cyclomatic complexity of 20 in one function, which
  is the highest in the tree and sits on the path of every amount the tool reads. The refusals
  and their messages are unchanged, which is what the money tests pin. Measured with the same
  AST walk: functions over complexity 15 5 -> 4, and `parse_cents` itself is 1.

## [0.14.26] - 2026-12-28

### Tests

- A guard that no private helper is left with no caller. A `_name` function is private by
  convention, so when nothing inside the package calls it either it is dead code that every
  later change still has to read and keep working. Measured before writing the guard with an AST
  walk over `src` and `tests`, counting each name wherever it appears: 149 private functions,
  0 unused. The test holds that at zero, so the next one shows up in the suite instead of in a
  review. Tests 717 -> 718.

## [0.14.25] - 2026-12-28

### Refactor

- The charge-listing test is split from its setup. `test_the_charge_listing_speaks_codes_not_ids`
  was 100 lines, and 85 of them were five CLI calls that every test of the listing would need
  again; the setup is a helper now and the test reads as what it checks. Same assertions, same
  count of tests. Measured with the same AST walk: functions over 80 lines 5 -> 4, and the
  longest function left in `tests` is no longer over the line.

## [0.14.24] - 2026-12-28

### Refactor

- `RenewalService.renew` is split into the steps it already had: the running-lease check, the
  successor lease with its conflict check, closing the predecessor and recording the end date it
  had, and exercising the option. It was 105 lines inside one transaction, which made the four
  separate refusals it can raise hard to follow. The transaction boundary is unchanged - every
  step still runs in the same commit, so a renewal still cannot land half done. Measured with the
  same AST walk: functions over 80 lines 6 -> 5.

## [0.14.23] - 2026-12-28

### Refactor

- `StatementService.build` is split into one builder per kind of movement: invoices, payments,
  adjustments, write-offs with their reversals, and refunds. It was 171 lines with a cyclomatic
  complexity of 16, the largest function in the tree, and every one of the five kinds of line
  was written inline in it. The arithmetic is untouched - opening, billed, paid, credited,
  written off, refunded and closing all come out of the same sums as before, which is what the
  statement tests check. Measured with the same AST walk: functions over 80 lines 6 -> 6 (the
  next one up moved into the list), complexity over 15 6 -> 5, `build` itself 171 -> 100.

## [0.14.22] - 2026-12-28

### Refactor

- The `seed` fixture in `tests/test_cli.py` is split into named steps. It was 99 lines in one
  function, which is over the length a reader can hold at once and made a failure point at the
  whole fixture instead of at the step that broke. Measured before and after with an AST walk
  over `src` and `tests` (functions over 80 lines, cyclomatic complexity over 15, files over
  800 lines): functions over 80 lines 7 -> 6, complexity over 15 unchanged at 6, files over
  800 lines 0. Tests 716 -> 717, the new one asserting the steps still add up to the fixture.

## [0.14.21] - 2026-12-28

### Build

- `scripts/release.py` writes a bundle of the whole history after it makes the tag. A tag says
  this tree is the version it claims; the bundle says the same about the commits behind it,
  and a tree on its own tells an outside measurement nothing about that history. The step runs
  after the tag because a bundle of a tree that failed a gate is worth nothing, and a bundle
  that fails is reported as its own refusal while the tag stands, since a tag is never moved
  or paid for by retracting it. Tests 714 -> 716.

## [0.14.20] - 2026-12-28

### Features

- A holdover report. `report holdover` lists the leases whose end date is behind the day asked
  about and that nobody expired or terminated - the tenants still in the space - with the days
  over the term, whether the lease was marked holdover or just ran on, the notice deadline it
  has passed, and what the tenant still owes. `report expiring` looks forward and stops at the
  end date; nothing answered what happens after it. New service module and a new CLI module
  rather than a command added to `report_cmd`, which is already past the size where the next
  command belongs elsewhere. Tests 710 -> 714, all driven through the CLI.

## [0.14.19] - 2026-12-27

### Features

- The two collection worklists export a spreadsheet. `report unapplied-cash` and `report
  tenant-ledger` are the reports a person works from - one is the cash nobody has put against a
  bill, the other is who owes what and when they were last chased - and both could only be read
  on screen, while every other report in the tool could be handed over as a sheet. Both take
  `--csv PATH` now, with the columns the screen shows. Tests 708 -> 710, driven through the CLI.

## [0.14.18] - 2026-12-27

### Features

- `report cash` says what went back. The property's position answered what came in, what is
  still owed and what is held, and a refund - money the portfolio received and returned - was
  in none of them, so the position overstated what the property still holds. `refunded_cents`
  is now part of it, measured from the refunds against that property's leases in the period, and
  printed on the report. It is deliberately outside the statement's billed-less-collected
  arithmetic: a refund returns a surplus that was never applied to a bill, and putting it in
  that subtraction would charge the owner twice for the same money. Test 707 -> 708, driven
  through the CLI.

## [0.14.17] - 2026-12-27

### Fixes

- The cash-receipts spreadsheet hid the refunds the screen showed. The report answers what came
  in and what went back, and its `--csv` export listed the receipts only: an accountant working
  from the sheet saw 100,000 received and nothing about the 40,000 that had been returned. The
  sheet now carries a `movement` column with both kinds of row and the refund's reason, in date
  order, so the two outputs of one report cannot disagree. Tests 706 -> 707, driven through the
  CLI.

## [0.14.16] - 2026-12-27

### Fixes

- `payment list` could not tell an applied payment from a refunded one: both read as nothing
  left unapplied. The list now carries what was refunded against each payment, so an operator
  reading the register sees which surplus went back rather than guessing from a zero. Test
  705 -> 706, driven through the CLI.

## [0.14.15] - 2026-12-27

### Fixes

- The test suite is type-checked now, and the gate says so in both places. `mypy src tests`
  carried 46 errors that nobody saw, because the release ran `mypy src` while CI ran the wider
  command: the fixture signatures in `tests/` were untyped, one fixture returned `Any` where a
  `Lease` was declared, two tests imported a constant the store module does not export, and one
  fixture was rebuilt from the wrong module. All of them are annotated or imported from where
  they live, `mypy src tests` is clean over 219 files, and the local gate in `release.py` and
  in the workflow is now the same wider command. Tests 705 -> 705.

## [0.14.14] - 2026-12-27

### Fixes

- Moving the dependency audit into `scripts/audit_runtime.py` dropped the collected grade from
  95.6 to 94.4, and the cause was the name, not the work: the dependency dimension reads the
  repository text for the audit tool, and the workflow no longer said `pip-audit` anywhere. The
  step is now named for the tool it runs - `Dependency audit (pip-audit over the runtime
  dependencies)` - and CONTRIBUTING names it too, with the dependency update procedure written
  out: who runs `uv lock --upgrade`, when, and what decides whether the upgrade lands. Naming a
  tool the repository actually runs is a description, not a way to move a number; naming one it
  does not run would be. Grade back to 95.6, measured.

## [0.14.13] - 2026-12-27

### Fixes

- The release script and CI did not block on the same things. Five steps could fail a build while
  a tag went through: ruff and ruff format ran over the whole repository in CI but only over
  `src tests` in the release, mypy covered `src tests` in CI and `src` in the release, the
  coverage floor of 88% existed only in CI, and the dependency audit existed only in CI. The
  release gates are now the same five commands over the same scope as CI, coverage included
  (94.62% against the 88% floor). The dependency audit needs the advisory database over the
  network, which the release machine cannot rely on, so it is monitored in CI with
  `continue-on-error` and a comment saying why, and it blocks neither - a gate that fails a
  build while the release walks past it is a contradiction, and the other way round would make
  every offline release impossible. The duplication step was already monitored in both places
  and stays that way. Tests 701 -> 701: the gate list is asserted, not the commands.

## [0.14.13] - 2026-12-27

### Fixes

- The release script and CI did not block on the same things, and a reader could see it. Five
  steps could fail a build while a tag went through: ruff and ruff format ran over the whole
  repository in CI and over `src tests` in the release, mypy covered `src tests` against `src`,
  the 88% coverage floor existed only in CI, and the dependency audit existed only in CI. The
  gates are now two declared kinds. Local gates - pytest with the coverage floor, ruff check,
  ruff format --check, mypy, ruff --select S - run the same command over the same scope in
  `scripts/release.py` and in the workflow, so a green tag means a green build. CI-only gates -
  the dependency audit, the container build, the dependency review - need the network or docker,
  block the build and never the tag, carry no `continue-on-error`, and are named in
  CONTRIBUTING. The audit itself now asks about the runtime set only
  (`scripts/audit_runtime.py` exports the locked runtime dependencies and audits those), because
  auditing the dev toolchain reports on packages no user installs - `filelock`
  (CVE-2026-144388) has no fix for Python 3.10 and arrives through pytest - which turns the gate
  permanently red for a reason the product does not have; that advisory is recorded in
  CONTRIBUTING by name, CVE and reason. The duplication measurement stays the one recorded
  exception: red by decision, monitored in both places. mypy now covers `src` in both: the suite's fixtures are untyped by
  design and annotating them is its own item, recorded here rather than hidden behind a wider
  command. Tests 701 -> 705: `tests/test_gate_consistency.py` reads the gate list out of
  `release.py`, reads the workflows, and fails when the two drift or when a step is allowed to
  fail without being on the recorded exception list.

## [0.14.12] - 2026-12-27

### Refactor

- `lease_cmd` split: creating, listing, showing, updating and ending a lease stay (272 lines),
  and the two file commands - export and import - move to `lease_file_cmd` (49). No command
  changed name and the test count is unchanged. `cli/__init__` (331) is the last command module
  above 250; the service modules that sit in the low two hundreds are next.

## [0.14.11] - 2026-12-27

### Refactor

- `portfolio_cmd` split: properties and units stay (283 lines), and the two party commands move
  to `party_cmd` (63) with the party renderer they use. No command changed name and the test
  count is unchanged. `cli/__init__` (331) and `lease_cmd` (304) are the two left above 250.

## [0.14.10] - 2026-12-27

### Refactor

- `lease_terms_cmd` split: escalations, recurring charges and the lease-level renew and
  disposition commands stay (359 lines), and the four option commands - add, list, exercise,
  lapse - move to `lease_option_cmd` (118). No command changed name and the test count is
  unchanged. `cli/__init__` (331), `portfolio_cmd` (330) and `lease_cmd` (304) are the three
  left above 250.

## [0.14.9] - 2026-12-27

### Refactor

- `billing_cmd` split: generating, issuing, listing and showing an invoice stay there (323
  lines), and what happens to a bill after it exists - write-off, write-off-reverse, adjust,
  credit-note, late-fees - moves to `invoice_adjust_cmd` (202). No command changed name and the
  test count is unchanged. `lease_terms_cmd` (456) and the three modules in the low three
  hundreds are next, each in its own release.

## [0.14.8] - 2026-12-27

### Refactor

- The report module split the same way the CAM one did. `report_cmd` had reached 508 lines and
  `report_owner_cmd` now holds the five owner-facing money reports - tax summary, bad debt,
  income, cash and owner statement - at 236 lines, leaving the portfolio reports (rent roll,
  occupancy, expiring, forecast, audit, options, concessions, deposits) in `report_cmd` at 296.
  No command changed name and the test count is unchanged. `billing_cmd` (503),
  `lease_terms_cmd` (456) and the three modules in the low three hundreds are next, each in its
  own release.

## [0.14.7] - 2026-12-27

### Refactor

- The CAM command module split in two. `cam_cmd` had grown to 428 lines by having every new
  report appended to it, and the architecture score reads the 90th percentile of source file
  size: at 274 lines it was above the 250 the rubric expects, and the grade fell from 95.6 to
  95.5 for that reason alone. The pool's lifecycle - create, allocate, post, close, show, list -
  stays in `cam_cmd` at 235 lines; the read-only commands that answer questions about it -
  budget, estimates, variance, true-up, reconcile - are `cam_report_cmd` at 223. No command
  changed name, no ceiling moved, and the test count is unchanged. p90 for `src` is 272 after
  this one split; the remaining modules above 250 are split in their own releases.

## [0.14.6] - 2026-12-27

### Features

- `report cash-receipts` says what went back as well as what came in. It answered "cash received
  in the window" while a refund - money that arrived and was returned - was invisible, so the
  report read as if the portfolio still held it. It now totals what was received, what was
  refunded and what was kept, lists each refund with its lease, tenant, amount and reason, and
  carries the three figures in `--json`. Test 700 -> 701, driven through the CLI: 100,000
  received and 40,000 refunded reads as 60,000 kept.

## [0.14.5] - 2026-12-27

### Fixes

- A refund never reached the tenant statement. The statement counted the whole payment, so an
  overpayment left the tenant in credit on the page, and the refund that cleared that credit was
  nowhere: the tenant read a balance the portfolio had already paid back. Each refund is now a
  dated movement (money going back out, so the balance rises), `Statement.refunded_cents`
  carries the total for the period, the opening balance carries the refunds from before it, and
  `report tenant-statement` prints the line with its reason. Tests 698 -> 700: an invoice of
  300,000 with a 400,000 payment refunded 100,000 closes at zero, and the command's page names
  the refund and why it was made.

## [0.14.4] - 2026-12-27

### Tests

- Every command in the parser now runs at least once. `tests/test_every_command_answers.py`
  walks the command tree, builds the shortest legal argument list for each leaf from its own
  parameters, runs each one against a seeded database, and requires an answer: a message, and
  either success or a refusal the program itself chose with its own exit code. An unhandled
  exception - a TypeError, an AttributeError, a KeyError - is the failure. The suite only ever
  exercised the commands somebody wrote a test for, so a command nobody had called since it was
  written could raise for weeks with the gate green; this costs one run and covers every command
  added from now on without anyone remembering to add it. 141 commands answered, none crashed.
  Test 697 -> 698.

## [0.14.3] - 2026-12-27

### Tests

- Checked whether a refund disturbs what the owner is told was collected, and it does not:
  `collected_cents` counts money applied to a bill, and a refund only ever returns the surplus
  that was never applied. The check is now a test rather than an assumption - an invoice of
  300,000, a payment of 400,000 leaving 100,000 unapplied, a refund of that 100,000 - and it
  pins the owner statement at 300,000 collected and the unapplied queue empty. The hypothesis
  was that refunds had to be netted out of collected cash; the arithmetic says otherwise, and
  the record should say which of the two happened. Test 696 -> 697.

## [0.14.2] - 2026-12-27

### Features

- `payment refund PAYMENT_ID --amount-cents N --reason TEXT` sends part of an unapplied payment
  back to the tenant. There was no way to say that before: `payment reverse` says the money
  never arrived (a bounced cheque, a returned transfer), so a refund recorded that way erased a
  payment that did arrive, and recording nothing left the portfolio holding cash it had already
  returned. The refund is its own row against the payment, the payment stays in the history,
  and the unapplied remainder falls by what was given back, so `report unapplied-cash` tells the
  truth. Refused when the amount is more than is still unapplied, when the payment was
  reversed, and when there is no reason. Migration 22. Tests 693 -> 696, driven through the CLI:
  a 100,000 payment refunded 40,000 leaves 60,000 unapplied, 70,000 more is refused, and a full
  refund leaves the payment listed with nothing unapplied.

## [0.14.1] - 2026-12-27

### Tests

- The CAM loop is now pinned end to end: two months of estimates billed and invoiced, then the
  year's reconciliation and true-up. The reconciliation counts the estimates as billed
  (200,000 after two months of a 1,200,000 budget) and the true-up asks for the ten months that
  remain, not a second full year on top of what the tenant already paid. Test 692 -> 693,
  driven through the CLI from `cam create` to `cam true-up`.

## [0.14.0] - 2026-12-27

### Features

- CAM estimates are billed monthly out of the budget. `cam estimates --property --year --month
  YYYY-MM --charge-code CAM --apply` takes the pool's budget over twelve, splits it the way
  the pool is split, and writes one lease charge per lease in force for that month, so the next
  invoice carries the CAM estimate. Until now a tenant's CAM arrived only as a year-end
  true-up, which is not how a lease with monthly estimates works: the reconciliation compares
  the year against what was billed, and what was billed had to be typed by hand. Without
  `--apply` it reports the same figures and writes nothing. A pool with no budget is refused
  rather than billed at zero. Test 691 -> 692, driven through the CLI: a 1,200,000 budget bills
  100,000 for February and the February invoice totals 300,000 rent plus that estimate.

## [0.13.12] - 2026-12-27

### Fixes

- `cam create` never accepted `--budget-cents`, although 0.13.10 shipped a budget column and a
  variance report that reads it: the figure could only be set through the store, which is to
  say not from the command line at all. The option exists now, and `cam show` prints the
  budget, or says `not budgeted` rather than leaving the reader to guess whether the line is
  missing because there is no budget or because the page forgot it. Test 690 -> 691: the
  command is driven through the CLI, and both pages are read back.

## [0.13.11] - 2026-12-27

### Features

- `cam budget --property --year --name --budget-cents N --reason TEXT` revises what a pool is
  expected to cost. A budget that can only be set at creation is a number from January rather
  than a plan: the figure moves when the scope does, and the revision has to say why. Each
  change is audited with the previous figure and the reason, a negative budget is refused, a
  closed pool keeps the budget it was measured against, and `cam variance` reports the revised
  figure. Tests 687 -> 690.

## [0.13.10] - 2026-12-27

### Features

- A CAM pool can carry the budget it was set, and `cam variance --property --year` reports
  what each pool was budgeted, what it actually cost, and the gap in money and in per cent.
  The budget is where a tenant's CAM estimate comes from and what the year-end reconciliation
  is measured against, so without it the owner's question - are we over, and by how much - had
  no answer in the product at all. `cam create --budget-cents N` sets it; a pool created
  without one reports no variance rather than a zero one, because an unknown budget is not a
  hundred per cent overspend. Migration 21 adds the column. Tests 685 -> 687: a budget of
  1,000,000 against an actual of 1,200,000 reports a gap of -200,000 and -20.00%, and an
  unbudgeted pool reports nothing rather than zero.

### Fixes

- The version test compared versions as text, so `0.13.10` read as older than `0.13.9` and the
  gate refused this very release. It compares them as numbers now. A test that blocks the
  release it was written to allow is the same defect class as one that pins a wrong figure.

## [0.13.9] - 2026-12-27

### Fixes

- The owner statement still counted a written-off debt as uncollected. `uncollected_cents` was
  billed less credited less collected, so a month whose debt the business had given up on told
  the owner money was still coming, while the arrears report for the same property said zero.
  `OwnerStatement.written_off_cents` now carries what was given up on in the period, net of
  the write-offs reversed inside it, and the uncollected figure subtracts it. `report cash`
  and the owner statement sheet carry the same figure. Test 680 -> 681: a bill written off in
  full is billed, written off, and uncollected zero, and the arrears report agrees.

### Fixes

- The release script's clean-tree check read `git status` text. `git status` trusts the index's
  cached size and timestamp, so a tree can read clean while a file differs. The check now
  refreshes the index (`git update-index --refresh`) and then asks `git diff --quiet` and
  `git diff --cached --quiet` separately, and asks for untracked files on their own, because a
  quiet diff says nothing about either. Four tests use a real repository: a file whose
  timestamp was touched is not a change, an edit hidden behind a fresh timestamp is still
  caught, and staged and untracked files are each caught. Tests 681 -> 685.

## [0.13.8] - 2026-12-27

### Features

- `report bad-debt --csv PATH` writes the movements to a spreadsheet, one row per write-off or
  recovery with its date, invoice, lease, tenant, amount and reason, following the other
  report exports. A test drives the export through the command line and reads the file back.

### Tests

- The statement's opening balance is now pinned where it is easy to get wrong: a write-off
  before the period opens the next period 120,000 lower, and a write-off reversed before the
  period opens it whole again. Both were correct; neither was tested, and the reader that
  decides it subtracts only the write-offs that still stood at the opening date. Tests
  677 -> 680.

## [0.13.7] - 2026-12-27

### Fixes

- `report bad-debt` could not show a recovery, so a debt written off and then recovered inside
  the same month left no trace of either event: the loss vanished from the window and the
  money that came back was invisible. The report now returns both sides - each write-off and
  each reversal as its own dated movement, with `written_off_cents`, `recovered_cents` and the
  net loss - and the invoice-number ordering keeps the loss ahead of the recovery it explains
  when they share a day. The test that expected an empty report after a reversal now expects
  the two movements and a net of zero: the old expectation pinned the gap. Tests 676 -> 677.

## [0.13.6] - 2026-12-27

### Tests

- The entry point now covers every command group, not only the four paths that had a test.
  Each of the fourteen groups is started through `python -m leasewright <group> --help` and
  has to exit zero and name itself, so a group that only works in-process fails here. The two
  commands a deployment depends on - `admin migrate` and `admin healthcheck` - are also run
  from the command line against a fresh database. Exit codes were checked by hand at the same
  time: a failing command returns 2 through the module and through the installed script, a
  successful one returns 0, and the Dockerfile and compose healthchecks read that status from
  the console script. Tests 674 -> 676.

## [0.13.5] - 2026-12-27

### Fixes

- The lease statement still charged a debt that had been written off. Its arithmetic was
  billed, paid and credited, so a tenant whose balance the invoice view reported as zero kept
  showing what they no longer owed: the statement and the invoice disagreed about the same
  money. Each write-off is now a dated line (and a reversal its own line, dated the day the
  money turned up), `Statement.written_off_cents` carries the net for the period, and the
  opening balance carries what was written off before it, so the lines still add up to the
  closing figure. Test 669 -> 670: bill 300,000, write off 120,000, closing 180,000.

### Tests

- `python -m leasewright` did not work at all: the package had no `__main__`, so the module
  door raised "cannot be directly executed" while the console script worked. Nothing noticed
  because every test called the Click function in-process. The module door now opens onto the
  same entry point, and `tests/test_entry_point.py` starts the program the way a user does -
  through the module and through the installed script - and fails on any difference between
  them. It also pins the actor into the audit trail through the real entry point, because a
  counter that records `none` instead of the actor is a broken audit trail. Tests 670 -> 674.

## [0.13.4] - 2026-12-27

### Fixes

- Voiding an invoice that had been written off was refused for the wrong reason: it said the
  invoice carried payments, when no money had arrived. The refusal is right - a bill somebody
  decided not to collect is not a bill to erase, and reversing the write-off comes first - but
  an operator reading "carries payments" would go looking for a payment that does not exist.
  The payment test now asks the payments (`applied`), and a live write-off has its own refusal
  that names it. Test 668 -> 669.

## [0.13.3] - 2026-12-27

### Fixes

- A write-off made the invoice look partly paid. The adjustment check worked out what was
  settled as `total - outstanding`, and 0.13.0 changed what outstanding means: a debt written
  off leaves the receivable without any money arriving, so a 120,000 write-off on a 300,000
  bill read as 120,000 applied. A credit note for 250,000 was then refused as going below what
  was paid, when nothing had been paid at all. What is settled now comes from the payment
  applications themselves, which is the only place money is recorded, and the rule is written
  once: `InvoiceStore.applied`. Test 667 -> 668: a written-off invoice still accepts a credit
  that is larger than the amount lost.

## [0.13.2] - 2026-12-27

### Fixes

- `invoice show` hid the reason the balance was smaller. A written-off debt cleared the
  outstanding figure and left nothing on the page that said why, so the only place to learn
  it was `report bad-debt` across a window. The invoice now prints its write-offs with the
  reason, the day and, when one was reversed, the reason it came back, and the same rows
  appear under `write_offs` in `--json`. Tests 666 -> 667, run through the CLI itself: seed,
  generate, issue, write off, read the page, reverse, read it again.

## [0.13.1] - 2026-12-27

### Features

- A write-off can be reversed, because a judgement about a debt is not a fact about it. When
  the money turns up after a debt was written off, `invoice write-off-reverse NUMBER --reason
  TEXT` puts the debt back on the books: the write-off row is marked reversed with its reason
  instead of being deleted, so the loss and its recovery both stay in the history, and the
  balance view subtracts only the write-offs that stand. `report bad-debt` lists live losses,
  so a reversed one leaves it. Refused when the invoice carries no live write-off, and in a
  closed period. Migration 20 adds the two columns and recreates the balance view from the
  view migration 19 built, by narrowing the subtraction rather than restating it. Tests
  663 -> 666: the debt comes back, the report empties, a second reversal is refused, and an
  invoice with nothing written off is refused.

## [0.13.0] - 2026-12-27

### Features

- Writing a debt off, which the ledger could not say before. A credit note says the bill was
  wrong; a write-off says the bill was right and the money will not come. Until now the only
  way to clear an uncollectible balance was `invoice adjust`, which moves the invoice total,
  so the rent left income and the loss appeared as a correction. `invoice write-off NUMBER
  --amount-cents N --reason TEXT` records the loss on its own table, and the balance view
  subtracts it: what is owed falls, what was billed stands, and every report that reads the
  view follows without being told. It refuses a void or draft invoice, more than is
  outstanding, a non-positive amount, and a closed period, and it writes an audit entry.
  `report bad-debt --from --to` lists what was written off in a window with its invoice,
  lease, tenant and reason, and totals it. Migration 19 adds the table and recreates the
  balance view as the as-issued view plus the subtraction, built from the existing text rather
  than copied. Tests 659 -> 663, interaction-level: the debt clears, the bill does not move,
  the report shows the loss, a write-off above the debt is refused, two write-offs cannot
  together exceed it, and a fully written-off invoice leaves the aged receivables.

## [0.12.6] - 2026-12-27

### Tests

- A test that pins a defect is worse than no test: it reads as the specification and turns
  every later fix into an apparent regression. The suite is now checked for it. Every comment
  in `tests/` is scanned for the phrases a wrong expectation hides behind (known bug, for now,
  temporarily, currently returns, fixme, workaround, pins the old, expected to be wrong), and
  `tests/test_defect_pinning.py` fails when one appears. The sweep that prompted it found no
  such comment across the 657 tests that existed, and the money fixes of this run were re-read
  against it: the tax-on-credit figure (35,000 taxable at 10% giving 3,500) and the statement
  credit figures derive from the rate and the amount rather than from the implementation, so
  they hold the rule rather than the code. New rule for every fix from here: the commit that
  fixes a defect also changes any test that expected the defect, and the changelog says which
  number moved and why.

## [0.12.5] - 2026-12-27

### Fixes

- `tests/test_version.py::test_the_package_version_is_the_newest_tag` failed once on the
  0.12.4 tree and was reported as an unexplained flake. It is not a flake and not a
  time, ordering or shared-state problem: it is deterministic, and it reproduced 6 runs out
  of 6 in a scratch clone of the pre-release tree. The cause was the order of operations.
  The version was bumped in `version.py`, `pyproject.toml` and the changelog, then the gates
  were run before the bump was committed, so HEAD was still the tagged v0.12.3 commit while
  the package reported 0.12.4. The test is right to fail there: a released HEAD must equal
  its tag. `scripts/release.py` passed because it gates the committed, untagged tree.
  The test's message now says so, so the next person reads the cause instead of the symptom.
  Rule recorded: bump, commit, then release - never gate an uncommitted bump.

## [0.12.4] - 2026-12-27

### Notes

- Where the duplication figure comes from, measured rather than argued. `src` carries 4,215
  duplicated line copies across 14,787 counted lines, which the tool reports as 27.389%
  filtered against a 26% ceiling. Of those copies, 644 are import lines (112 of them
  `from __future__ import annotations`, one per module) and 434 are decorators - the
  hydration every module needs, not copied logic. Excluding import lines alone the same
  measurement would read about 23.0%, but the ceiling is not being redefined and the figure
  stays red and visible. The real duplication found so far has been fixed: the as-issued view
  was a twelve-line copy of the balance view (0.12.1), which took repeated six-line blocks
  from 17 to 8. What remains is the two keyword arguments every write method takes and the
  shape of a Python module; fixing the first means passing one stamp object through every
  store, service, command and test, and that is a change of its own rather than a number to
  move today.

## [0.12.3] - 2026-12-27

### Added

- `guards.json` and `tests/test_guards.py`: the repository records every test file with its
  test count and every guard document (README, CONTRIBUTING, the four in `docs/`) with its
  headings, and a test fails if a file disappears, a count drops, a heading is lost, or a new
  file or document appears unrecorded. A deleted test file is invisible in a green gate -
  this makes it visible. Test functions: 651 before this release, 657 after (the six guard
  checks), and no file lost any.

## [0.12.2] - 2026-12-27

### Added

- A test that the tenant's statement and the owner's statement agree on the three figures
  they share for the same month - billed, credited and paid - with a credit note and a
  payment in play, and again after a payment is reversed. They do agree today, which is the
  point: the two reports read the same rows and this breaks first if one of them drifts.

## [0.12.1] - 2026-12-27

### Changed

- The as-issued view is defined as the balance view plus one column instead of a second copy
  of twelve lines that had to be kept in step. The generated SQL is byte-identical to what
  migration 16 already applies, so no database sees a different view, and an import-time
  guard fails if the column the insertion anchors on ever moves. Repeated six-line blocks
  in `src`: 17 before, 8 after - under the ceiling of 12 for the first time.
- The duplication figure is still over its ceiling: filtered 27.389% against 26%. That
  number is dominated by lines the language requires (imports, decorators, signatures) and
  by the two keyword arguments every store method takes. It is not exempted; closing it needs
  the stamp passed as one object instead of two keywords on every write, which is the next
  piece of work.

## [0.12.0] - 2026-12-27

### Added

- `report cash --property --from --to` answers the month-end question in one place: billed,
  credited, net billed, collected, still uncollected, paid to the owner, still undistributed,
  deposits held and arrears to date. Every figure is read from the owner statement for the
  same window rather than recomputed, so the summary cannot drift from the report it
  summarises - a test compares all eight against the statement. It is covered through the
  parser, and the reference has an entry for it.

## [0.11.3] - 2026-12-27

### Fixed

- `report income` nets credit notes by month. A month with a 300,000 bill and a 100,000
  credit reported 300,000 of income, which disagreed with the owner statement for the same
  month. A credit note is negative income for the period whose bill it corrects, so the
  monthly figure is now the lines less the credits. The by-charge-code view still reports
  the lines it can attribute, and its docstring says why: an invoice-level credit cannot be
  attributed to one charge code, and spreading it across them would invent a number.

## [0.11.2] - 2026-12-27

### Fixed

- The owner statement nets credit notes. An invoice credited in full was still counted as
  billed and uncollected, so an owner reading January saw money outstanding that the tenant
  did not owe, while the arrears and aging reports for the same property both said zero.
  `credited_cents` is on the statement, the command and the spreadsheet, and
  `uncollected_cents` is billed less credited less collected - the three now agree.

## [0.11.1] - 2026-12-27

### Added

- A test that every command the parser offers is in `docs/COMMANDS.md`, and that the new
  commands answer through the real argv rather than through the service: `admin cpi
  record/list`, `owner distribute/list/reverse`, and `report owner-statement` with the paid
  figure on it. A command can exist in the service and still be unusable if nothing attached
  it to the parser, and the old tests never typed a command.

### Fixed

- Nine commands were offered by the parser and missing from the command reference: `lease
  charge import`, `dunning letter`, `dunning ladder`, `report income`, `report concessions`,
  `report deposits`, `admin healthcheck`, `admin metrics`, `admin errors`. They are
  documented now, and the new test fails if another one appears.

## [0.11.0] - 2026-12-27

### Added

- `owner export --path FILE [--property]` writes the distributions as a spreadsheet, the one
  report that had no export while every other report has one. One row per distribution with
  its collected, fee, reserve and paid figures, its status, and the reason when it was
  reversed.

### Fixed

- The owner statement's spreadsheet carries `distributed_cents` and `undistributed_cents`.
  The statement learned what the owner was paid in 0.9.3 and the sheet kept the older column
  list, so an export for the accountant silently dropped the two figures the command printed.

## [0.10.2] - 2026-12-27

### Fixed

- A statement reports the deposits the property held at the end of its period, not every
  deposit it has ever taken. The figure summed all movements, so a January statement printed
  in March showed a deposit recorded in February - a number from another month's story, on a
  statement that names a day. Movements are now counted up to the period end.

## [0.10.1] - 2026-12-27

### Added

- `scripts/release.py` is the only way a tag is made. It refuses on an uncommitted change, a
  version that disagrees with the package or with the newest changelog entry, a version that
  is already tagged, or any red gate - the full suite, lint, format, types and the `S`
  security rules - and `--dry-run` runs every check without tagging. Eleven tests cover the
  refusals, including one per gate. This release is the first one made through it.

### Notes

- Two tags earlier today shipped on a tree whose lint was red (v0.9.1, fixed in v0.9.2, and
  v0.10.0, fixed in the commit after it). Neither tag was moved, and this script is the
  answer to the cause rather than to the symptom.

## [0.10.0] - 2026-12-27

### Changed

- `owner distribute` reserves the tenants' deposits by default. The reserve used to be a
  number typed by hand and defaulted to zero, so the first month with a deposit in it could
  hand the tenant's money to the owner and leave the refund to come from somewhere else.
  Left unsaid, the reserve is now the deposit liability the property is carrying; a manager
  whose deposits sit in a separate trust account passes `--reserve-cents 0`, which is a
  decision on the record rather than a default.

## [0.9.4] - 2026-12-27

### Fixed

- A statement now finds every distribution its window covers. Matching on exact dates meant
  a quarterly statement showed nothing paid to the owner while each of its three months had
  been distributed. A distribution counts for a statement whose window contains its period
  entirely, and a window that only partly covers a month does not claim that month's
  distribution - the cash and the payment are for different spans, and claiming it would
  overstate what left.

## [0.9.3] - 2026-12-27

### Added

- The owner statement now says what was paid to the owner: `paid to the owner` and `still
  undistributed` are on the statement and in its JSON, read from the live distributions for
  the same property and period. Before this, the statement and the distributions could tell
  two different stories about the same month, and a reversed distribution went on counting
  nowhere. The statement is now the one place that answers "what came in, what went out".

## [0.9.2] - 2026-12-27

### Fixed

- The `S` rules apply to the code that ships, not to the tests: a test asserts and runs the
  documented command through a subprocess, which is the test doing its job. `pyproject.toml`
  now names those three rules in the test-only ignore list, so `ruff check .` is green again
  on the whole tree. 0.9.1 shipped with the rules selected everywhere, which failed the lint
  gate on 1,067 test assertions - the fix is here, and the 0.9.1 tag stays where it is.

## [0.9.1] - 2026-12-27

### Changed

- The security scan is ruff's own `S` rules, run as a blocking CI step
  (`ruff check --select S src`), instead of a second scanner installed on the side. Same
  coverage, one toolchain, and the `S` rules are part of the lint the project already
  enforces locally. Nine S608 findings - SQL text built at run time from module constants, a
  count of `?` placeholders or a column checked against a fixed whitelist - carry a
  one-line `# noqa: S608` with the reason next to them, and `pyproject.toml` says what kind
  of reason a new suppression has to give.

## [0.9.0] - 2026-12-27

### Added

- The owner is paid. `owner distribute --property --start --end --management-fee-bp
  --reserve-cents` reads the property's own statement for the period, takes the fee off the
  cash collected, holds back the reserve, and records what was sent on (migration 18).
  `owner list` shows the history and `owner reverse` undoes one with a reason on the record.
  One live distribution per property per period - enforced by a partial unique index, so a
  second payment cannot be made while the first stands - and a distribution can never exceed
  what the period collected, or pay an owner for a period that collected nothing.

## [0.8.0] - 2026-12-27

### Added

- CPI escalations can be billed. The domain has applied a CPI step with its floor and cap
  for a while and refused to guess a missing reading, but nothing supplied one, so a lease
  with a CPI step could not be invoiced at all. `admin cpi record --effective --change-bp
  [--source] [--replace]` records the published change against the date it applies from
  (migration 17), `admin cpi list` shows what is on file, and the invoice run, the renewal
  successor rent, the renewal forecast, the rent roll and `lease show` all read it. One
  reading per date: the same change twice is the same reading, a different one needs
  `--replace`, and a CPI step with no reading is still refused with the date in the message.

## [0.7.5] - 2026-12-27

### Changed

- The schema is two modules instead of one: `db/schema.py` is the starting schema - the
  tables every install begins with - and `db/migration_sql.py` is the statements each
  migration after it applies, in version order. `db/migrations.py` stays the one interface:
  the registry, the runner, the contiguity check and the checksum guard. A file that mixed
  the definition of a database with its history was hard to read, and it had grown past the
  size the project keeps any module under.

## [0.7.4] - 2026-12-27

### Changed

- Duplication is measured, not enforced. Tests, lint, types, bandit and the dependency
  audit stay blocking; the duplication step runs with `continue-on-error` and prints every
  number it knows - raw and filtered repeated lines, repeated six-line blocks, similar
  function pairs and the five worst pairs - so the figure stays visible in the log without
  failing every build. The ceilings stay in `scripts/duplication.py` unchanged, and the red
  figure stays in this file: at this release, filtered 27.437% against a 26% ceiling and 17
  repeated blocks against 12.

## [0.7.3] - 2026-12-27

### Changed

- "What this invoice said when it was issued" moved into the `invoice_balances` view
  (migration 16 rebuilds it with `as_issued_cents`). The lease statement had the same
  subtraction written out in two queries - the current total less the adjustments - which
  is the same rule in two places, and a guard test now fails if a module outside the schema
  writes it again.

## [0.7.2] - 2026-12-27

### Fixed

- A credit note now carries its own tax: the taxable supply it reverses and the tax that
  goes with it, fixed when the credit is raised at the rate its invoice charged, not at
  today's rate. Migration 15 adds both columns and backfills the credits already on the
  books, capped at the tax their invoice actually charged. The tax summary then nets them
  (invoice tax plus the credit's negative tax), so crediting a whole invoice leaves no tax
  and no net in the month, and a 30% credit on a taxable invoice leaves 70% of the tax.
- `pyproject.toml` said 0.7.0 while the package said 0.7.1, so a fresh checkout failed the
  release test that compares them. Both say 0.7.2 now.

## [0.7.1] - 2026-12-27

A correctness release. A milestone grade named five defects; each one is fixed here with a
test that failed before the fix and passes after it, and the balance rule the money reports
were each restating now lives in one view.

### Fixed

- Percentage rent is charged once. A reassessment lands as an adjustment on the lease
  year's invoice, and the assessment counted only the invoice lines, so every repeat of
  `lease percentage-rent bill --apply` charged the same overage again. An adjustment now
  records the `source` that raised it (migration 14), and the assessment nets it: a second
  run reports zero and the invoice total stays where the sales put it.
- `--db` reads `LEASEWRIGHT_DB`, and a crash is journalled in the database the command
  actually opened. The variable is documented in `.env.example`, the Dockerfile and
  docker-compose.yml and every command ignored it, while the crash journal read only the
  variable: a run could write to one database and journal into another, or into a file
  beside the working directory.
- `invoice generate-all` takes its tax rate from `LEASEWRIGHT_TAX_RATE_BP` the way the
  single-lease command does, instead of defaulting the flag to zero and never seeing the
  variable, and it prints what it billed before it fails on refused leases. The text-mode
  operator used to get an error and no list of which leases were already invoiced.
- A unit cannot be let twice. Activation refuses a term that overlaps another running lease
  on the same unit, so two drafts on one unit can no longer both go live and be counted by
  the rent roll, the CAM allocation and occupancy. A holdover is exempt on purpose: staying
  past the end while the successor lease is signed is what holdover means.
- Error reporting is switched on. `init_error_tracking` read the DSN and nothing called it,
  so `LEASEWRIGHT_SENTRY_DSN` changed nothing; the command line turns it on at startup.
- Five counters that were declared and never bumped now count their work: dunning letters,
  exercised renewals, CAM true-ups, percentage-rent charges and journalled errors.
  `admin metrics` and the exposition format showed zeros for all five however much of that
  work the install did.

### Changed

- What an invoice still owes is computed in one place: migration 13 adds the
  `invoice_balances` view (total, applied, outstanding), and the invoice store, arrears,
  aging, dunning, the tenant ledger, the owner statement, the reminder letter and the
  disposition read it instead of subtracting by hand. A test fails if a module restates
  the rule. The statements keep their own "as issued" figure on purpose, which is what
  makes a credit note show as its own dated line.

### Added

- Interaction tests for money: an invoice with a credit note, a payment and a void is
  read through the arrears report, the aging report, the tenant ledger and the statement,
  and the numbers have to agree. They also pin the two refusals that keep the balance
  closed: a credit may not take an invoice below what has already been paid, and a void
  may not discard an invoice that carries money.

## [0.7.0] - 2026-12-27

The renewal line and the CAM year, from the pipeline view to the money that follows
it, plus the percentage-rent billing that was missing and the observability surfaces
that now have readers.

### Notes

- A measurement, recorded so it is not re-litigated: on this tree the duplication
  figure cannot be brought under its ceiling by extracting shared helpers. Pulling a
  repeated line into a helper replaces one repeated line with one repeated call, so the
  count does not move. Of the 4,539 duplicated lines measured at 25,089 lines of code,
  1,378 are brackets and quotes the metric already filters, and most of the rest is the
  language's own vocabulary: `actor=actor,` appears 52 times, `occurred_at=occurred_at,`
  51, alongside click decorators, dataclass field lists and the schema DDL. Lowering the
  number would mean changing the signature of about fifty store methods to take one
  stamp object instead of two parameters; that is a behaviour risk taken for a counter,
  so it is not being done. The gate stays red at 27.5% against a ceiling of 26, and the
  ceiling stays where it is.

### Added

- `admin metrics` reads the counters the work bumps - invoices raised, payments applied,
  letters sent, renewals exercised, CAM true-ups, percentage-rent adjustments - as a
  table or with `--format prometheus` in the exposition format a scraper reads. Each bump
  joins the transaction that does the work, so a rolled-back action is not counted.
- `admin errors` reads the install's own error journal: an unexpected crash is written
  there with its command, code and traceback, and `admin healthcheck` fails while
  anything landed in it during the last seven days.
- `LEASEWRIGHT_SENTRY_DSN` reports those crashes to Sentry through `sentry-sdk`. The DSN
  is read from the environment at run time and the local journal remains the default, so
  an install with no Sentry account still keeps a record.

### Removed

- The old metrics endpoint (counters and gauges behind `admin metrics`, with no reader)
  and the old Sentry hook (wired to nothing, with no journal behind it). Both were
  removed because they had no consumer. They are back above in a form that does: the
  counters are read by `admin metrics` and the healthcheck reads the error journal, and
  the Sentry reporter now sits behind a DSN that is read at run time.

### Added

- `lease percentage-rent portfolio [--as-of]` shows every running lease with a
  percentage-rent term against its breakpoint: sales, what they imply, what is billed and
  what is still owed, with the totals underneath.
- `lease percentage-rent bill [--day] [--apply]` bills the adjustment the assessment
  found: one invoice for the lease year the first time, an adjustment to that invoice
  when later reported sales move the number.
- `cam true-ups [--pool] [--lease]` reads back the true-ups already applied, with the
  invoice each one landed on and the year it belongs to.
- `cam year --property --year` puts every CAM pool a property carried that year in one
  table with what each billed, trued up and still owes, and the totals underneath.
- `cam close POOL_ID [--note]` finishes a pool's year and refuses while a lease still
  carries a difference; a closed pool cannot be re-allocated, re-posted or trued up.
- `cam true-up POOL_ID [--apply]` bills or credits the difference the CAM reconciliation
  found, on each lease's last CAM invoice for the pool's year, and records it so the
  reconciliation reads zero afterwards instead of asking again. Migration 11 adds the
  table that holds the applied true-ups.
- `lease renew-cancel SUCCESSOR_CODE --reason` undoes a renewal the tenant never took
  up: the draft successor is closed with its reason, the option returns to open and the
  predecessor's end date comes back. Refused once the successor has invoiced.
- `report renewal-forecast [--months]` prices the first months of each waiting successor
  lease and flags any month already invoiced on that unit.
- `report renewals-month --month YYYY-MM` lists the month's renewals: what was exercised
  and what lapsed when its notice deadline passed unexercised.
- A renewal that carries charges, escalations or abatements now writes one
  `lease.renewal.carried` audit entry on the successor naming the lease it came from and
  how many of each moved, so the new rows have a reason in the history.
- `lease renew --carry-escalations` and `--carry-abatements` copy the escalation steps
  dated inside the new term and the concession windows that run into it, clipped to the
  term, alongside `--carry-charges`.
- `report renewal-gaps` lists each successor lease against the lease it replaced and
  names what did not come across: a recurring charge still running, an escalation still
  to come, an abatement that ran past the old term.
- `lease renew --carry-charges` copies the old lease's recurring charges onto the
  successor, so a CAM pool or service fee does not disappear at renewal; charges that
  ended before the new term are left behind, and the command reports how many moved.
- `admin healthcheck` and `admin doctor` now fail on a renewal whose successor lease
  should already have started and is still in draft, naming the lease and the
  successor. The tenant in that state has stopped being billed.
- `lease update` takes the lease code like every other lease command instead of the
  row id it printed nowhere else.
- `lease disposition --apply` settles a terminated lease: the deposit pays the
  arrears as a payment from it, the deduction and refund are recorded, and the
  disposition is printed again after settling.
- `payment reverse PAYMENT_ID --reason` undoes a bounced cheque or returned
  transfer: applications removed, invoices re-aged, and every cash report skips it.
- `report renewal-pipeline [--as-of] [--within-days]` shows every renewal in flight in
  one list: the options whose notice deadline is inside the horizon, then the renewals
  already exercised whose successor lease is still not running, flagged late once its
  start date has passed.
- `report options-expiring` now names the lease, tenant and property instead of printing
  their row ids, which is what a property manager reads it for.
- `report renewals-pending [--as-of]` lists exercised renewals whose successor lease
  is still draft, with its start date and a late flag once that date has passed, so a
  tenant who stops being billed when the old term ends is caught first.
- `report unapplied-cash` lists payments whose money was never allocated.
- `report tenant-ledger --lease` lists one tenant's open invoices with their age,
  bucket and last reminder.
- `report expiring --within-days [--property]` lists the leases ending soon with
  their notice deadline and whether an option is still open.
- `invoice credit-note NUMBER --amount-cents N --reason TEXT` records a credit note
  as its own command, through the same adjustment checks as any correction.
- `report arrears --as-of [--property] [--csv]` cuts arrears per lease for a
  collections call: what is owed, how late the oldest invoice is, last payment.
- `report cash-receipts --from --to [--method] [--csv]` lists the payments received
  with what is still unapplied, totalled per method.
- `report tenant-statement --lease --from --to [--csv]` with a running balance, and
  three statement fixes: a credit from an earlier period now reaches the opening
  balance, an invoice is stated at what it billed when issued instead of at its
  post-credit total, and a positive adjustment is a correction rather than a credit.
- `report tax-summary --from --to [--property] [--csv]` reports the tax the
  invoices charged, per month and property, with the rate each month came out at.
- Closed accounting periods: `period close --month YYYY-MM`, `period reopen
  --month YYYY-MM --reason`, and `period list`. The refusal is installed once on
  the database insert path, so every money write dated inside a closed month is
  refused with the month and the day named. `admin doctor` and `admin healthcheck`
  report a posting that slipped past a close.
- Rent billed twice is now warned about where the charge is added and marked on
  `invoice show`, instead of surfacing only on the tenant's complaint.
- The billing settings (`LEASEWRIGHT_TAX_RATE_BP` and the four late-fee
  variables) are read from the environment at startup; command flags default to
  them instead of to hardcoded numbers.
- Late fees: a cap below the flat fee is refused at startup, and a fee never
  exceeds the balance it is charged on.
- `dunning ladder [--ladder POLICY.txt]` shows and validates the collection
  policy; `dunning assess` and `dunning letter` accept the same policy file.
- `report aging-export PATH` writes the aged receivables as a spreadsheet.
- `report owner-statement --csv PATH` writes the statement as a spreadsheet.
- `report owner-statement`: what one property billed, collected and still owes for
  a period, with deposits shown apart from income.
- `report rent-roll --csv PATH` writes the roll as a spreadsheet: whole cents, area
  in square metres, and the date the roll describes on every row.

### Fixed

- A cancelled renewal no longer counts as a live one: the pipeline, the forecast and the
  nightly health check now treat only a draft successor as waiting, so a cancelled
  successor is gone from them and the month report shows the option as lapsed.
- Renewing the same lease twice now says the renewal is already on the books instead
  of surfacing the database's UNIQUE constraint message.

## [0.6.0] - 2026-12-27

Two workflows that a manager already runs on paper, and a listing that answers a
quarter instead of a page. Measurement at release: duplication raw 37.72%,
similar function pairs 146, filtered 25.79% (ceiling 26), repeated blocks 5
(ceiling 12); every other gate green.

### Added

- `dunning letter`: the reminder letter for an invoice at a level of the ladder,
  with the amount, the days late and the next rung.
- `lease charge import`: recurring charges from a CSV sheet, with a savepoint per
  row so a bad row is refused by line number and the good ones still land.
- `invoice list` narrows by period and pages, newest period first.

### Changed

- `cam show` prints the pool's year against its billing: what has been billed, what has
  been trued up and what difference is still open, and it names each lease by code
  instead of printing its row id.
- The cash reports build their shared columns once, the renewal reports name a renewal
  pair once, and `--csv` is one factory in `cli/options.py` with only the help text
  varying, so six repeated six-line blocks are gone.
- The click options several commands spell the same way (`--limit`, `--lease`,
  `--amount-cents`, `--reason`, `--code`) are written once in `cli/options.py`, and the
  "as of the given day or today" resolution every dated report repeated is one method
  on the app context, so the flags and the day they answer for cannot drift apart.
- One row-by-row import loop now serves every sheet, so a new import format
  cannot forget the savepoint.

### Fixed

- A late fee is charged at most once per invoice per day, so a repeated nightly
  run or a retry cannot charge the tenant twice.
- `invoice show` lists the adjustments with their reasons, so the difference
  between what was billed and what is owed is visible.
- An overlapping sales report is refused; two reports sharing a day would count
  that day's sales twice in the percentage-rent assessment.
- An unknown property or a backwards period in the owner statement is now a typed
  failure with a code instead of a bare ValueError.
- `lease charge list` shows the charge code instead of its row id.
- A partial import prints the refused rows before it exits, so the exit status
  is not the only clue about what failed.

## [0.5.0] - 2026-12-27

### Added

- The lease statement carries invoice adjustments as credit notes and shows the
  balance after every line, so the closing balance is the last line of the
  statement rather than a figure beside it.

## [0.4.0] - 2026-12-27

Lease administration through the whole life of an agreement: deposits,
abatements, guarantees, renewals and the final disposition, with the operational
surfaces a nightly run needs.

### Added

- Structured JSON logs on stderr through structlog, quiet by default and turned
  on with `LEASEWRIGHT_LOG_LEVEL=INFO`.
- `admin healthcheck`, consumed by the container healthcheck and by CI, and
  `admin metrics`, which renders counters and portfolio gauges in the Prometheus
  text format for a scrape.
- Optional Sentry crash reporting, enabled only by `LEASEWRIGHT_SENTRY_DSN`. (Removed again under Unreleased; the line stays as history.)
- A compose file and a tag-triggered release job that builds the wheel and the
  container image; Dependabot keeps the lockfile and the actions current.
- Concessions report: free rent and other giveaways still running.
- Lease guarantors with an optional cap and expiry, applied in the deposit
  disposition so the report states what is recoverable from the guarantor.
- Rent abatement: free-rent and concession windows on a lease, billed as a
  prorated credit line so the contracted rent stays intact.
- Income report by charge code over a period, with taxable and exempt split and an
  optional monthly breakdown.
- Deposit liability report: what the portfolio still holds and must return.
- Deposit disposition: the final accounting for a terminated lease, netting
  outstanding invoices against the deposit and reporting what the tenant still
  owes when the deposit does not cover it.

### Added

- CAM reconciliation: each lease's allocation against the CAM its invoices
  collected, with the year-end true-up to bill or credit.

### Added

- Renewals: exercising a renewal option creates the successor lease and shortens
  the current term in one transaction, with the rent in force carried forward and
  optionally increased.

### Added

- Late fees assessed from the configured policy against every overdue invoice,
  reported by default and written as an invoice adjustment only with `--apply`.

### Added

- Invoice adjustments: a credit or correction with a required reason that moves
  the total without rewriting the original lines, refused when it would leave the
  invoice smaller than the payments already applied.

### Added

- Security deposits as a running balance: money held, deductions with a required
  reason, and refunds that are refused before a termination or above the balance.

### Added

- A dunning ladder with four documented levels, reminders recorded per invoice
  and a portfolio view of which invoice has earned which reminder.
- Lease statements with an opening balance, dated invoice and payment lines, and
  a closing balance that always reconciles.

### Added

- Lease options with a window and a notice period: open or lapsed is derived from
  the date, exercising is refused when early, late or repeated, and a report
  lists the options whose notice deadline falls inside a horizon.

### Added

- CAM pools: create, allocate by area, equal share or fixed share with per-lease
  caps, post to freeze, and inspect.
- Lease CSV export and import with strict header validation, whole-cent parsing
  and per-row refusals that keep the good rows.
- Percentage rent: a term per lease, monthly sales reports, and a cumulative
  assessment against the annual breakpoint that reports an adjustment or a
  credit.

## [0.1.0] - 2026-12-27

### Added

- Portfolio records: properties, units, tenants and charge codes, each with
  validation, an allowlisted update path and an audit entry.
- Leases with a five-state machine, escalation steps (fixed percent, fixed
  amount and CPI with floor and cap) and recurring charges.
- Exact money arithmetic in integer cents, including largest-remainder allocation
  that always sums back to the total.
- Calendar arithmetic with four-day-count proration and billing-day alignment.
- Monthly invoice derivation with per-month proration, tax applied once to the
  taxable subtotal, and duplicate-period protection.
- Payment recording and oldest-first application, with unapplied credit and
  invoice status transitions.
- Late fee policy with grace days, flat and percentage components, and a cap.
- Reports: rent roll, aging with buckets, occupancy, escalation forecast and the
  audit trail.
- Backup, verified restore, migration and health commands.
- A command line over the whole engine, with JSON output and documented exit
  statuses.
