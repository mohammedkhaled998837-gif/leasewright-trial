"""One month of renewals: what was exercised, and what ran out unexercised.

The pipeline reports say what is in flight today. A property manager closing a month
asks a different question: which renewals landed this month, and which options reached
their deadline and were never taken. An option that lapsed is not an error - the tenant
may simply be leaving - but it is the month's decision and it should be readable after
the fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import month_period
from leasewright.models.enums import OptionKind, OptionStatus
from leasewright.models.options import OptionRecord
from leasewright.store.periods import parse_month
from leasewright.wiring import AuditedComponent

OPEN_RENEWALS_SQL = (
    "SELECT o.*, l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code "
    "FROM lease_options o "
    "JOIN tenancies l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE o.kind = ? AND o.status = ? AND l.through_date >= ? "
    "ORDER BY o.window_end, l.code"
)

EXERCISED_SQL = (
    "SELECT o.exercised_on, l.code AS lease_code, pt.legal_name AS tenant, "
    "p.code AS property_code, s.code AS successor_code, s.start_date AS successor_start "
    "FROM lease_options o "
    "JOIN tenancies l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "LEFT JOIN leases s ON s.unit_id = l.unit_id "
    "AND s.start_date = date(l.end_date, '+1 day') "
    "WHERE o.kind = ? AND o.status = ? AND substr(o.exercised_on, 1, 7) = ? "
    "ORDER BY o.exercised_on, l.code"
)

EXERCISED = "exercised"
LAPSED = "lapsed"


@dataclass(frozen=True)
class PropertyMonthRenewals:
    """One property's renewals in a month: how many landed and how many lapsed by default."""

    property_code: str
    renewals: int
    exercised: int
    lapsed: int


@dataclass(frozen=True)
class MonthRenewalRow:
    """One renewal that happened, or one decision the month took by default."""

    outcome: str
    lease_code: str
    tenant: str
    property_code: str
    when: date
    detail: str


class RenewalMonthService(AuditedComponent):
    """The renewals of one calendar month, exercised first and lapsed after."""

    def month(self, *, month: str) -> list[MonthRenewalRow]:
        chosen = parse_month(month)
        rows: list[MonthRenewalRow] = []
        for row in self._database.query(
            EXERCISED_SQL, (OptionKind.RENEWAL.value, OptionStatus.EXERCISED.value, chosen)
        ):
            start = row["successor_start"]
            detail = (
                "successor missing"
                if row["successor_code"] is None
                else f"successor {row['successor_code']} starts {start}"
            )
            rows.append(
                MonthRenewalRow(
                    outcome=EXERCISED,
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    when=date.fromisoformat(str(row["exercised_on"])[:10]),
                    detail=detail,
                )
            )
        period = month_period(int(chosen[:4]), int(chosen[5:]))
        for row in self._database.query(
            OPEN_RENEWALS_SQL,
            (OptionKind.RENEWAL.value, OptionStatus.OPEN.value, period.start.isoformat()),
        ):
            option = OptionRecord.from_row(row).as_option()
            deadline = option.notice_deadline
            if not period.start <= deadline <= period.end:
                continue
            rows.append(
                MonthRenewalRow(
                    outcome=LAPSED,
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    when=deadline,
                    detail=f"deadline {deadline.isoformat()} passed unexercised",
                )
            )
        return sorted(rows, key=lambda item: (item.when, item.lease_code))

    def by_property(self, rows: list[MonthRenewalRow]) -> list[PropertyMonthRenewals]:
        """The month's renewals added up per property, which is who chases the lapsed ones."""
        grouped: dict[str, list[MonthRenewalRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            PropertyMonthRenewals(
                property_code=property_code,
                renewals=len(items),
                exercised=sum(1 for item in items if item.outcome == EXERCISED),
                lapsed=sum(1 for item in items if item.outcome == LAPSED),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class OutcomeRenewals:
    """One outcome of a month's renewals: how many and what that means for the roll."""

    outcome: str
    renewals: int


def by_outcome(rows: list[MonthRenewalRow]) -> list[OutcomeRenewals]:
    """The month's renewals counted by outcome, so what lapsed by default is one line."""
    grouped: dict[str, list[MonthRenewalRow]] = {}
    for row in rows:
        grouped.setdefault(row.outcome, []).append(row)
    return [
        OutcomeRenewals(outcome=outcome, renewals=len(items))
        for outcome, items in sorted(grouped.items())
    ]
