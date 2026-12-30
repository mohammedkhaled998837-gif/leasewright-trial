"""Percentage rent storage: the term, the reported sales and the assessment."""

from __future__ import annotations

from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.percentage_rent import (
    Assessment,
    SalesReport,
    Term,
    compute,
    lease_year_for,
)
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent

PERCENTAGE_RENT_SOURCE = "percentage_rent"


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

    def reports_for(self, lease_id: int, year: Period) -> list[SalesReport]:
        rows = self._database.query(
            "SELECT * FROM sales_reports WHERE lease_id = ? AND period_start >= ? "
            "AND period_end <= ? ORDER BY period_start",
            (lease_id, year.start.isoformat(), year.end.isoformat()),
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

    def billed_cents(self, lease_id: int, year: Period) -> int:
        """Percentage rent already on the lease year's account.

        Two places carry it: the invoice lines a year's first bill raised, and the
        adjustments later reassessments left on that same invoice. Counting only the lines
        made every repeat of the command charge the overage again.
        """
        value = self._database.scalar(
            "SELECT COALESCE((SELECT sum(il.amount_cents) FROM invoice_lines il "
            "JOIN invoices i ON i.id = il.invoice_id "
            "WHERE i.lease_id = ? AND il.source = ? AND il.period_start >= ? "
            "AND il.period_end <= ?), 0) "
            "+ COALESCE((SELECT sum(a.amount_cents) FROM invoice_adjustments a "
            "JOIN invoices i ON i.id = a.invoice_id "
            "WHERE i.lease_id = ? AND a.source = ? AND i.period_start >= ? "
            "AND i.period_end <= ?), 0)",
            (
                lease_id,
                PERCENTAGE_RENT_SOURCE,
                year.start.isoformat(),
                year.end.isoformat(),
                lease_id,
                PERCENTAGE_RENT_SOURCE,
                year.start.isoformat(),
                year.end.isoformat(),
            ),
        )
        return int(value or 0)

    def assess(self, lease_id: int, *, day: date) -> Assessment:
        """Assess the lease year that contains ``day`` against its reported sales."""
        term = self.term_for(lease_id)
        if term is None:
            raise RuleViolation(f"lease {lease_id} has no percentage rent term", lease_id=lease_id)
        year = lease_year_for(day, term.lease_year_start_month)
        return compute(
            term,
            self.reports_for(lease_id, year),
            day=day,
            already_billed_cents=self.billed_cents(lease_id, year),
        )
