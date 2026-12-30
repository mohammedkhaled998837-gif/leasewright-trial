"""The two rows a tenant statement is built from."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import Period


@dataclass(frozen=True)
class StatementLine:
    occurred_on: date
    reference: str
    description: str
    amount_cents: int
    balance_cents: int


@dataclass(frozen=True)
class Statement:
    lease_code: str
    tenant: str
    period: Period
    opening_balance_cents: int
    billed_cents: int
    paid_cents: int
    credited_cents: int
    written_off_cents: int
    refunded_cents: int
    closing_balance_cents: int
    lines: tuple[StatementLine, ...]


__all__ = ["Statement", "StatementLine"]
