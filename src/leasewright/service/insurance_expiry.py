"""Insurance charges that stop on a date, and what the lease behind them still owes.

Insurance is billed as a recurring charge with an end date, and when that date arrives the charge
stops: the policy lapsed, or the tenant took the cover over. Either way the lease then runs with
nothing billed for cover, which is a risk the office carries silently until a loss happens. This
lists the charges that end inside a window, so a renewal is a diary entry rather than a surprise.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import UnusableInput
from leasewright.models.enums import ChargeKind
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

EXPIRING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, pt.legal_name AS tenant, "
    "p.code AS property_code, cc.code AS charge_code, cc.name AS charge_name, "
    "lc.amount_cents, lc.frequency, lc.end_date "
    "FROM lease_charges lc JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "JOIN tenancies l ON l.id = lc.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE cc.kind = ? AND lc.end_date IS NOT NULL AND lc.end_date >= ? AND lc.end_date <= ? "
    "AND ? BETWEEN l.start_date AND l.through_date AND (? IS NULL OR p.code = ?) "
    "ORDER BY lc.end_date, p.code, l.code"
)

OUTSTANDING_SQL = (
    "SELECT COALESCE(sum(outstanding_cents), 0) AS owed FROM balances "
    "WHERE lease_id = ? AND status IN ('issued', 'part_paid')"
)

SOON_DAYS = 30


@dataclass(frozen=True)
class InsuranceExpiryRow:
    """One insurance charge ending in the window, and what its lease still owes."""

    ends_on: date
    days_left: int
    lease_code: str
    tenant: str
    property_code: str
    charge_code: str
    charge_name: str
    amount_cents: Cents
    frequency: str
    outstanding_cents: Cents

    @property
    def lapses_soon(self) -> bool:
        """Cover ending within the month is the one that has to be renewed this week."""
        return self.days_left <= SOON_DAYS

    @property
    def uncovered_cents(self) -> Cents:
        """What the lease owes while nothing is being billed for cover."""
        return self.outstanding_cents if self.days_left <= 0 else 0


MONTHS_IN_YEAR = 12


class InsuranceExpiryService(AuditedComponent):
    """The insurance charges ending in a window, with the arrears behind each one."""

    def expiring(
        self,
        *,
        as_of: date,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[InsuranceExpiryRow]:
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        found: list[InsuranceExpiryRow] = []
        for row in self._database.query(
            EXPIRING_SQL,
            (
                ChargeKind.INSURANCE.value,
                from_date.isoformat(),
                to_date.isoformat(),
                as_of.isoformat(),
                property_code,
                property_code,
            ),
        ):
            ends_on = date.fromisoformat(row["end_date"])
            owed = movements(
                self._database, OUTSTANDING_SQL, (int(row["lease_id"]),), through=as_of
            )[0]
            found.append(
                InsuranceExpiryRow(
                    ends_on=ends_on,
                    days_left=(ends_on - as_of).days,
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    charge_code=row["charge_code"],
                    charge_name=row["charge_name"],
                    amount_cents=int(row["amount_cents"]),
                    frequency=row["frequency"],
                    outstanding_cents=int(owed["owed"]) if owed else 0,
                )
            )
        return found

    def totals(self, rows: list[InsuranceExpiryRow]) -> tuple[Cents, Cents, int]:
        """What the lapsing cover is worth a period, what sits behind it unpaid, and how many."""
        return (
            sum(row.amount_cents for row in rows),
            sum(row.outstanding_cents for row in rows),
            sum(1 for row in rows if row.lapses_soon),
        )


@dataclass(frozen=True)
class InsuranceBand:
    """One band of days left on the insurance: how many charges and what they cover."""

    band: str
    charges: int
    amount_cents: Cents
    outstanding_cents: Cents


BANDS = ((30, "inside 30 days"), (60, "31 to 60 days"), (90, "61 to 90 days"))


def band_for(days_left: int) -> str:
    """Which band a lapse falls in, the nearest band first and the rest after it."""
    for limit, label in BANDS:
        if days_left <= limit:
            return label
    return "over 90 days"


def by_band(rows: list[InsuranceExpiryRow]) -> list[InsuranceBand]:
    """The expiring insurance banded by how soon it lapses, nearest band first."""
    grouped: dict[str, list[InsuranceExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_left), []).append(row)
    order = [label for _, label in BANDS] + ["over 90 days"]
    return [
        InsuranceBand(
            band=band,
            charges=len(grouped[band]),
            amount_cents=sum(item.amount_cents for item in grouped[band]),
            outstanding_cents=sum(item.outstanding_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class PropertyInsurance:
    """One property's expiring insurance: how many charges lapse and what they leave uninsured."""

    property_code: str
    charges: int
    amount_cents: Cents
    outstanding_cents: Cents
    soonest_days_left: int


def by_property(rows: list[InsuranceExpiryRow]) -> list[PropertyInsurance]:
    """The lapses per property, the one with the nearest lapse first, so the call order is set."""
    grouped: dict[str, list[InsuranceExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyInsurance(
                property_code=property_code,
                charges=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
                outstanding_cents=sum(line.outstanding_cents for line in lines),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.property_code),
    )


@dataclass(frozen=True)
class TenantInsurance:
    """One tenant's expiring cover: how many charges lapse and what they leave uninsured."""

    tenant: str
    charges: int
    amount_cents: Cents
    outstanding_cents: Cents
    soonest_days_left: int


def by_tenant(rows: list[InsuranceExpiryRow]) -> list[TenantInsurance]:
    """The lapses per tenant, nearest lapse first, so the tenant to call first is at the top."""
    grouped: dict[str, list[InsuranceExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantInsurance(
                tenant=tenant,
                charges=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
                outstanding_cents=sum(line.outstanding_cents for line in lines),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.tenant),
    )


@dataclass(frozen=True)
class PeriodInsurance:
    """One calendar period of lapses: how many charges stop and what they leave uninsured."""

    period: str
    charges: int
    amount_cents: Cents
    outstanding_cents: Cents


def _period_of(day: date, months_per_period: int) -> str:
    if months_per_period == 1:
        return day.strftime("%Y-%m")
    if months_per_period == MONTHS_IN_YEAR:
        return str(day.year)
    quarter = (day.month - 1) // months_per_period + 1
    return f"{day.year}-Q{quarter}"


def by_period(rows: list[InsuranceExpiryRow], *, months_per_period: int) -> list[PeriodInsurance]:
    """The lapses per period, earliest first, so the renewals are read as a diary."""
    grouped: dict[str, list[InsuranceExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(_period_of(row.ends_on, months_per_period), []).append(row)
    return sorted(
        (
            PeriodInsurance(
                period=period,
                charges=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
                outstanding_cents=sum(line.outstanding_cents for line in lines),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )


@dataclass(frozen=True)
class CodeInsurance:
    """One insurance charge code: how many policies lapse and what they leave uninsured."""

    charge_code: str
    charges: int
    amount_cents: Cents
    outstanding_cents: Cents


def by_code(rows: list[InsuranceExpiryRow]) -> list[CodeInsurance]:
    """The lapsing insurance read by charge code, the biggest exposure first."""
    grouped: dict[str, list[InsuranceExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(row.charge_code, []).append(row)
    return sorted(
        (
            CodeInsurance(
                charge_code=code,
                charges=len(items),
                amount_cents=sum(item.amount_cents for item in items),
                outstanding_cents=sum(item.outstanding_cents for item in items),
            )
            for code, items in grouped.items()
        ),
        key=lambda item: (-item.outstanding_cents, item.charge_code),
    )
