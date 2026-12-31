"""What a successor lease will bill, and whether that ground is already covered.

A renewal that was exercised leaves a draft successor. Before it is activated, the
question a property manager actually asks is what it will bill and whether any of those
months have been invoiced already - a successor activated on top of invoices raised
against the old lease bills the tenant twice for the same month.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import month_period
from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

SUCCESSORS_SQL = (
    "SELECT l.code AS lease_code, s.id AS successor_id, s.code AS successor_code, "
    "s.unit_id AS unit_id, s.start_date AS start_date, s.end_date AS end_date, "
    "s.base_rent_cents AS base_rent_cents, pt.legal_name AS tenant, p.code AS property_code "
    "FROM lease_options o "
    "JOIN leases l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN leases s ON s.unit_id = l.unit_id AND s.start_date = date(l.end_date, '+1 day') "
    "WHERE o.kind = 'renewal' AND o.status = 'exercised' AND s.status = 'draft' "
    "ORDER BY s.start_date, s.code"
)

BILLED_SQL = (
    "SELECT i.period_start FROM dated_invoices i JOIN leases l ON l.id = i.lease_id "
    "WHERE NOT i.is_percentage AND i.cam_pool_id IS NULL AND l.unit_id = ? AND "
    "i.period_start >= ? AND i.period_start <= ?"
)


@dataclass(frozen=True)
class PropertyForecast:
    """One property's waiting successors: how many, and what they will bill over the window."""

    property_code: str
    successors: int
    billing_cents: int
    clashing: int


@dataclass(frozen=True)
class ForecastMonth:
    month: str
    rent_cents: int
    already_billed: bool


@dataclass(frozen=True)
class SuccessorForecast:
    lease_code: str
    successor_code: str
    tenant: str
    property_code: str
    months: tuple[ForecastMonth, ...]

    @property
    def total_cents(self) -> int:
        return sum(month.rent_cents for month in self.months)

    @property
    def clashes(self) -> tuple[str, ...]:
        return tuple(month.month for month in self.months if month.already_billed)


class RenewalForecastService(AuditedComponent):
    """The first ``months`` of each waiting successor, priced and checked for invoices."""

    def forecast(self, *, months: int) -> list[SuccessorForecast]:
        if months < 1:
            raise ValueError("a forecast covers at least one month")
        found: list[SuccessorForecast] = []
        for row in self._database.query(SUCCESSORS_SQL):
            start = date.fromisoformat(row["start_date"])
            end = None if row["end_date"] is None else date.fromisoformat(row["end_date"])
            schedule = build_schedule(
                lease_code=row["successor_code"],
                start_date=start,
                base_rent_cents=row["base_rent_cents"],
                escalations=EscalationStore(self._database, self._audit).all(row["successor_id"]),
                term_end=end,
                cpi_readings=CpiStore(self._database, self._audit).readings(),
            )
            billed = {
                str(item["period_start"])[:7]
                for item in self._database.query(
                    BILLED_SQL,
                    (
                        row["unit_id"],
                        start.isoformat(),
                        (end or start).isoformat(),
                    ),
                )
            }
            priced: list[ForecastMonth] = []
            for offset in range(months):
                first = month_period(
                    start.year + (start.month - 1 + offset) // 12,
                    (start.month - 1 + offset) % 12 + 1,
                ).start
                if end is not None and first > end:
                    break
                try:
                    rent = rent_on(schedule, first)
                except Exception:
                    rent = 0
                priced.append(
                    ForecastMonth(
                        month=f"{first.year:04d}-{first.month:02d}",
                        rent_cents=rent,
                        already_billed=f"{first.year:04d}-{first.month:02d}" in billed,
                    )
                )
            found.append(
                SuccessorForecast(
                    lease_code=row["lease_code"],
                    successor_code=row["successor_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    months=tuple(priced),
                )
            )
        return found

    def by_property(self, rows: list[SuccessorForecast]) -> list[PropertyForecast]:
        """The waiting successors added up per property, which is where the billing lands."""
        grouped: dict[str, list[SuccessorForecast]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            PropertyForecast(
                property_code=property_code,
                successors=len(items),
                billing_cents=sum(item.total_cents for item in items),
                clashing=sum(1 for item in items if item.clashes),
            )
            for property_code, items in sorted(grouped.items())
        ]
