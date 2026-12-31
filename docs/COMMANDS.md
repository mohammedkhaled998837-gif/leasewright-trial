# Command reference

Every command accepts the global options `--db`, `--actor` and `--json`, and the
global `--version`. Options below are listed with their defaults.

Exit statuses are `0` answered, `1` negative or partial, `2` unusable input.
A refused command prints `error: <CODE>: <message>` on stderr, or a JSON body
with the same code on stderr when `--json` is set.

## property

```bash
leasewright property create --code CODE --name NAME --street STREET --city CITY --country-code CC [--region R] [--postal-code P] [--currency USD] [--timezone UTC] [--fiscal-year-start-month 1]
leasewright property list [--limit 100] [--offset 0] [--csv PATH]
leasewright property show CODE
leasewright property update PROPERTY_ID [--name N] [--street S] [--city C] [--region R] [--postal-code P]
```

## unit

```bash
leasewright unit create --property PROPERTY_CODE --code CODE --area-milli-sqm N --market-rent-cents N [--name N] [--floor F] [--status vacant]
leasewright unit list [--property PROPERTY_CODE] [--status STATUS] [--limit 100] [--csv PATH]
leasewright unit update UNIT_ID [--status STATUS] [--market-rent-cents N] [--name N]
```

Areas are thousandths of a square metre: 125.5 sqm is `125500`.

## party

```bash
leasewright party create --code CODE --legal-name NAME [--contact-name N] [--email E] [--phone P] [--tax-id T]
leasewright party update --code CODE [--legal-name TEXT] [--contact-name TEXT] [--email TEXT] [--phone TEXT] [--tax-id TEXT]
leasewright party list [--limit 100]
```

## charge-code

```bash
leasewright charge-code create --code CODE --name NAME --kind KIND [--allocation-basis area] [--taxable]
leasewright charge-code update --code CODE [--name TEXT] [--taxable|--exempt] [--allocation BASIS]
leasewright charge-code list [--csv PATH]
```

`--kind` is one of `rent`, `cam`, `tax`, `insurance`, `utility`,
`percentage_rent`, `fee`, `other`. Exactly one `rent` code must exist before a
lease can be billed.

## lease

```bash
leasewright lease create --code CODE --property PROPERTY_CODE --unit UNIT_CODE --tenant TENANT_CODE --start YYYY-MM-DD --base-rent-cents N [--end YYYY-MM-DD] [--proration actual_actual] [--billing-day 1] [--deposit-cents 0] [--notice-days 0]
leasewright lease list [--status STATUS] [--property PROPERTY_CODE] [--limit 100] [--csv PATH]
leasewright lease abstract CODE [--out PATH]
leasewright lease show CODE
leasewright lease update LEASE_CODE [--base-rent-cents N] [--end YYYY-MM-DD] [--billing-day N] [--deposit-cents N] [--notice-days N]
leasewright lease activate CODE
leasewright lease holdover CODE
leasewright lease terminate CODE --on YYYY-MM-DD --reason TEXT
leasewright lease expire-sweep
```

`--proration` is one of `actual_actual`, `actual_30`, `thirty_360`. States move
`draft` to `active`, and `active` or `holdover` to `expired` or `terminated`;
every other move is refused with `E_RULE_VIOLATION`.

### lease option

```bash
leasewright lease option add LEASE_CODE --kind KIND --from YYYY-MM-DD --to YYYY-MM-DD [--notice-days 0]
leasewright lease option list LEASE_CODE [--csv PATH]
leasewright lease option exercise OPTION_ID --on YYYY-MM-DD
leasewright lease option lapse OPTION_ID
```

`--kind` is `renewal`, `early_termination` or `purchase`. The notice deadline is
the window end minus the notice days. Exercising before the window opens, after
the deadline, or twice is refused.

### lease disposition

```bash
leasewright lease disposition LEASE_CODE [--apply] [--on YYYY-MM-DD] LEASE_CODE
```

Final accounting for a terminated lease: what is still owed on invoices, what the
deposit holds, what was deducted, and the refund that follows. When the arrears
exceed the deposit the refund is negative and the report states what the tenant
still owes.

### lease abatement add / list / remove

```bash
leasewright lease abatement add LEASE_CODE --from 2026-02-01 --to 2026-02-28 --percent 100 --reason "fit-out"
leasewright lease abatement list LEASE_CODE
leasewright lease abatement remove ABATEMENT_ID
```

Free rent and concessions. The rent schedule is left alone; the abatement is a
credit line on the invoice for the days it covers, prorated on the lease's own
basis, so a rent roll still shows the contracted rent.

### lease guarantor add / list / remove

```bash
leasewright lease guarantor add LEASE_CODE --party PARTY_CODE [--cap-cents 5000000] [--expires 2027-12-31]
leasewright lease guarantor list LEASE_CODE [--csv PATH]
leasewright lease guarantor remove GUARANTOR_ID
```

Who stands behind a lease. The guarantee may be capped and may expire; the
disposition applies both, so it reports what the guarantor actually covers
rather than the gross arrears.

### lease renew

```bash
leasewright lease renew-cancel SUCCESSOR_CODE --reason TEXT
leasewright lease renew LEASE_CODE --on YYYY-MM-DD --end YYYY-MM-DD [--bump-bp 0] [--option OPTION_ID] [--carry-charges] [--carry-escalations] [--carry-abatements]
```

Exercising a renewal creates the successor lease and shortens the current term in
one transaction. The successor starts the day after the current term and carries
the rent in force on the last day, grown by `--bump-bp`. The option is exercised
only when `--option` names it; the successor still goes through the overlap check.

`lease renew-cancel` undoes a renewal the tenant never took up: the draft successor is
closed with the reason on the record, the option returns to open, and the predecessor's
end date is restored from what the renewal recorded it was. It is refused once the
successor has billed, because by then cancelling is a credit, not a cancellation.

`--carry-charges` copies the old lease's recurring charges onto the successor: a CAM
pool, a parking charge or a service fee sits on the lease, not on the tenant, so a
renewal that copies only the base rent bills less than the lease it replaced. A charge
that ended before the new term is not carried, and one that started earlier starts with
the term. `--carry-escalations` copies the steps dated inside the new term, never the
ones already reflected in the rent the successor starts from. `--carry-abatements`
copies a concession window that runs into the new term, clipped to it. The command
prints how many of each it carried, and `report renewal-gaps` shows the same three
counts from the other side.

### lease deposit

```bash
leasewright lease deposit hold LEASE_CODE --amount-cents N --on YYYY-MM-DD
leasewright lease deposit deduct LEASE_CODE --amount-cents N --on YYYY-MM-DD --reason TEXT
leasewright lease deposit refund LEASE_CODE --amount-cents N --on YYYY-MM-DD
leasewright lease deposit show LEASE_CODE
```

A deposit never touches an invoice: it is a balance with three kinds of movement.
A deduction must name its reason, a movement cannot exceed the balance, and a
refund is only allowed once the lease is terminated and not before that date.

### lease percentage-rent

```bash
leasewright lease percentage-rent set LEASE_CODE --breakpoint-cents N --rate-bp N [--year-start-month 1]
leasewright lease percentage-rent report LEASE_CODE --from YYYY-MM-DD --to YYYY-MM-DD --sales-cents N
leasewright lease percentage-rent correct-sales LEASE_CODE --from YYYY-MM-DD --to YYYY-MM-DD --sales-cents N --reason TEXT
leasewright lease percentage-rent portfolio [--as-of YYYY-MM-DD] [--csv PATH]
leasewright lease percentage-rent bill LEASE_CODE [--day YYYY-MM-DD] [--apply] [--tax-rate-bp N]
leasewright lease percentage-rent assess LEASE_CODE [--day YYYY-MM-DD]
```

Percentage rent is assessed on the cumulative sales of a lease year against the
annual breakpoint, and the assessment reports the adjustment against what has
already been billed. A new bill needs a tax rate when its charge code is taxable: from
`--tax-rate-bp`, the lease or `$LEASEWRIGHT_TAX_RATE_BP`. A downward revision produces a credit rather than a silent
zero. `--rate-bp` is basis points, so 6% is `600`.

`bill --apply` raises one invoice per lease year, numbered with the year's first month and `-PR`,
and later reassessments adjust that invoice. The bill counts on the day it is raised; `--day` only
chooses the lease year. When audited sales differ from the figure filed, `correct-sales` replaces it
for exactly the same period, and the next `bill --apply` bills or credits the difference on that
day. `portfolio --as-of` keeps showing what was known on its day. If the bill is already paid, take
the payment off first with `payment unapply`, bill, and then `payment apply` it again.

### lease export and import

```bash
leasewright lease export TARGET_CSV
leasewright lease import SOURCE_CSV
```

The CSV columns are `code`, `property_code`, `unit_code`, `tenant_code`,
`start_date`, `end_date`, `base_rent_cents`, `deposit_cents`, `billing_day`,
`proration`, `notice_days`. `*_cents` columns hold whole cents, not decimal
amounts, so the export round-trips exactly. An unknown or missing column refuses
the whole file; a bad row is reported with its row number and error code while
the good rows are kept.

## lease escalation

```bash
leasewright lease escalation add LEASE_CODE --effective YYYY-MM-DD --kind KIND [--percent-bp N] [--amount-cents N] [--floor-bp N] [--cap-bp N] [--note TEXT]
leasewright lease escalation list LEASE_CODE [--csv PATH]
leasewright lease escalation remove ESCALATION_ID
```

`--kind` is `fixed_percent`, `fixed_amount` or `cpi`. A fixed percent step takes
basis points, so 3% is `--percent-bp 300`. A CPI step takes the index reading
from the report layer and applies its floor and cap.

## lease charge

```bash
leasewright lease charge add LEASE_CODE --charge-code CODE --amount-cents N --frequency FREQ --start YYYY-MM-DD [--end YYYY-MM-DD]
leasewright lease charge list LEASE_CODE [--csv PATH]
leasewright lease charge end LEASE_CODE --charge-code CODE --on YYYY-MM-DD
leasewright lease charge revise LEASE_CODE --charge-code CODE --amount-cents N --on YYYY-MM-DD
```

`--frequency` is `monthly`, `quarterly`, `annual` or `one_off`. A quarterly or
annual charge bills once per cycle, in the period that starts it.

## invoice

```bash
leasewright invoice generate --lease LEASE_CODE [--day YYYY-MM-DD] [--tax-rate-bp 0] [--due-days 30]
leasewright invoice preview [--day YYYY-MM-DD] [--tax-rate-bp N] [--due-days N] [--csv PATH]
leasewright invoice generate-all [--day YYYY-MM-DD] [--tax-rate-bp 0] [--due-days 30] [--property PROPERTY_CODE]
leasewright invoice adjust NUMBER --amount-cents N [--taxable|--exempt] --reason TEXT
leasewright invoice write-off NUMBER --amount-cents N --reason TEXT
leasewright invoice write-off-reverse NUMBER --reason TEXT
leasewright invoice credit-note NUMBER --amount-cents N --reason TEXT
leasewright invoice late-fees [--grace-days 5] [--percent-bp 0] [--flat-cents 0] [--cap-cents N] [--apply/--no-apply]
leasewright invoice issue NUMBER
leasewright invoice issue-all [--property PROPERTY_CODE]
leasewright invoice void NUMBER
leasewright invoice list [--lease LEASE_CODE] [--property PROPERTY_CODE] [--status STATUS] [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--limit 100] [--offset 0]
leasewright invoice show NUMBER
```

`report rent-roll --csv roll.csv` writes the same roll as a spreadsheet, with
amounts in whole cents, the area in square metres and the date the roll describes
on every row.

`--tax-rate-bp` is basis points, so 20% is `--tax-rate-bp 2000`. Tax applies once
to the taxable subtotal. The rent code sets the tax flag for both rent and
its abatement. A replacement retains the first bill's tax flags and rate.
Credits reverse the original tax on the day the credit is made.

For a first monthly bill, `--billing-day` sets the issue day in the service month,
bounded by the first day covered and the last calendar day of that month. The
due interval runs from that date. A termination includes the last day of rent.
The unit becomes vacant at handback, and the first empty day is the next day.

`invoice list` returns the newest period first, and its
`--from`/`--to` bounds compare against the period an invoice covers rather than
the day it was raised.

`invoice generate` writes a draft. A draft is not billed yet, so no money report counts it
and the tenant's statement does not show it. Both start with `invoice issue`. `report
invoice-unissued` lists the drafts, and `report close-check` and `cam reconcile` say when
one is waiting.

`invoice adjust` moves the total without touching the lines, and a reason is required. An
added amount is before tax. On a bill that charged tax, `--taxable` adds the tax at that
bill's own rate on top and `--exempt` adds none; one of the two is required. A negative
amount is a credit and includes its tax. An adjustment is refused if it would take the
invoice below zero or below what has already been paid. `invoice credit-note` credits a tenant: it takes a positive amount, stores it as a
negative adjustment with its reason, and refuses anything that would take the
invoice below zero or below what has already been paid. The credit appears on
`invoice show` and as its own line on the tenant statement.

`invoice write-off` records a debt that will not be collected. It is not a credit note:
the bill keeps what it billed and the income report still shows the rent as earned, while
the amount leaves what is owed. It takes a positive amount, needs a reason, refuses an
invoice that is void or still a draft and refuses more than is outstanding. It is dated the
day it is typed, so it can write off a bill of a closed period but never lands inside one. `leasewright report bad-debt --from YYYY-MM-DD --to YYYY-MM-DD [--by-property] [--by-tenant] [--by-reason] [--by-month] [--csv PATH]`
lists what was written off and what was recovered in a window, each as its own dated movement
with its invoice, lease, tenant and reason, then the total written off, the total recovered
and the net loss; `--csv` writes the same movements to a spreadsheet.
`invoice write-off-reverse` puts the debt back when the money turns up: the write-off row
is marked reversed with its reason rather than deleted, so the loss and its recovery both
stay in the history, and it is refused when the invoice carries no live write-off.

A void, a credit note, a bounced payment, a refund and a write-off each count on their own
day. The month of the original bill keeps its figures and the correction stands in the month
it was made. Money dated after today is refused.

`invoice late-fees` assesses the policy against every overdue
invoice; it reports by default and only writes the fees with `--apply`. `invoice generate-all` reports a partial result with
`E_PARTIAL_RESULT` when some leases are refused.

The late-fee policy can be set once in the environment instead of on every call:
`LEASEWRIGHT_LATE_FEE_GRACE_DAYS`, `LEASEWRIGHT_LATE_FEE_BP`,
`LEASEWRIGHT_LATE_FEE_FLAT_CENTS` and `LEASEWRIGHT_LATE_FEE_CAP_CENTS`, plus
`LEASEWRIGHT_TAX_RATE_BP` for tax. A flag still wins when it is passed. The fee
starts the day after the grace period ends, the flat fee and the percentage are
charged together, the cap limits their sum, and a fee never exceeds the balance it
is charged on. A cap below the flat fee is refused when the settings load.

A lease that carries a base rent can still take a recurring charge whose code is a
rent code; portfolios do it on purpose. Leasewright does not refuse it, but it does
not hide it either: `lease charge add` prints and logs a warning, and
`invoice show` marks the offending line with a `note` column plus a warning under
the lines, so whoever reviews the invoice sees it and not only whoever added the
charge. The JSON payload carries `warning` on the charge and `doubled_rent_lines`
on the invoice.

## period

```bash
leasewright period close --month YYYY-MM [--note TEXT]
leasewright period reopen --month YYYY-MM --reason TEXT
leasewright period list [--csv PATH]
```

Closing a month refuses every posting dated inside it: invoices, invoice lines,
adjustments, payments, applications, late fees and dunning events. The refusal is
installed once on the database insert path, so a money path added later inherits it
instead of having to remember it, and the refusal names both the day and the month.
Reopening needs a reason and is recorded with who did it. `admin doctor` reports a
month where money moved after it was closed.

## payment

```bash
leasewright payment record --lease LEASE_CODE --received-on YYYY-MM-DD --amount-cents N [--method bank_transfer] [--reference TEXT] [--apply/--no-apply]
leasewright payment apply PAYMENT_ID
leasewright payment applications PAYMENT_ID [--csv PATH]
leasewright payment unapply APPLICATION_ID --reason TEXT
leasewright payment refund PAYMENT_ID --amount-cents N --reason TEXT
leasewright payment reverse PAYMENT_ID --reason TEXT [--applied-on YYYY-MM-DD]
leasewright payment list [--lease LEASE_CODE] [--method METHOD] [--limit 100] [--csv PATH]
```

Payments apply oldest due date first. Anything left over stays on the payment as
unapplied credit. `payment reverse` takes a payment back when a cheque bounces or a
transfer is returned: its applications are removed, every invoice it paid goes back
to what its remaining payments say it is, and the reason is recorded. A reversed
payment no longer counts in the cash reports or the tenant statement.

## cam

```bash
leasewright cam create --property PROPERTY_CODE --year 2026 --name NAME --total-cents N [--budget-cents N]
leasewright cam allocate POOL_ID [--as-of YYYY-MM-DD] [--basis area]
leasewright cam post POOL_ID
leasewright cam show POOL_ID
leasewright cam true-ups [--pool POOL_ID] [--lease LEASE_CODE]
leasewright cam budget --property PROPERTY_CODE --year 2026 --name NAME --budget-cents N --reason TEXT
leasewright cam estimates --property PROPERTY_CODE --year 2026 --month YYYY-MM [--charge-code CAM] [--apply]
leasewright cam variance --property PROPERTY_CODE --year 2026
leasewright cam year --property PROPERTY_CODE --year YYYY [--csv PATH]
leasewright cam close POOL_ID [--note TEXT]
leasewright cam true-up POOL_ID [--apply] [--tax-rate-bp N]
leasewright cam reconcile POOL_ID
leasewright cam list [--property PROPERTY_CODE] [--csv PATH]
```

`--basis` is `area`, `equal` or `fixed_share`. When omitted, allocation and
monthly estimates use the basis on the CAM charge code, defaulting to area.
The pool year begins in the property's fiscal start month in the named year.
For example, an October start for 2026 covers October 2026 through September 2027.
Allocation spreads the pool across
the leases in force on the date, honours per-lease caps by redistributing the
excess, and reports anything no lease could take as unallocated. A posted pool
cannot be re-allocated. `cam true-ups [--pool] [--lease]` is the record of what has already been trued up, with
the invoice each difference landed on. One of the two flags is required: the history of
everything is not a question anyone asks.

`cam year --property --year` answers the question a manager closing a year actually
asks: every pool the property carried that year, what each billed, what was trued up and
what is still open, with the totals underneath.

`cam show POOL_ID` prints the pool, how much of its year has been billed and trued up, the
open difference, and each lease's allocation by lease code rather than by row id.

`cam close POOL_ID [--note]` finishes a pool's year: no more allocation, posting or
true-up on it. It is refused while any lease still carries a difference, because closing
says the year is done and an unbilled difference says it is not.

`cam true-up POOL_ID [--apply]` takes the difference the reconciliation found and puts it
on the lease's last CAM invoice for the pool's fiscal year. A positive amount bills the
shortfall and a negative amount credits the overpayment. A credit larger than the charge on
that invoice goes on to the one before it. A payment the smaller bill no longer needs goes
back to the unapplied balance, to be applied again or refunded. If the lease had no estimate,
the command issues a separate bill today using the configured CAM code, even after
handback. That bill belongs to this pool alone. Its tax rate is `--tax-rate-bp`, then the
lease's rate, then `$LEASEWRIGHT_TAX_RATE_BP`. When a taxable code finds none, the preview
says so and `--apply` is refused until a rate is given; `--tax-rate-bp 0` means no tax. A
correction of an earlier bill keeps that bill's own rate. Without `--apply` it previews the result. An
applied true-up is recorded, so the reconciliation reads zero afterwards instead of
asking for the same money twice.

`cam reconcile` compares each lease's allocation with the
CAM its issued invoices billed and reports the true-up: positive to bill,
negative to credit. A CAM bill of the year that is still a draft is named and not counted,
and it has to be issued or voided before the year is settled or closed. In JSON, `true_up_cents` is the outstanding difference and
`applied_cents` is the amount already posted.

`cam estimates` bills each lease its share of one month of the pool's budget: the budget over twelve, split using the CAM allocation basis, one lease charge per lease for that month, and `--apply` writes them so the next invoice carries the CAM estimate. `cam budget` revises what a pool is expected to cost and records the reason with the previous figure; it refuses a negative budget and a closed pool, because a closed year keeps the budget it was measured against. `cam variance` puts each pool of one property and year against the budget it was set: what it
was budgeted, what it cost, the gap in money and in per cent, where a negative gap means the
year cost more than planned. A pool created without `--budget-cents` reports no variance
rather than a zero one, because an unknown budget is not a hundred per cent overspend.

## dunning

```bash
leasewright dunning assess [--as-of YYYY-MM-DD]
leasewright dunning record INVOICE_NUMBER --level N --on YYYY-MM-DD [--note TEXT]
leasewright dunning history INVOICE_NUMBER
leasewright dunning statement --lease LEASE_CODE --from YYYY-MM-DD --to YYYY-MM-DD
```

`--ladder POLICY.txt` reads the ladder from a manager's own policy file, one step
per line: the days past due then the label. Blank lines and `#` comments are
ignored and levels are numbered by position, so a hand-typed number cannot
disagree with the order. `dunning ladder [--ladder POLICY.txt]` shows the ladder in
force and refuses a malformed one before anything is chased; `dunning assess` and
`dunning letter` take the same file.

Without a file the ladder has four levels: reminder at 1 day past due, second reminder at 15,
formal notice at 30 and final notice at 60. `assess` reports the level each
overdue invoice has earned against the level recorded, and only the ones that
The statement lists invoices, payments and credit notes in date order with the
balance after each line, so the closing balance is the last line rather than a
number the reader has to trust. A statement's opening balance plus its billed
amount minus its payments always equals its closing balance.

## report

```bash
leasewright report ledger --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-month] [--by-status] [--by-account] [--csv PATH]
leasewright report deposit-gap [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--short-only] [--by-property] [--by-tenant] [--by-band] [--csv PATH]
leasewright report deposit-interest [--as-of YYYY-MM-DD] [--rate-bp N] [--property PROPERTY_CODE] [--by-property] [--by-age] [--by-band] [--by-tenant] [--by-quarter] [--by-year] [--csv PATH]
leasewright report deposit-movements --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-tenant] [--by-property] [--by-month] [--csv PATH]
leasewright report scorecard [--as-of YYYY-MM-DD] [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--property PROPERTY_CODE] [--watch-only] [--by-property] [--by-concerns] [--by-state] [--csv PATH]
leasewright report coverage [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--thin-only] [--by-tenant] [--by-band] [--by-property] [--csv PATH]
leasewright report rent-yield [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report tenancy-length [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report vacancy-cost --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report bad-debt-rate --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report renewal-capture --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report tenant-concentration [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report deposit-runway [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report cam-burden [--year YYYY] [--property PROPERTY_CODE] [--csv PATH]
leasewright report cost-ratio --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report notice-compliance --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report escalation-gap [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report arrears-intensity [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report write-off-recovery --from YYYY-MM-DD --to YYYY-MM-DD [--csv PATH]
leasewright report billing-lag --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report fee-yield --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report refund-lag --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report rent-free-value [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report tenant-value [--property PROPERTY_CODE] [--csv PATH]
leasewright report guarantee-cover [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report cam-spread [--year YYYY] [--property PROPERTY_CODE] [--csv PATH]
leasewright report deposit-shortfall [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report income-density --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report first-bill [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report charge-idle [--as-of YYYY-MM-DD] [--days 90] [--csv PATH]
leasewright report charge-unposted [--as-of YYYY-MM-DD] [--days 90] [--property PROPERTY_CODE] [--csv PATH]
leasewright report deposit-hold-gap [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report rent-drift [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report invoice-balance [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report payment-balance [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report cam-allocated [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report term-billed [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report charge-vs-line [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report deposit-open [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report cash-before-bill [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report unit-occupancy [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report abatement-billed [--as-of YYYY-MM-DD] [--days 365] [--csv PATH]
leasewright report lease-status-gap [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report lease-overlap [--csv PATH]
leasewright report vacant-since [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report tenant-no-contact [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report rent-per-area [--csv PATH]
leasewright report escalation-unbilled [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report unit-status-drift [--csv PATH]
leasewright report billing-months [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report charge-window-gap [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report guarantee-expiry-gap [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report invoice-unissued [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report cam-budget-gap [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report rent-vs-market [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report escalation-missing [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report notice-vs-term [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report tax-flag-gap [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report refund-open-bills [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report deposit-after-end [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report tax-missing [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report party-contact [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report abatement-stack [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report invoice-zero [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report payment-no-reference [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report cam-lease-cover [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report no-security [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report unit-market-zero [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report adjust-heavy [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report open-ended [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report party-duplicate [--csv PATH]
leasewright report cash-cross-lease [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report correction-rate --from YYYY-MM-DD --to YYYY-MM-DD [--csv PATH]
leasewright report scheduled-growth [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report rent-at-risk [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report insurance-gap [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report notice-exposure [--as-of YYYY-MM-DD] [--within-days 90] [--csv PATH]
leasewright report arrears-velocity [--as-of YYYY-MM-DD] [--csv PATH]
leasewright report provision [--as-of YYYY-MM-DD] [--by-bucket | --by-lease] [--rate-bp BUCKET=BP] [--csv PATH]
leasewright report backlog [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-lease] [--by-expiry] [--csv PATH]
leasewright report collection-days --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-band] [--csv PATH]
leasewright report occupancy-trend [--as-of YYYY-MM-DD] [--months N] [--property PROPERTY_CODE] [--csv PATH]
leasewright report payment-behaviour --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-property] [--by-worst] [--by-band] [--csv PATH]
leasewright report deposit-refund-queue [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-age] [--by-quarter] [--by-year] [--by-band] [--csv PATH]
leasewright report deposit-return [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-month] [--by-tenant] [--by-property] [--by-band] [--csv PATH]
leasewright report unit-vacancy --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-property] [--by-gap] [--by-band] [--csv PATH]
leasewright report guarantee-expiry --from YYYY-MM-DD --to YYYY-MM-DD [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-month] [--by-tenant] [--by-property] [--by-band] [--csv PATH]
leasewright report notice-deadlines [--as-of YYYY-MM-DD] [--within-days 90] [--property PROPERTY_CODE] [--by-property] [--by-month] [--by-band] [--by-tenant] [--csv PATH]
leasewright report notices [--as-of YYYY-MM-DD] [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-month] [--by-quarter] [--csv PATH]
leasewright report adjustments --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-month] [--by-tenant] [--csv PATH]
leasewright report contracted-income [--as-of YYYY-MM-DD] [--months N] [--by-year] [--property PROPERTY_CODE] [--csv PATH]
leasewright report billing-gaps [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-gap] [--csv PATH]
leasewright report cam-true-up-queue [--property PROPERTY_CODE] [--year YYYY] [--by-property] [--by-status] [--by-year] [--by-band] [--csv PATH]
leasewright report cam-recovery [--year YYYY] [--property PROPERTY_CODE] [--by-property] [--by-year] [--unallocated-only] [--by-status] [--by-band] [--csv PATH]
leasewright report close-check --month YYYY-MM [--property PROPERTY_CODE] [--csv PATH]
leasewright report turnover --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-band] [--csv PATH]
leasewright report lease-costs --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-quarter] [--by-year] [--min-billed N] [--csv PATH]
leasewright report revenue-mix --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-property] [--by-month] [--by-quarter] [--by-year] [--csv PATH]
leasewright report register --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--csv PATH]
leasewright report rent-gap [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--under-market-only] [--by-property] [--by-tenant] [--by-band] [--csv PATH]
leasewright report expiry-ladder [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-lease] [--by-month] [--by-tenant] [--by-property] [--csv PATH]
leasewright report exposure [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-cover] [--by-band] [--csv PATH]
leasewright report roll-movement --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-month] [--by-property] [--csv PATH]
leasewright report rent-roll [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--include-vacant] [--by-property] [--by-tenant] [--csv PATH]
leasewright report aging [--as-of YYYY-MM-DD] [--lease LEASE_CODE] [--bucket BUCKET] [--by-tenant] [--by-property] [--by-bucket]
leasewright report occupancy [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--csv PATH]
leasewright report forecast [--as-of YYYY-MM-DD] [--months 12] [--by-month] [--csv PATH]
leasewright report options-expiring [--as-of YYYY-MM-DD] [--within-days 90] [--by-property] [--by-tenant] [--by-kind] [--csv PATH]
leasewright report audit --entity ENTITY --entity-id ID [--csv PATH]
leasewright report audit-trail --from YYYY-MM-DD --to YYYY-MM-DD [--actor ACTOR] [--entity ENTITY] [--action ACTION] [--by-action] [--csv PATH]
leasewright report tax-summary --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-code] [--by-property] [--by-month] [--by-quarter] [--by-year] [--csv TAX_CSV]
leasewright report renewal-pipeline [--as-of YYYY-MM-DD] [--within-days 90] [--stage STAGE] [--by-stage] [--by-tenant] [--csv PATH]
leasewright report renewal-uplift --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-tenant] [--by-property] [--csv PATH]
leasewright report renewal-forecast [--months 12] [--by-property] [--csv PATH]
leasewright report renewals-month --month YYYY-MM [--by-property] [--by-outcome] [--csv PATH]
leasewright report renewal-gaps [--lease LEASE_CODE] [--by-property] [--csv PATH]
leasewright report renewals-pending [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-month] [--csv PATH]
leasewright report unapplied-cash [--as-of YYYY-MM-DD] [--min-age 0] [--by-lease] [--by-property] [--by-method] [--by-quarter] [--by-tenant] [--by-band] [--by-year] [--csv PATH]
leasewright report tenant-ledger --lease LEASE_CODE [--as-of YYYY-MM-DD] [--min-days 0] [--by-bucket] [--by-month] [--csv PATH]
leasewright report escalations --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--by-year] [--by-tenant] [--by-property] [--by-month] [--csv PATH]
leasewright report step-audit [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-code] [--csv PATH]
leasewright report charge-register [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-code] [--by-property] [--by-frequency] [--by-month] [--csv PATH]
leasewright report data-audit [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--high-only] [--csv PATH]
leasewright report insurance-expiry [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-month] [--by-quarter] [--by-band] [--by-code] [--csv PATH]
leasewright report expiring [--as-of YYYY-MM-DD] [--within-days 90] [--property PROPERTY_CODE] [--by-property] [--by-month] [--csv PATH]
leasewright report vacant-units [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-band] [--csv PATH]
leasewright report vacancy --from YYYY-MM-DD --to YYYY-MM-DD [--property PROPERTY_CODE] [--min-days 1] [--by-property] [--by-band] [--open-only] [--csv PATH]
leasewright report late-fees --percent-bp BP [--as-of YYYY-MM-DD] [--grace-days 0] [--min-days 1] [--lease LEASE_CODE] [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--by-month] [--by-quarter] [--by-band] [--csv PATH]
leasewright report holdover [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--min-days 1] [--only-marked] [--by-property] [--by-tenant] [--by-band] [--by-month] [--csv PATH]
leasewright report arrears [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--min-days 0] [--by-property] [--by-tenant] [--by-month] [--by-band] [--aging] [--by-bucket] [--csv ARREARS_CSV]
leasewright report cash-forecast [--as-of YYYY-MM-DD] [--weeks 13] [--property PROPERTY_CODE] [--by-month] [--csv PATH]
leasewright report cash-receipts --from YYYY-MM-DD --to YYYY-MM-DD [--method METHOD] [--property PROPERTY_CODE] [--by-property] [--by-method] [--by-quarter] [--by-year] [--csv RECEIPTS_CSV]
leasewright report tenant-statement --lease LEASE_CODE --from YYYY-MM-DD --to YYYY-MM-DD [--csv STATEMENT_CSV]
leasewright report aging-export AGING_CSV [--as-of YYYY-MM-DD] [--lease LEASE_CODE]
leasewright report rent-roll [--as-of YYYY-MM-DD] --csv ROLL.csv
leasewright report owner-statement --property PROPERTY_CODE --from YYYY-MM-DD --to YYYY-MM-DD [--csv STATEMENT.csv]
```

`report renewal-forecast --months` prices the first months of every successor lease
still waiting to be activated, with the rent each month will bill and the total, and
flags any month already invoiced on that unit. A successor activated on top of invoices
raised for the same months bills the tenant twice.

`report renewals-month --month YYYY-MM` is the month after the fact: every renewal
exercised in it with the successor it produced, then every option whose notice deadline
fell in it and was never taken. A lapse is not an error - the tenant may be leaving - but
it is a decision the month took by default, and this is where it stays readable.

`report renewal-gaps` compares each successor lease with the lease it replaced and
lists what it did not inherit: a recurring charge still running, an escalation still to
come, an abatement that ran past the old term. The successor is created from the old
rent and terms, but these hang off the lease as separate rows, so a renewal could drop
them without anything saying so.

`report renewal-pipeline` puts both halves of a renewal in one list: the options whose
notice deadline falls inside the horizon (stage `decide`, with the deadline and days
left) and the renewals already exercised whose successor is not running (stage
`waiting`, or `late` once the successor's start date has passed). It is the report to
read when a month turns over, because a renewal is lost between the two stages rather
than inside either one.

`report renewals-pending` lists the renewals already exercised whose successor lease
is still draft, with the successor's start date and a late flag for one whose start
date has passed without being activated. A tenant in that queue stops being billed the
day the old term ends, so this is the report to read before a month turns over.

`report cash` and `report owner-statement` show the uncollected amount including
tax. The calculation adds net tax to net charges, then subtracts write-offs and
cash applied in the same window. The register closes each monthly row at that
month's end and calculates its outstanding total at the end of the whole window.

`report cam-recovery` applies the fraction paid on each invoice to that invoice's
pre-tax CAM charges. A fully settled mixed bill therefore recovers exactly the
CAM amount, even when it also contains rent and tax.

`report unapplied-cash` lists every payment still holding money that was never put
against an invoice, with its age, so the queue that makes a settled tenant look
overdue is visible and can be cleared.

`report tenant-ledger` is the page a credit controller keeps open: every open invoice
on one lease with its age, its bucket, what is paid, what is owed, and the last
reminder sent with its level. An invoice with nothing left to pay drops off it.

Every report with a per-property summary takes `--csv` with it: the summary is written to the
file as three columns - the key, how many rows it covers, and the total - so a summary is not
the one thing that cannot leave the terminal.

`report late-fees` is the interest on overdue invoices, computed from the rate the lease
states (`--percent-bp` a month) after a grace period. Only whole months are charged, rounded
down, so the number is one a tenant can check against their lease; the command never invents a
rate, so no rate means no fee.

`report vacancy` is what a rent roll cannot show: the days each unit stood empty between
one tenancy and the next, with the lease that ended and the one that followed, clipped to the
window asked about. It is the number that explains a fall in income the roll still looks fine
against.

`report holdover` is the other side of `report expiring`: the leases whose end date is already
behind the day being asked about and that nobody has expired or terminated, so the tenant is
still in the space. It shows how many days over the term the tenancy has run, whether the
lease was moved into holdover or just ran on, the notice deadline it has passed, and what the
tenant still owes, which is the money at risk if they leave without notice.

`report expiring` lists the running leases whose term ends inside the window with
the notice deadline (the end date less the lease's notice days) and whether an
option is still open, which is the report that stops a tenancy rolling over by
nobody noticing.

`report arrears` cuts the other way from aging: one line per lease with the total
owed, how many invoices are open, how late the oldest unpaid one is, and when the
tenant last paid (or `never`), oldest arrears first with a total at the foot.

`report cash-receipts` lists every payment received in the window with its lease,
method and reference, how much of it is still unapplied, and a total per method, so
the bank side ties to the rows. A payment that arrived and has not been applied is
money the portfolio holds and has not allocated.

`report tenant-statement` lists every invoice, payment, credit note, write-off and
refund for one lease in date order with the balance after each line, and closes on what
the tenant owes: opening plus billed, less paid, less credited, less written off, plus
refunded, equals closing, always. An invoice is shown at what it said when it was issued
and each credit note, write-off and refund appears on its own dated line with its reason,
so none of them is hidden inside an invoice total.

`report tax-summary` files the tax the invoices actually charged, per month and per
property, with the rate each month came out at. It reads the invoice totals rather
than recomputing from the current rate, so a rate that changed in July does not
rewrite January. The taxable base comes from the invoice lines. A void or a credit note
is taken off in the month it was made, so a month already filed keeps its tax.

Reports are read-only and need no actor. `report aging-export` writes the aged
receivables as a spreadsheet: one row per open invoice with its due date, days
late, bucket and outstanding cents, so a collections call can sort by whichever
column it needs.

## admin

```bash
leasewright admin migrate
leasewright admin backup TARGET_PATH
leasewright admin verify-backup SOURCE_PATH
leasewright admin restore SOURCE_PATH
leasewright admin doctor
```

`backup` refuses to overwrite an existing file. `restore` verifies the source
first and keeps the previous database as `<target>.pre-restore`.

`admin metrics` prints the counters the work itself bumps, as a table or as the
text format a Prometheus scraper reads. `admin errors` reads the journal an
unexpected crash writes to, which is also what the health check looks at.

## admin cpi

```bash
leasewright admin cpi record --effective 2027-01-01 --change-bp 340 --source "BLS CPI-U"
leasewright admin cpi record --effective 2027-01-01 --change-bp 350 --replace
leasewright admin cpi list [--csv PATH]
```

A lease that escalates with an index is billed from the reading recorded against
the date the step takes effect. One reading per date: recording the same change
twice is the same reading, so a repeated job is harmless, and a different number
for a date that already has one is refused unless `--replace` says a published
figure is being corrected. A CPI step with no reading is refused by name, rather
than billed at zero - which would quietly keep last year's rent.

## report cash

```bash
leasewright report cash --property P1 --from 2026-01-01 --to 2026-01-31
```

One answer to "where does this property stand for the period": what it billed, the credits
against it, the net, what was collected, what is still uncollected, what was paid to the
owner and what is still undistributed, the deposits being held and the arrears to date. Every
figure is read from the owner statement for the same window, so the summary cannot disagree
with the report it summarises.

## owner

```bash
leasewright owner preview --start YYYY-MM-DD --end YYYY-MM-DD [--property PROPERTY_CODE] [--management-fee-bp N] [--reserve-cents N] [--csv PATH]
leasewright owner distribute --property P1 --start 2026-01-01 --end 2026-01-31 --management-fee-bp 500 --reserve-cents 10000
leasewright owner reverse DISTRIBUTION_ID --reason "sent to the wrong account"
leasewright owner list --property P1
leasewright owner export --path distributions.csv --property P1
```

`owner distribute` pays the owner what the period collected, less the management fee (basis
points of that collected cash) and the reserve held back for the property. It is derived
from the property's own statement, so the three numbers on the record are the three the
statement shows. One live distribution per property per period: a second one is refused
until the first is reversed, and a reversal keeps the row, the reason and who did it. A
distribution can never exceed what the period collected.

## The rest of the surface

These commands exist and are documented here for the first time; each one is covered by a
test that runs it through the parser.

```bash
leasewright lease charge import LEASE_CODE --path FILE
leasewright dunning letter --invoice NUMBER --level 2 --as-of 2026-03-01
leasewright dunning ladder [--csv PATH]
leasewright report income --start 2026-01-01 --end 2026-03-31
leasewright report concessions [--as-of YYYY-MM-DD] [--property PROPERTY_CODE] [--by-property] [--by-tenant] [--csv PATH]
leasewright report deposits [--lease LEASE_CODE] [--by-property] [--by-tenant] [--csv PATH]
leasewright admin healthcheck
leasewright admin metrics --format prometheus
leasewright admin errors --limit 20
```

`lease charge import` reads a lease's recurring charges from a spreadsheet. `dunning letter`
renders one reminder at one rung of the ladder, and `dunning ladder` prints the rungs. The
three `report` commands answer income by month, the concessions running on a day, and the
deposit liability. `admin healthcheck` exits 1 when the install is not fit to run, `admin
metrics` prints the counters, and `admin errors` reads the crash journal.
