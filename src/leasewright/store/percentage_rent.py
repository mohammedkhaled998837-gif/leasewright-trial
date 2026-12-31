"""Percentage rent storage: the term, the reported sales and the assessment."""

from __future__ import annotations

from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.billing import PERCENTAGE_RENT_SOURCE
from leasewright.domain.percentage_rent import (
    Assessment,
    SalesReport,
    Term,
    compute,
    lease_year_for,
)
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent


class PercentageRentStore(AuditedComponent):
    def set_term(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        breakpoint_cents: int,
        rate_bp: int,
        lease_year_start_month: int = 1,
    ) -> Term:
        """Attach a percentage rent term to a lease, replacing any previous one."""
        term = Term(
            lease_id=lease_id,
            breakpoint_cents=breakpoint_cents,
            rate_bp=rate_bp,
            lease_year_start_month=lease_year_start_month,
        )
        with self._database.transaction():
            LeaseStore(self._database, self._audit).get(lease_id)
            existing = self._database.query_one(
                "SELECT id FROM percentage_rent_terms WHERE lease_id = ?", (lease_id,)
            )
            if existing is not None:
                self._database.execute(
                    "UPDATE percentage_rent_terms SET breakpoint_cents = ?, rate_bp = ?, "
                    "lease_year_start_month = ? WHERE lease_id = ?",
                    (breakpoint_cents, rate_bp, lease_year_start_month, lease_id),
                )
            else:
                self._database.insert(
                    "INSERT INTO percentage_rent_terms (lease_id, breakpoint_cents, rate_bp, "
                    "lease_year_start_month, created_at) VALUES (?, ?, ?, ?, ?)",
                    (lease_id, breakpoint_cents, rate_bp, lease_year_start_month, occurred_at),
                )
            self._audit.record(
                actor=actor,
                action="percentage_rent.set_term",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={
                    "breakpoint_cents": breakpoint_cents,
                    "rate_bp": rate_bp,
                    "lease_year_start_month": lease_year_start_month,
                },
            )
        return term

    def term_for(self, lease_id: int) -> Term | None:
        row = self._database.query_one(
            "SELECT * FROM percentage_rent_terms WHERE lease_id = ?", (lease_id,)
        )
        if row is None:
            return None
        return Term(
            lease_id=row["lease_id"],
            breakpoint_cents=row["breakpoint_cents"],
            rate_bp=row["rate_bp"],
            lease_year_start_month=row["lease_year_start_month"],
        )

    def record_sales(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        period: Period,
        gross_sales_cents: int,
    ) -> SalesReport:
        """File one period's gross sales for a lease."""
        if gross_sales_cents < 0:
            raise UnusableInput("reported sales cannot be negative", field="gross_sales_cents")
        with self._database.transaction():
            LeaseStore(self._database, self._audit).get(lease_id)
            # Any overlap is refused, not just an identical window: two reports
            # that share a day would count that day's sales twice in the
            # percentage-rent assessment, and the error would look like a good
            # month rather than a mistake.
            clash = self._database.query_one(
                "SELECT period_start, period_end FROM sales_reports WHERE lease_id = ? "
                "AND period_start <= ? AND period_end >= ?",
                (lease_id, period.end.isoformat(), period.start.isoformat()),
            )
            if clash is not None:
                raise Conflict(
                    f"lease already has a sales report covering "
                    f"{clash['period_start']} to {clash['period_end']}",
                    lease_id=lease_id,
                    period_start=period.start.isoformat(),
                    period_end=period.end.isoformat(),
                )
            self._database.insert(
                "INSERT INTO sales_reports (lease_id, period_start, period_end, "
                "gross_sales_cents, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    lease_id,
                    period.start.isoformat(),
                    period.end.isoformat(),
                    gross_sales_cents,
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                action="percentage_rent.record_sales",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={
                    "period_start": period.start.isoformat(),
                    "period_end": period.end.isoformat(),
                    "gross_sales_cents": gross_sales_cents,
                },
            )
        return SalesReport(lease_id=lease_id, period=period, gross_sales_cents=gross_sales_cents)

    def correct_sales(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        period: Period,
        gross_sales_cents: int,
        reason: str,
    ) -> SalesReport:
        """Replace a filed figure and keep the earlier one with the day it was corrected."""
        if gross_sales_cents < 0:
            raise UnusableInput("reported sales cannot be negative", field="gross_sales_cents")
        if not reason.strip():
            raise UnusableInput("a correction must name its reason", field="reason")
        with self._database.transaction():
            row = self._database.query_one(
                "SELECT id, gross_sales_cents FROM sales_reports "
                "WHERE lease_id = ? AND period_start = ? AND period_end = ?",
                (lease_id, period.start.isoformat(), period.end.isoformat()),
            )
            if row is None:
                raise NotFound("sales report", f"{period.start} to {period.end}")
            previous = int(row["gross_sales_cents"])
            if previous == gross_sales_cents:
                raise Conflict("that period already carries that figure", field="gross_sales_cents")
            self._database.insert(
                "INSERT INTO sales_corrections (sales_report_id, previous_cents, "
                "corrected_cents, reason, corrected_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    int(row["id"]),
                    previous,
                    gross_sales_cents,
                    reason,
                    occurred_at[:10],
                    occurred_at,
                ),
            )
            self._database.execute(
                "UPDATE sales_reports SET gross_sales_cents = ? WHERE id = ?",
                (gross_sales_cents, int(row["id"])),
            )
            self._audit.record(
                actor=actor,
                action="percentage_rent.correct_sales",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={
                    "period_start": period.start.isoformat(),
                    "period_end": period.end.isoformat(),
                    "previous_cents": previous,
                    "gross_sales_cents": gross_sales_cents,
                    "reason": reason,
                },
            )
        return SalesReport(lease_id=lease_id, period=period, gross_sales_cents=gross_sales_cents)

    def reports_for(
        self, lease_id: int, year: Period, *, known_on: date = date.max
    ) -> list[SalesReport]:
        """The year's sales, with a figure corrected after ``known_on`` as it stood before."""
        rows = self._database.query(
            "SELECT r.lease_id, r.period_start, r.period_end, COALESCE("
            "(SELECT c.previous_cents FROM sales_corrections c WHERE c.sales_report_id = r.id "
            "AND c.corrected_on > ? ORDER BY c.id LIMIT 1), r.gross_sales_cents) "
            "AS gross_sales_cents FROM sales_reports r "
            "WHERE r.lease_id = ? AND r.period_start >= ? "
            "AND r.period_end <= ? ORDER BY r.period_start",
            (known_on.isoformat(), lease_id, year.start.isoformat(), year.end.isoformat()),
        )
        return [
            SalesReport(
                lease_id=row["lease_id"],
                period=Period(
                    date.fromisoformat(row["period_start"]), date.fromisoformat(row["period_end"])
                ),
                gross_sales_cents=row["gross_sales_cents"],
            )
            for row in rows
        ]

    def billed_cents(self, lease_id: int, year: Period, *, known_on: date = date.max) -> int:
        """Percentage rent on the lease year's account at the end of ``known_on``.

        Two places carry it: the invoice lines a year's bill raised, and the adjustments later
        reassessments left on that same invoice. A voided bill carries nothing from the day it
        was voided, so the year can be billed again.
        """
        day = known_on.isoformat()
        value = self._database.scalar(
            "SELECT COALESCE(sum(COALESCE((SELECT sum(l.amount_cents) FROM invoice_lines l "
            "WHERE l.invoice_id = i.id AND l.source = ?), 0) "
            "+ COALESCE((SELECT sum(a.amount_cents-a.tax_cents) FROM invoice_adjustments a "
            "WHERE a.invoice_id = i.id AND a.source = ? AND a.posted_on <= ?), 0)), 0) "
            "FROM dated_invoices i WHERE i.lease_id = ? AND i.is_percentage "
            "AND i.period_start >= ? AND i.period_end <= ? AND i.posting_day <= ? "
            "AND (i.status != 'void' OR i.voided_on > ?)",
            (
                PERCENTAGE_RENT_SOURCE,
                PERCENTAGE_RENT_SOURCE,
                day,
                lease_id,
                year.start.isoformat(),
                year.end.isoformat(),
                day,
                day,
            ),
        )
        return int(value or 0)

    def assess(self, lease_id: int, *, day: date, known_on: date = date.max) -> Assessment:
        """Assess the lease year that contains ``day`` with what was known on ``known_on``."""
        term = self.term_for(lease_id)
        if term is None:
            raise RuleViolation(f"lease {lease_id} has no percentage rent term", lease_id=lease_id)
        year = lease_year_for(day, term.lease_year_start_month)
        return compute(
            term,
            self.reports_for(lease_id, year, known_on=known_on),
            day=day,
            already_billed_cents=self.billed_cents(lease_id, year, known_on=known_on),
        )
