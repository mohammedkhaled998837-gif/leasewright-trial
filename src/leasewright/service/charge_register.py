"""Every recurring charge in force on a date, and what it costs a month.

A rent roll prices the rent. The other money a lease carries, the CAM, the tax, the insurance and
the utilities, is agreed charge by charge across dozens of leases, and the question a manager asks
before a budget is which codes the portfolio is actually running and what each one costs a month.
This reads the charges in force on the date, states each on a monthly footing whatever its
frequency, and adds them by code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.models.enums import Frequency
from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "cc.code AS charge_code, lc.amount_cents, lc.frequency, lc.start_date, lc.end_date "
    "FROM lease_charges lc JOIN tenancies l ON l.id = lc.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND lc.start_date <= ? "
    "AND (lc.end_date IS NULL OR lc.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY cc.code, p.code, l.code"
)

MONTHS_IN_QUARTER = 3
MONTHS_IN_YEAR = 12


def monthly_equivalent(amount_cents: Cents, frequency: str) -> Cents:
    """The charge on a monthly footing, so a quarterly CAM compares with a monthly one.

    A one-off charge has no monthly footing and reports zero: spreading it over a month would
    invent a run rate the lease never agreed.
    """
    if frequency == Frequency.QUARTERLY.value:
        return amount_cents // MONTHS_IN_QUARTER
    if frequency == Frequency.ANNUAL.value:
        return amount_cents // MONTHS_IN_YEAR
    if frequency == Frequency.ONE_OFF.value:
        return 0
    return amount_cents


@dataclass(frozen=True)
class ChargeLine:
    """One charge in force: what it is, what it bills, and what that is a month."""

    lease_code: str
    tenant: str
    property_code: str
    charge_code: str
    frequency: str
    amount_cents: Cents
    monthly_cents: Cents
    start_date: date
    end_date: date | None

    @property
    def is_open_ended(self) -> bool:
        """A charge with no end date runs until someone stops it, so it is the one to watch."""
        return self.end_date is None

    @property
    def is_one_off(self) -> bool:
        return self.frequency == Frequency.ONE_OFF.value


@dataclass(frozen=True)
class ChargeCodeTotal:
    """One code across the portfolio: how many leases carry it and what it costs a month."""

    charge_code: str
    charges: int
    leases: int
    monthly_cents: Cents


@dataclass(frozen=True)
class PropertyTotal:
    """One property across its charges: what it carries and what that costs a month."""

    property_code: str
    charges: int
    leases: int
    open_ended: int
    monthly_cents: Cents


@dataclass(frozen=True)
class FrequencyCharges:
    """One billing frequency read together: how many charges and what they come to a month."""

    frequency: str
    charges: int
    leases: int
    monthly_cents: Cents


class ChargeRegisterService(AuditedComponent):
    """The charges in force on a date, priced monthly and added by code."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[ChargeLine]:
        found: list[ChargeLine] = []
        for row in self._database.query(
            RUNNING_SQL,
            (as_of.isoformat(), as_of.isoformat(), as_of.isoformat(), property_code, property_code),
        ):
            found.append(
                ChargeLine(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    charge_code=row["charge_code"],
                    frequency=row["frequency"],
                    amount_cents=int(row["amount_cents"]),
                    monthly_cents=monthly_equivalent(int(row["amount_cents"]), row["frequency"]),
                    start_date=date.fromisoformat(row["start_date"]),
                    end_date=None
                    if row["end_date"] is None
                    else date.fromisoformat(row["end_date"]),
                )
            )
        return found

    def by_code(self, rows: list[ChargeLine]) -> list[ChargeCodeTotal]:
        """The same charges added by code, which is the line a budget carries."""
        grouped: dict[str, list[ChargeLine]] = {}
        for row in rows:
            grouped.setdefault(row.charge_code, []).append(row)
        return [
            ChargeCodeTotal(
                charge_code=charge_code,
                charges=len(lines),
                leases=len({line.lease_code for line in lines}),
                monthly_cents=sum(line.monthly_cents for line in lines),
            )
            for charge_code, lines in sorted(grouped.items())
        ]

    def by_frequency(self, rows: list[ChargeLine]) -> list[FrequencyCharges]:
        """The charges read by billing frequency, which is how a billing run is planned."""
        grouped: dict[str, list[ChargeLine]] = {}
        for row in rows:
            grouped.setdefault(row.frequency, []).append(row)
        return [
            FrequencyCharges(
                frequency=frequency,
                charges=len(items),
                leases=len({item.lease_code for item in items}),
                monthly_cents=sum(item.monthly_cents for item in items),
            )
            for frequency, items in sorted(grouped.items())
        ]

    def by_property(self, rows: list[ChargeLine]) -> list[PropertyTotal]:
        """The same charges added by property, which is how a manager's budget is split.

        The open-ended count travels with the money because a property carrying most of its cost
        on charges nobody has stopped is the one that needs looking at first.
        """
        grouped: dict[str, list[ChargeLine]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            PropertyTotal(
                property_code=property_code,
                charges=len(lines),
                leases=len({line.lease_code for line in lines}),
                open_ended=sum(1 for line in lines if line.is_open_ended),
                monthly_cents=sum(line.monthly_cents for line in lines),
            )
            for property_code, lines in sorted(grouped.items())
        ]

    def totals(self, rows: list[ChargeLine]) -> tuple[int, Cents, int]:
        """How many charges, what they cost a month, and how many run with no end date."""
        return (
            len(rows),
            sum(row.monthly_cents for row in rows),
            sum(1 for row in rows if row.is_open_ended),
        )


@dataclass(frozen=True)
class MonthCharges:
    """One month's new charges: how many started and what they add a month."""

    month: str
    charges: int
    leases: int
    monthly_cents: Cents


def by_month(rows: list[ChargeLine]) -> list[MonthCharges]:
    """The charges in force by the month they started, earliest month first."""
    grouped: dict[str, list[ChargeLine]] = {}
    for row in rows:
        grouped.setdefault(row.start_date.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthCharges(
                month=month,
                charges=len(items),
                leases=len({item.lease_code for item in items}),
                monthly_cents=sum(item.monthly_cents for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )
