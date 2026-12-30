"""The bad-debt provision an ageing implies: what each bucket is expected to lose.

An ageing states what is owed and how late it is, and an accountant turns that into a provision by
applying a rate to each bucket. Nothing in the product applied the rate, so the number a set of
accounts carries for doubtful debts was computed outside it and never reconciled back. This applies
a stated rate to each bucket and states the provision, with the rates it used on the record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from leasewright.money import Cents, apply_ratio
from leasewright.service.reports import AGING_BUCKETS, ReportService
from leasewright.wiring import AuditedComponent

DEFAULT_RATES_BP: dict[str, int] = {
    "current": 0,
    "1-30": 500,
    "31-60": 2_500,
    "61-90": 5_000,
    "90+": 10_000,
}


@dataclass(frozen=True)
class ProvisionRow:
    """One bucket: what is owed in it, the rate applied and the money set aside."""

    bucket: str
    invoices: int
    outstanding_cents: Cents
    rate_bp: int
    provision_cents: Cents


@dataclass(frozen=True)
class ProvisionBand:
    """One band of outstanding money: how many buckets sit in it and what is set aside."""

    band: str
    buckets: int
    outstanding_cents: Cents
    provision_cents: Cents


BANDS = ((100_000, "under a thousand"), (1_000_000, "under ten thousand"))


def band_for(outstanding_cents: Cents) -> str:
    """Which band a bucket's outstanding money falls in, the smallest first."""
    for limit, label in BANDS:
        if outstanding_cents <= limit:
            return label
    return "ten thousand and over"


@dataclass(frozen=True)
class LeaseProvisionRow:
    """One lease's share of the provision: what it owes, its worst bucket, what is set aside."""

    lease_code: str
    tenant: str
    outstanding_cents: Cents
    worst_bucket: str
    provision_cents: Cents


@dataclass(frozen=True)
class ProvisionReport:
    as_of: date
    rows: tuple[ProvisionRow, ...]

    @property
    def outstanding_cents(self) -> Cents:
        return sum(row.outstanding_cents for row in self.rows)

    @property
    def provision_cents(self) -> Cents:
        return sum(row.provision_cents for row in self.rows)


class ProvisionService(AuditedComponent):
    """The ageing, bucketed the way the ageing already buckets it, with a rate on each bucket."""

    def provision(
        self,
        *,
        as_of: date,
        rates_bp: dict[str, int] | None = None,
    ) -> ProvisionReport:
        rates = dict(DEFAULT_RATES_BP)
        if rates_bp is not None:
            rates.update(rates_bp)
        aging = ReportService(self._database, self._audit).aging(as_of=as_of)
        buckets: dict[str, list[int]] = {}
        for row in aging:
            buckets.setdefault(row.bucket, []).append(row.outstanding_cents)
        rows: list[ProvisionRow] = []
        for _, label in AGING_BUCKETS:
            if label not in buckets:
                continue
            outstanding = sum(buckets[label])
            rate = rates.get(label, 0)
            rows.append(
                ProvisionRow(
                    bucket=label,
                    invoices=len(buckets[label]),
                    outstanding_cents=outstanding,
                    rate_bp=rate,
                    provision_cents=apply_ratio(outstanding, rate, 10_000),
                )
            )
        return ProvisionReport(as_of=as_of, rows=tuple(rows))

    def by_lease(
        self,
        *,
        as_of: date,
        rates_bp: dict[str, int] | None = None,
    ) -> list[LeaseProvisionRow]:
        """The same rates applied per lease, which is the line a tenant ledger carries."""
        rates = dict(DEFAULT_RATES_BP)
        if rates_bp is not None:
            rates.update(rates_bp)
        aging = ReportService(self._database, self._audit).aging(as_of=as_of)
        by_lease: dict[str, dict[str, Any]] = {}
        for row in aging:
            entry = by_lease.setdefault(
                row.lease_code,
                {"tenant": row.tenant, "outstanding": 0, "provision": 0, "worst": "current"},
            )
            entry["outstanding"] = int(entry["outstanding"]) + row.outstanding_cents
            entry["provision"] = int(entry["provision"]) + apply_ratio(
                row.outstanding_cents, rates.get(row.bucket, 0), 10_000
            )
            if _bucket_order(row.bucket) > _bucket_order(str(entry["worst"])):
                entry["worst"] = row.bucket
        return [
            LeaseProvisionRow(
                lease_code=lease_code,
                tenant=str(values["tenant"]),
                outstanding_cents=int(values["outstanding"]),
                worst_bucket=str(values["worst"]),
                provision_cents=int(values["provision"]),
            )
            for lease_code, values in sorted(by_lease.items())
        ]


def _bucket_order(bucket: str) -> int:
    """Where a bucket sits in the ageing, so the worst one on a lease can be named."""
    for position, (_, label) in enumerate(AGING_BUCKETS):
        if label == bucket:
            return position
    return 0


def by_band(rows: list[ProvisionRow]) -> list[ProvisionBand]:
    """The buckets banded by how much is outstanding, the smallest band first."""
    grouped: dict[str, list[ProvisionRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.outstanding_cents), []).append(row)
    order = [label for _, label in BANDS] + ["ten thousand and over"]
    return [
        ProvisionBand(
            band=band,
            buckets=len(grouped[band]),
            outstanding_cents=sum(item.outstanding_cents for item in grouped[band]),
            provision_cents=sum(item.provision_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class RateProvision:
    """One rate applied: how many buckets carry it and what it sets aside."""

    rate_bp: int
    buckets: int
    outstanding_cents: Cents
    provision_cents: Cents


def by_rate(rows: list[ProvisionRow]) -> list[RateProvision]:
    """The provision read by the rate applied, the heaviest rate last."""
    grouped: dict[int, list[ProvisionRow]] = {}
    for row in rows:
        grouped.setdefault(row.rate_bp, []).append(row)
    return [
        RateProvision(
            rate_bp=rate,
            buckets=len(items),
            outstanding_cents=sum(item.outstanding_cents for item in items),
            provision_cents=sum(item.provision_cents for item in items),
        )
        for rate, items in sorted(grouped.items())
    ]
