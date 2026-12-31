"""How each tenant actually pays: how late, how often on time, and how late the worst was.

Arrears say who owes money today. A tenant can owe nothing today and still be the one who pays
three weeks after every due date, and the way to see that is the history rather than the balance.
This walks every application of a payment to an invoice, prices it against the invoice's due date,
and states the average delay, the share paid on time and the worst one, per tenant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import apply_ratio
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

APPLICATIONS_SQL = (
    "SELECT pt.legal_name AS tenant, p.code AS property_code, i.due_date, a.applied_on "
    "FROM matches a JOIN payments pay ON pay.id = a.payment_id "
    "JOIN invoices i ON i.id = a.invoice_id JOIN leases l ON l.id = i.lease_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties pr ON pr.id = u.property_id "
    "JOIN properties p ON p.id = pr.id "
    "WHERE a.applied_on >= ? AND a.applied_on <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY a.applied_on, a.payment_id"
)


@dataclass(frozen=True)
class PaymentBehaviourRow:
    """One tenant's payment history: how many, how late on average, and the worst one."""

    tenant: str
    property_code: str
    payments: int
    on_time: int
    average_days_late: int
    worst_days_late: int
    on_time_bp: int


class PaymentBehaviourService(AuditedComponent):
    """One query over the applications; the arithmetic is the difference between two dates."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[PaymentBehaviourRow]:
        grouped: dict[tuple[str, str], list[int]] = {}
        for row in movements(
            self._database,
            APPLICATIONS_SQL,
            (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
        ):
            due = date.fromisoformat(row["due_date"])
            applied = date.fromisoformat(row["applied_on"])
            grouped.setdefault((row["tenant"], row["property_code"]), []).append(
                (applied - due).days
            )
        found: list[PaymentBehaviourRow] = []
        for (tenant, property_code_value), delays in grouped.items():
            on_time = sum(1 for delay in delays if delay <= 0)
            found.append(
                PaymentBehaviourRow(
                    tenant=tenant,
                    property_code=property_code_value,
                    payments=len(delays),
                    on_time=on_time,
                    average_days_late=sum(delays) // len(delays),
                    worst_days_late=max(delays),
                    on_time_bp=apply_ratio(10_000, on_time, len(delays)),
                )
            )
        return sorted(found, key=lambda row: (-row.average_days_late, row.tenant))


@dataclass(frozen=True)
class PropertyBehaviour:
    """One property's payment record, weighted by how many payments it covers."""

    property_code: str
    tenants: int
    payments: int
    on_time: int
    worst_days_late: int

    @property
    def on_time_bp(self) -> int:
        if self.payments <= 0:
            return 0
        return self.on_time * 10_000 // self.payments

    @property
    def late_bp(self) -> int:
        """The share of payments that arrived late, which is the number a manager watches."""
        return 10_000 - self.on_time_bp


def by_property(rows: list[PaymentBehaviourRow]) -> list[PropertyBehaviour]:
    """The same history added up per property, so a portfolio can be compared with itself.

    Weighted by payments rather than averaged over tenants: a property with one tenant who pays
    late and ninety who pay on time is not the same as one where half of them do.
    """
    grouped: dict[str, list[PaymentBehaviourRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyBehaviour(
                property_code=property_code,
                tenants=len(lines),
                payments=sum(line.payments for line in lines),
                on_time=sum(line.on_time for line in lines),
                worst_days_late=max(line.worst_days_late for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (item.on_time_bp, item.property_code),
    )


@dataclass(frozen=True)
class BehaviourBand:
    """One average lateness band: how many sit in it and what they come to."""

    band: str
    rows: int
    late_days: int


BANDS = ((30, "inside 30 days"), (60, "31 to 60 days"), (90, "61 to 90 days"))


def band_for(average_days_late: int) -> str:
    """Which band a row falls in, the freshest first."""
    for limit, label in BANDS:
        if average_days_late <= limit:
            return label
    return "over 90 days"


def by_band(rows: list[PaymentBehaviourRow]) -> list[BehaviourBand]:
    """The rows banded by average lateness, the freshest band first."""
    grouped: dict[str, list[PaymentBehaviourRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.average_days_late), []).append(row)
    order = [label for _, label in BANDS] + ["over 90 days"]
    return [
        BehaviourBand(
            band=band,
            rows=len(grouped[band]),
            late_days=sum(item.average_days_late for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class WorstBand:
    """One band of worst lateness: how many tenants went that late and the rent they owe."""

    band: str
    tenants: int
    late_days: int


WORST_BANDS = ((0, "always on time"), (7, "inside a week"), (30, "inside a month"))


def worst_band_for(worst_days_late: int) -> str:
    """Which band a tenant's worst payment falls in, the promptest first."""
    for limit, label in WORST_BANDS:
        if worst_days_late <= limit:
            return label
    return "over a month"


def by_worst(rows: list[PaymentBehaviourRow]) -> list[WorstBand]:
    """The tenants banded by how late their worst payment was, the promptest first."""
    grouped: dict[str, list[PaymentBehaviourRow]] = {}
    for row in rows:
        grouped.setdefault(worst_band_for(row.worst_days_late), []).append(row)
    order = [label for _, label in WORST_BANDS] + ["over a month"]
    return [
        WorstBand(
            band=band,
            tenants=len(grouped[band]),
            late_days=sum(item.worst_days_late for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
