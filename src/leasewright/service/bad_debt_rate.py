"""What share of what was billed was given up on, which is the number a credit policy turns on.

The bad-debt report states the loss in money. Money alone cannot compare two properties: a large
property loses more than a small one on the same policy. The rate is the loss against what that
property billed in the window, so a portfolio can be ranked by how much of its income it wrote off.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.revenue_mix import RevenueMixService
from leasewright.service.write_off import WriteOffService
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000


@dataclass(frozen=True)
class RateRow:
    """One property's bad debt against what it billed in the same window."""

    property_code: str
    billed_cents: Cents
    written_off_cents: Cents
    recovered_cents: Cents

    @property
    def net_loss_cents(self) -> Cents:
        """What the window cost after anything that came back."""
        return self.written_off_cents - self.recovered_cents

    @property
    def rate_bp(self) -> int:
        """The net loss as a share of what the property billed, in basis points."""
        if self.billed_cents <= 0:
            return 0
        return self.net_loss_cents * BASIS_POINTS // self.billed_cents


@dataclass(frozen=True)
class RateTotal:
    """The whole book's bad debt against what it billed."""

    billed_cents: Cents
    written_off_cents: Cents
    recovered_cents: Cents

    @property
    def net_loss_cents(self) -> Cents:
        return self.written_off_cents - self.recovered_cents

    @property
    def rate_bp(self) -> int:
        if self.billed_cents <= 0:
            return 0
        return self.net_loss_cents * BASIS_POINTS // self.billed_cents


class BadDebtRateService(AuditedComponent):
    """Two reports the product already builds, read against each other."""

    def rows(self, *, start: date, end: date, property_code: str | None = None) -> list[RateRow]:
        billed = RevenueMixService(self._database, self._audit).by_property(
            from_date=start, to_date=end, property_code=property_code
        )
        losses = WriteOffService(self._database, self._audit).by_property(start=start, end=end)
        lost_by_property = {item.property_code: item for item in losses}
        rows: list[RateRow] = []
        for item in billed:
            loss = lost_by_property.get(item.property_code)
            rows.append(
                RateRow(
                    property_code=item.property_code,
                    billed_cents=item.billed_cents,
                    written_off_cents=0 if loss is None else loss.written_off_cents,
                    recovered_cents=0 if loss is None else loss.recovered_cents,
                )
            )
        return sorted(rows, key=lambda row: (-row.rate_bp, row.property_code))

    def total(self, rows: list[RateRow]) -> RateTotal:
        return RateTotal(
            billed_cents=sum(row.billed_cents for row in rows),
            written_off_cents=sum(row.written_off_cents for row in rows),
            recovered_cents=sum(row.recovered_cents for row in rows),
        )
