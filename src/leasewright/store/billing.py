"""Invoice and payment stores: the money side of the ledger.

Both stores re-read the rows they depend on inside the transaction, so a
payment applied by one process cannot be applied twice by another, and an
invoice status is always derived from the applications actually recorded.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from leasewright.domain.adjustments import Adjustment, check_adjustment
from leasewright.domain.billing import RECURRING_SOURCE, RENT_SOURCE, InvoiceDraft
from leasewright.domain.late_fees import LateFeePolicy, assess_late_fee
from leasewright.domain.tax import CreditSplit, credit_split
from leasewright.errors import Conflict, RuleViolation
from leasewright.metrics import INVOICES_GENERATED, Counters
from leasewright.models.enums import InvoiceStatus
from leasewright.models.money_docs import Invoice
from leasewright.money import apply_ratio
from leasewright.service.movements import movements
from leasewright.store.invoice_records import InvoiceRecords
from leasewright.store.leases import LeaseStore
from leasewright.store.periods import PeriodStore, posting_date

# The subtraction lives in the invoice_balances view, so this reads the rule rather
# than restating it; a report that needs the same number joins the same view.


def _late_fee_reason(today: date) -> str:
    """The reason a late fee carries, which is also its once-per-day key."""
    return f"late fee on {today.isoformat()}"


def _period_key(draft: InvoiceDraft) -> tuple[int, str, str, bool, int | None]:
    """The live bill and the void it replaces must cover the same supply."""
    return (
        draft.lease_id,
        draft.period.start.isoformat(),
        draft.period.end.isoformat(),
        draft.is_percentage,
        draft.cam_pool_id,
    )


class InvoiceStore(InvoiceRecords):
    def billed_past_termination(self, lease_id: int, last: date) -> list[Invoice]:
        """Only monthly lease bills, excluding voids and any already corrected."""
        rows = self._database.query(
            "SELECT i.* FROM dated_invoices i WHERE i.lease_id = ? AND i.period_end > ? "
            "AND i.status != ? "
            "AND EXISTS (SELECT 1 FROM invoice_lines l WHERE l.invoice_id = i.id "
            "AND l.source IN (?, ?)) "
            "AND NOT EXISTS (SELECT 1 FROM invoice_adjustments a WHERE a.invoice_id = i.id "
            "AND a.source = 'termination') ORDER BY i.period_start",
            (lease_id, last.isoformat(), InvoiceStatus.VOID.value, RENT_SOURCE, RECURRING_SOURCE),
        )
        return [Invoice.from_row(row) for row in rows]

    def existing_number(self, draft: InvoiceDraft) -> str | None:
        """A full month billed before termination also covers its shortened period."""
        row = self._database.query_one(
            "SELECT number FROM dated_invoices WHERE lease_id = ? AND period_start = ? "
            "AND period_end >= ? AND status != 'void' AND is_percentage = ? AND cam_pool_id IS ?",
            _period_key(draft),
        )
        return None if row is None else str(row["number"])

    def create_from_draft(self, draft: InvoiceDraft, *, actor: str, occurred_at: str) -> Invoice:
        """Persist a draft atomically: the invoice and every line land together."""
        with self._database.transaction():
            LeaseStore(self._database, self._audit).get(draft.lease_id)
            clash = self.existing_number(draft)
            if clash is not None:
                raise Conflict(
                    f"lease already has invoice {clash} for that period",
                    lease_id=draft.lease_id,
                    period_start=draft.period.start.isoformat(),
                )
            prior = self._database.query_one(
                "SELECT number FROM dated_invoices WHERE lease_id=? AND period_start=? "
                "AND period_end>=? AND status='void' AND is_percentage=? AND cam_pool_id IS ? "
                "ORDER BY id DESC LIMIT 1",
                _period_key(draft),
            )
            replaces = prior["number"] if prior else None
            if prior:
                draft = replace(
                    draft, number=f"{replaces}-R", issue_date=date.fromisoformat(occurred_at[:10])
                )
            posting_day = draft.issue_date if prior or draft.is_percentage else draft.period.start
            PeriodStore(self._database, self._audit).assert_open(posting_day, what="billing lease")
            invoice_id = self._database.insert(
                "INSERT INTO invoices (number, lease_id, period_start, period_end, issue_date, "
                "due_date, status, subtotal_cents, tax_cents, total_cents, "
                "created_at, updated_at, cam_pool_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    draft.number,
                    draft.lease_id,
                    draft.period.start.isoformat(),
                    draft.period.end.isoformat(),
                    draft.issue_date.isoformat(),
                    draft.due_date.isoformat(),
                    InvoiceStatus.DRAFT.value,
                    draft.subtotal_cents,
                    draft.tax_cents,
                    draft.total_cents,
                    occurred_at,
                    occurred_at,
                    draft.cam_pool_id,
                ),
            )
            self._database.insert(
                "INSERT INTO invoice_dates (invoice_id,replaces) VALUES (?,?)",
                (invoice_id, replaces),
            )
            self._database.executemany(
                "INSERT INTO invoice_lines (invoice_id, charge_code_id, description, "
                "period_start, period_end, amount_cents, taxable, source, "
                "monthly_cents, fixed_charge) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        invoice_id,
                        line.charge_code_id,
                        line.description,
                        line.period.start.isoformat(),
                        line.period.end.isoformat(),
                        line.amount_cents,
                        int(line.taxable),
                        line.source,
                        line.monthly_cents,
                        int(line.fixed_charge),
                    )
                    for line in draft.lines
                ],
            )
            self._audit.record(
                actor=actor,
                action="invoice.create",
                entity="invoice",
                entity_id=invoice_id,
                occurred_at=occurred_at,
                details={
                    "number": draft.number,
                    "replaces": replaces,
                    "lease_id": draft.lease_id,
                    "total_cents": draft.total_cents,
                    "lines": len(draft.lines),
                    "tax_rate_bp": draft.tax_rate_bp,
                },
            )
            Counters(self._database, self._audit).bump(INVOICES_GENERATED, occurred_at=occurred_at)
        return self.get(invoice_id)

    def set_status(
        self, invoice_id: int, status: InvoiceStatus | str, *, actor: str, occurred_at: str
    ) -> Invoice:
        """Move an invoice's status, refusing a void that already carries payments."""
        target = InvoiceStatus.coerce(status, field="status")
        with self._database.transaction():
            invoice = self.get(invoice_id)
            day = posting_date(occurred_at)
            periods = PeriodStore(self._database, self._audit)
            if day:
                periods.assert_open(day, what=f"moving invoice {invoice.number} to {target.value}")
            if target is InvoiceStatus.ISSUED:
                periods.assert_open(invoice.issue_date, what=f"issuing {invoice.number}")
            if target == invoice.status:
                return invoice
            if invoice.status is InvoiceStatus.VOID and target is not InvoiceStatus.VOID:
                raise RuleViolation(
                    f"invoice {invoice.number} is void and cannot be reopened",
                    number=invoice.number,
                )
            if target is InvoiceStatus.VOID and self.applied(invoice_id) != 0:
                raise RuleViolation(
                    f"invoice {invoice.number} carries payments and cannot be voided",
                    number=invoice.number,
                    applied_cents=self.applied(invoice_id),
                )
            if target is InvoiceStatus.VOID and self._database.scalar(
                "SELECT 1 FROM cam_true_ups t JOIN cam_pools p ON p.id=t.pool_id "
                "WHERE t.invoice_id=? AND p.status='closed' LIMIT 1",
                (invoice_id,),
            ):
                raise RuleViolation(
                    f"invoice {invoice.number} settles a CAM pool that is closed, so nothing could "
                    "bill that share again; correct it with invoice adjust or invoice credit-note",
                    number=invoice.number,
                )
            if target is InvoiceStatus.VOID and any(
                w["reversed_on"] is None for w in self.write_offs(invoice_id)
            ):
                # A bill that was written off is a bill somebody decided not to collect, not a
                # bill to erase. Reversing the write-off comes first, and the refusal has to
                # say that rather than blame payments that were never made.
                raise RuleViolation(
                    f"invoice {invoice.number} has been written off; reverse the write-off "
                    "before voiding it",
                    number=invoice.number,
                )
            self._database.execute(
                "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ?",
                (target.value, occurred_at, invoice_id),
            )
            self._database.execute(
                "UPDATE invoice_dates SET "
                "issued_on=CASE WHEN ?='issued' THEN ? ELSE issued_on END, "
                "voided_on=CASE WHEN ?='void' THEN ? ELSE voided_on END WHERE invoice_id = ?",
                (
                    target.value,
                    day.isoformat() if day else None,
                    target.value,
                    day.isoformat() if day else None,
                    invoice_id,
                ),
            )
            if target is InvoiceStatus.ISSUED and day:
                # A correction made to the draft goes out with it, not on an earlier day.
                self._database.execute(
                    "UPDATE invoice_adjustments SET posted_on = ? "
                    "WHERE invoice_id = ? AND posted_on < ?",
                    (day.isoformat(), invoice_id, day.isoformat()),
                )
            self._audit.record(
                actor=actor,
                action=f"invoice.{target.value}",
                entity="invoice",
                entity_id=invoice_id,
                occurred_at=occurred_at,
                details={"status": target.value},
            )
        return self.get(invoice_id)

    def adjust(
        self,
        invoice_id: int,
        *,
        amount_cents: int,
        reason: str,
        actor: str,
        occurred_at: str,
        source: str | None = None,
        tax_cents: int | None = None,
        taxable_cents: int | None = None,
        posted_on: date | None = None,
    ) -> Invoice:
        """Apply a credit or correction to an invoice's total, with its reason.

        ``source`` names the automation that raised the adjustment, so the calculation
        that produced it can find it again instead of charging it a second time.
        ``tax_cents`` and ``taxable_cents`` are what the adjustment moves: a credit note
        gives tax back at the rate the invoice charged at issue (see
        :mod:`leasewright.domain.tax`), a late fee moves none. Left out, they are worked out
        from the invoice for a credit and are zero for anything that adds to the bill.
        """
        with self._database.transaction():
            invoice = self.get(invoice_id)
            day = posted_on or posting_date(occurred_at)
            if day:
                PeriodStore(self._database, self._audit).assert_open(
                    day, what=f"an adjustment to invoice {invoice.number}"
                )
            if invoice.status is InvoiceStatus.VOID:
                raise RuleViolation(
                    f"invoice {invoice.number} is void and cannot be adjusted",
                    number=invoice.number,
                )
            applied = self.applied(invoice_id)
            check_adjustment(
                Adjustment(invoice_id=invoice_id, amount_cents=amount_cents, reason=reason),
                invoice_total_cents=invoice.total_cents,
                applied_cents=applied,
            )
            split = self._credit_split(invoice, amount_cents)
            moved_tax = split.tax_cents if tax_cents is None else tax_cents
            moved_base = split.taxable_cents if taxable_cents is None else taxable_cents
            self._database.insert(
                "INSERT INTO invoice_adjustments (invoice_id, amount_cents, reason, source, "
                "taxable_cents, tax_cents, created_at, posted_on) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    invoice_id,
                    amount_cents,
                    reason.strip(),
                    source,
                    moved_base,
                    moved_tax,
                    occurred_at,
                    day.isoformat() if day else None,
                ),
            )
            self._database.execute(
                "UPDATE invoices SET total_cents = total_cents + ?, updated_at = ?, "
                "status=CASE WHEN status='paid' THEN 'part_paid' ELSE status END WHERE id = ?",
                (amount_cents, occurred_at, invoice_id),
            )
            self._audit.record(
                actor=actor,
                action="invoice.adjust",
                entity="invoice",
                entity_id=invoice_id,
                occurred_at=occurred_at,
                details={
                    "amount_cents": amount_cents,
                    "reason": reason.strip(),
                    "source": source,
                    "taxable_cents": moved_base,
                    "tax_cents": moved_tax,
                },
            )
        return self.get(invoice_id)

    def issue_rate(self, invoice: Invoice, taxable: int) -> int:
        """Use the issue-time override even when a batch used a different lease rate."""
        for entry in self._audit.history("invoice", invoice.id):
            if entry.action == "invoice.create" and entry.details.get("tax_rate_bp") is not None:
                return int(entry.details["tax_rate_bp"])
        # Old bills stored only the taxable lines and the rounded tax.
        if taxable <= 0:
            return 0
        return apply_ratio(invoice.tax_cents, 10_000, taxable)

    def supply_tax(self, invoice: Invoice, amount_cents: int) -> int:
        """The tax a pre-tax correction moves at the issue rate, rounding the new base once."""
        original = sum(line.amount_cents for line in self.lines(invoice.id) if line.taxable)
        rate = self.issue_rate(invoice, original)
        base = original + int(
            self._database.scalar(
                "SELECT sum(taxable_cents) FROM invoice_adjustments WHERE invoice_id=?",
                (invoice.id,),
            )
            or 0
        )
        return apply_ratio(base + amount_cents, rate, 10_000) - apply_ratio(base, rate, 10_000)

    def _credit_split(self, invoice: Invoice, amount_cents: int) -> CreditSplit:
        """What a credit on this invoice takes back, at the rate it charged at issue."""
        if amount_cents >= 0:
            return CreditSplit(0, 0)
        base = self._database.scalar(
            "SELECT COALESCE(sum(amount_cents), 0) FROM invoice_lines "
            "WHERE invoice_id = ? AND taxable = 1",
            (invoice.id,),
        )
        credited = self._database.query_one(
            "SELECT sum(tax_cents),sum(taxable_cents),"
            "sum(CASE WHEN source IS NULL OR source='credit_note' "
            "THEN -amount_cents ELSE 0 END) "
            "FROM invoice_adjustments WHERE invoice_id = ? AND amount_cents<0",
            (invoice.id,),
        )
        # A taxed amount added later is part of what a credit can take back.
        added = self._database.query_one(
            "SELECT coalesce(sum(tax_cents),0) AS tax, coalesce(sum(taxable_cents),0) AS taxable "
            "FROM invoice_adjustments WHERE invoice_id = ? AND amount_cents>0",
            (invoice.id,),
        )
        more_tax, more_base = (added["tax"], added["taxable"]) if added else (0, 0)
        return credit_split(
            amount_cents=amount_cents,
            subtotal_cents=invoice.subtotal_cents + more_base,
            taxable_base_cents=int(base or 0) + more_base,
            invoice_tax_cents=invoice.tax_cents + more_tax,
            already_credited_tax_cents=int(credited[0] or 0) if credited else 0,
            already_credited_base_cents=int(credited[1] or 0) if credited else 0,
            prior_gross_cents=int(credited[2] or 0) if credited else 0,
        )

    def assess_late_fees(
        self,
        *,
        policy: LateFeePolicy,
        today: date,
        actor: str,
        occurred_at: str,
        apply: bool = False,
    ) -> list[tuple[Invoice, int]]:
        """Assess a late fee on every overdue invoice, applying it when asked.

        Assessment and application are one call because a fee computed and not
        written is a number nobody can audit; the dry run is the same code path
        with ``apply=False``.

        A fee is charged at most once per invoice per day. The nightly run is
        safe to repeat, and a retry after a partial failure cannot charge the
        tenant twice for the same day.
        """
        assessed: list[tuple[Invoice, int]] = []
        overdue = movements(
            self._database,
            "SELECT invoice_id,sum(outstanding_cents) AS overdue FROM aged "
            "WHERE status IN ('issued','part_paid') AND julianday(?) - julianday(due_date)>? "
            "GROUP BY invoice_id ORDER BY min(due_date),number",
            (today.isoformat(), policy.grace_days),
            through=today,
        )
        for row in overdue:
            invoice = self.get(int(row["invoice_id"]))
            if self._already_fined_today(invoice.id, today):
                continue
            fee = assess_late_fee(invoice, int(row["overdue"]), today, policy)
            if fee <= 0:
                continue
            if apply:
                invoice = self.adjust(
                    invoice.id,
                    amount_cents=fee,
                    reason=_late_fee_reason(today),
                    posted_on=today,
                    source="late_fee",
                    actor=actor,
                    occurred_at=occurred_at,
                )
            assessed.append((invoice, fee))
        return assessed

    def _already_fined_today(self, invoice_id: int, today: date) -> bool:
        """Whether this invoice already carries a late fee dated ``today``."""
        rows = self._database.query(
            "SELECT 1 FROM invoice_adjustments WHERE invoice_id = ? AND reason = ? LIMIT 1",
            (invoice_id, _late_fee_reason(today)),
        )
        return bool(rows)

    def write_off(
        self,
        invoice_id: int,
        *,
        amount_cents: int,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        """Give up on part of a debt without pretending the bill was wrong.

        A credit note corrects the bill; a write-off accepts that the money will not come.
        The row is kept apart from the adjustments, so the income report still shows what was
        billed and the bad-debt report shows the loss on its own line.
        """
        with self._database.transaction():
            invoice = self.get(invoice_id)
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]),
                what=f"a write-off on invoice {invoice.number}",
            )
            if invoice.status is InvoiceStatus.VOID:
                raise RuleViolation(
                    f"invoice {invoice.number} is void and cannot be written off",
                    number=invoice.number,
                )
            if invoice.status is InvoiceStatus.DRAFT:
                raise RuleViolation(
                    f"invoice {invoice.number} is a draft; only a billed debt is written off",
                    number=invoice.number,
                )
            if amount_cents <= 0:
                raise RuleViolation("a write-off is a positive amount", amount_cents=amount_cents)
            written_on = date.fromisoformat(occurred_at[:10])
            if written_on < invoice.issue_date:
                raise RuleViolation(
                    f"a write-off dated {written_on.isoformat()} is before invoice "
                    f"{invoice.number} was issued on {invoice.issue_date.isoformat()}",
                    number=invoice.number,
                )
            outstanding = self.outstanding(invoice_id)
            if amount_cents > outstanding:
                raise RuleViolation(
                    f"writing off {amount_cents} exceeds the {outstanding} owed on "
                    f"invoice {invoice.number}",
                    number=invoice.number,
                    outstanding_cents=outstanding,
                    amount_cents=amount_cents,
                )
            self._database.insert(
                "INSERT INTO write_offs (invoice_id, amount_cents, reason, actor, occurred_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (invoice_id, amount_cents, reason.strip(), actor, occurred_at),
            )
            self._audit.record(
                actor=actor,
                action="invoice.write_off",
                entity="invoice",
                entity_id=invoice_id,
                occurred_at=occurred_at,
                details={
                    "number": invoice.number,
                    "amount_cents": amount_cents,
                    "reason": reason.strip(),
                    "outstanding_cents": outstanding,
                },
            )
        return self.get(invoice_id)

    def reverse_write_off(
        self,
        invoice_id: int,
        *,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        """Put a written-off debt back on the books, with the reason it came back.

        The row is marked rather than deleted: the loss happened, and its recovery is a
        second fact, not an erasure of the first.
        """
        with self._database.transaction():
            invoice = self.get(invoice_id)
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]),
                what=f"a write-off reversal on {invoice.number}",
            )
            live = self._database.query(
                "SELECT id FROM write_offs WHERE invoice_id = ? AND reversed_on IS NULL",
                (invoice_id,),
            )
            if not live:
                raise RuleViolation(
                    f"invoice {invoice.number} carries no live write-off to reverse",
                    number=invoice.number,
                )
            self._database.execute(
                "UPDATE write_offs SET reversed_on = ?, reversal_reason = ? "
                "WHERE invoice_id = ? AND reversed_on IS NULL",
                (occurred_at, reason.strip(), invoice_id),
            )
            self._audit.record(
                actor=actor,
                action="invoice.write_off_reversed",
                entity="invoice",
                entity_id=invoice_id,
                occurred_at=occurred_at,
                details={"number": invoice.number, "reason": reason.strip(), "count": len(live)},
            )
        return self.get(invoice_id)

    def issue(self, invoice_id: int, *, actor: str, occurred_at: str) -> Invoice:
        invoice = self.get(invoice_id)
        if invoice.status is not InvoiceStatus.DRAFT:
            raise RuleViolation(
                f"invoice {invoice.number} is {invoice.status.value}, not draft",
                number=invoice.number,
            )
        return self.set_status(
            invoice_id, InvoiceStatus.ISSUED, actor=actor, occurred_at=occurred_at
        )
