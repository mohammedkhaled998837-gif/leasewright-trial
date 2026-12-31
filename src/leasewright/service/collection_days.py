"""How long a month's money took: the days between an invoice and the cash that settled it.

Arrears say what is still owed and the cash reports say what came in; neither says how long the
money took, which is the number a lender reads as the portfolio's payment behaviour. This pairs
every application with the invoice it settled and the day that invoice was issued, groups the pairs
by the month the cash arrived, and states the weighted days and the worst one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents, apply_ratio
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

SETTLEMENTS_SQL = (
    "SELECT substr(a.applied_on, 1, 7) AS month, i.issue_date, a.applied_on, a.amount_cents, "
    "p.code AS property_code "
    "FROM matches a JOIN invoices i ON i.id = a.invoice_id "
    "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE a.applied_on >= ? AND a.applied_on <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY a.applied_on, a.payment_id"
)


@dataclass(frozen=True)
class CollectionDaysRow:
    """One month of cash: how much settled, how many days it took on average, and the worst."""

    month: str
    settlements: int
    settled_cents: Cents
    average_days: int
    worst_days: int


class CollectionDaysService(AuditedComponent):
    """One query over the settlements; the days are the difference between two dates."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[CollectionDaysRow]:
        by_month: dict[str, list[tuple[int, Cents]]] = {}
        for row in movements(
            self._database,
            SETTLEMENTS_SQL,
            (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
        ):
            issued = date.fromisoformat(row["issue_date"])
            applied = date.fromisoformat(row["applied_on"])
            by_month.setdefault(row["month"], []).append(
                ((applied - issued).days, int(row["amount_cents"]))
            )
        found: list[CollectionDaysRow] = []
        for month, items in sorted(by_month.items()):
            settled = sum(amount for _, amount in items)
            weighted = sum(days * amount for days, amount in items)
            found.append(
                CollectionDaysRow(
                    month=month,
                    settlements=len(items),
                    settled_cents=settled,
                    average_days=0 if settled <= 0 else apply_ratio(weighted, 1, settled),
                    worst_days=max(days for days, _ in items),
                )
            )
        return found


@dataclass(frozen=True)
class SpeedBand:
    """One band of collection speed: how many months settled that fast and what they brought in."""

    band: str
    months: int
    settled_cents: Cents


BANDS = ((7, "inside a week"), (30, "inside a month"), (60, "inside two months"))


def band_for(average_days: int) -> str:
    """Which band a month's collection speed falls in, the fastest first."""
    for limit, label in BANDS:
        if average_days <= limit:
            return label
    return "slower than two months"


def by_band(rows: list[CollectionDaysRow]) -> list[SpeedBand]:
    """The months banded by how fast their cash settled, the fastest first."""
    grouped: dict[str, list[CollectionDaysRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.average_days), []).append(row)
    order = [label for _, label in BANDS] + ["slower than two months"]
    return [
        SpeedBand(
            band=band,
            months=len(grouped[band]),
            settled_cents=sum(item.settled_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
