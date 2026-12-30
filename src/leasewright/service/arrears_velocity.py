"""How fast the arrears are ageing, as one money-weighted number rather than a ladder.

The ageing ladder says how much sits in each bucket. It does not say whether the book is getting
worse: the same total can be a few fresh invoices or one debt that has been carried for a year. This
weights each open invoice's days late by the money it carries, so one number moves when the arrears
age and the office can compare one month against the last.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.reports import AgingRow, ReportService
from leasewright.wiring import AuditedComponent

SLOW_AFTER_DAYS = 90
BASIS_POINTS = 10_000


@dataclass(frozen=True)
class VelocityRow:
    """One tenant's arrears read as a weighted average age and the share of it that is old."""

    tenant: str
    invoices: int
    outstanding_cents: Cents
    weighted_days: int
    slow_cents: Cents

    @property
    def average_days_late(self) -> int:
        if self.outstanding_cents <= 0:
            return 0
        return self.weighted_days // self.outstanding_cents

    @property
    def slow_bp(self) -> int:
        """How much of this tenant's arrears is past the slow line, in basis points."""
        if self.outstanding_cents <= 0:
            return 0
        return self.slow_cents * BASIS_POINTS // self.outstanding_cents


@dataclass(frozen=True)
class VelocityTotal:
    """The whole arrears book: one average age and one share past the slow line."""

    invoices: int
    outstanding_cents: Cents
    weighted_days: int
    slow_cents: Cents

    @property
    def average_days_late(self) -> int:
        if self.outstanding_cents <= 0:
            return 0
        return self.weighted_days // self.outstanding_cents

    @property
    def slow_bp(self) -> int:
        if self.outstanding_cents <= 0:
            return 0
        return self.slow_cents * BASIS_POINTS // self.outstanding_cents


def weigh(rows: list[AgingRow]) -> VelocityTotal:
    """Weight each open invoice's days late by the money it carries."""
    return VelocityTotal(
        invoices=len(rows),
        outstanding_cents=sum(row.outstanding_cents for row in rows),
        weighted_days=sum(row.days_late * row.outstanding_cents for row in rows),
        slow_cents=sum(row.outstanding_cents for row in rows if row.days_late > SLOW_AFTER_DAYS),
    )


def by_tenant(rows: list[AgingRow]) -> list[VelocityRow]:
    """The velocity per tenant, the oldest money first."""
    grouped: dict[str, list[AgingRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    found = [
        VelocityRow(
            tenant=tenant,
            invoices=len(items),
            outstanding_cents=sum(item.outstanding_cents for item in items),
            weighted_days=sum(item.days_late * item.outstanding_cents for item in items),
            slow_cents=sum(
                item.outstanding_cents for item in items if item.days_late > SLOW_AFTER_DAYS
            ),
        )
        for tenant, items in grouped.items()
    ]
    return sorted(found, key=lambda item: (-item.average_days_late, item.tenant))


class ArrearsVelocityService(AuditedComponent):
    """The ageing the report service already builds, weighed instead of bucketed."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[AgingRow]:
        return ReportService(self._database, self._audit).aging(as_of=as_of)

    def total(self, rows: list[AgingRow]) -> VelocityTotal:
        return weigh(rows)

    def tenants(self, rows: list[AgingRow]) -> list[VelocityRow]:
        return by_tenant(rows)
