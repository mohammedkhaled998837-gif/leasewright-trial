"""CAM pools that have not recovered what they cost, and what each one still has to bill.

Allocating a pool puts a share on each lease; it does not put the money on the tenant's account, and
the tool refuses to close a pool whose leases still owe a difference. So the job list is the pools
with money open, whatever stage they have reached, and until one is trued up the landlord has paid a
cost the leases agreed to share. This lists them, largest balance first, so the run is planned.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.models.enums import CamPoolStatus
from leasewright.money import Cents
from leasewright.service.cam_reconciliation import CamReconciliationService
from leasewright.store.cam import CamPoolStore
from leasewright.store.portfolio import PropertyStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class TrueUpQueueRow:
    """One pool: what it cost, what reached the tenants, and what is still to recover."""

    pool_id: int
    property_code: str
    fiscal_year: int
    name: str
    status: str
    total_cents: Cents
    billed_cents: Cents
    open_cents: Cents

    @property
    def recovered_bp(self) -> int:
        """How much of the cost reached a tenant, so the queue reads by how far behind it is."""
        if self.total_cents <= 0:
            return 0
        return self.billed_cents * 10_000 // self.total_cents

    @property
    def needs_true_up(self) -> bool:
        """A pool with money open is one the office still has to bill, at whatever stage it is."""
        return self.open_cents > 0


class CamTrueUpQueueService(AuditedComponent):
    """The pools on file, priced against what has actually reached a tenant."""

    def queue(
        self,
        *,
        property_code: str | None = None,
        fiscal_year: int | None = None,
        as_of: date | None = None,
    ) -> list[TrueUpQueueRow]:
        """Every pool that still has money open, largest balance first.

        ``as_of`` is accepted so the report has the same shape as the others; a pool's open money is
        read from its reconciliation, which does not depend on the day it is asked about.
        """
        del as_of
        properties = {item.code: item for item in PropertyStore(self._database, self._audit).all()}
        pools = CamPoolStore(self._database, self._audit)
        found: list[TrueUpQueueRow] = []
        for property_record in properties.values():
            if property_code is not None and property_record.code != property_code:
                continue
            for pool in pools.all(property_id=property_record.id):
                if fiscal_year is not None and pool.fiscal_year != fiscal_year:
                    continue
                if pool.status is CamPoolStatus.DRAFT:
                    continue
                reconciliation = CamReconciliationService(self._database, self._audit).reconcile(
                    pool.id
                )
                billed = reconciliation.billed_cents + reconciliation.true_up_cents
                found.append(
                    TrueUpQueueRow(
                        pool_id=pool.id,
                        property_code=property_record.code,
                        fiscal_year=pool.fiscal_year,
                        name=pool.name,
                        status=pool.status.value,
                        total_cents=pool.total_cents,
                        billed_cents=billed,
                        open_cents=pool.total_cents - billed,
                    )
                )
        return sorted(
            found,
            key=lambda row: (-row.open_cents, row.fiscal_year, row.property_code, row.name),
        )

    def totals(self, rows: list[TrueUpQueueRow]) -> tuple[int, Cents, int]:
        """How many pools, what they still have to recover, and how many still need a true-up."""
        return (
            len(rows),
            sum(row.open_cents for row in rows),
            sum(1 for row in rows if row.needs_true_up),
        )


@dataclass(frozen=True)
class PropertyTrueUps:
    """One property's pools: what they cost, what was billed, and what is still to recover."""

    property_code: str
    pools: int
    total_cents: Cents
    billed_cents: Cents
    open_cents: Cents

    @property
    def recovered_bp(self) -> int:
        """How much of the cost has been billed out, which is the progress on the true-up."""
        if self.total_cents <= 0:
            return 0
        return self.billed_cents * 10_000 // self.total_cents


def by_property(rows: list[TrueUpQueueRow]) -> list[PropertyTrueUps]:
    """The open recovery per property, the largest balance first, so billing goes in that order."""
    grouped: dict[str, list[TrueUpQueueRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyTrueUps(
                property_code=property_code,
                pools=len(lines),
                total_cents=sum(line.total_cents for line in lines),
                billed_cents=sum(line.billed_cents for line in lines),
                open_cents=sum(line.open_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.open_cents, item.property_code),
    )


@dataclass(frozen=True)
class YearTrueUps:
    """One fiscal year's pools: what they cost and what is still to recover."""

    fiscal_year: int
    pools: int
    total_cents: Cents
    open_cents: Cents

    @property
    def recovered_bp(self) -> int:
        """How much of the year's cost has been billed out, which is the progress on it."""
        if self.total_cents <= 0:
            return 0
        return (self.total_cents - self.open_cents) * 10_000 // self.total_cents


def by_year(rows: list[TrueUpQueueRow]) -> list[YearTrueUps]:
    """The open recovery per fiscal year, most recent first, so a stale year is not left behind."""
    grouped: dict[int, list[TrueUpQueueRow]] = {}
    for row in rows:
        grouped.setdefault(row.fiscal_year, []).append(row)
    return sorted(
        (
            YearTrueUps(
                fiscal_year=fiscal_year,
                pools=len(lines),
                total_cents=sum(line.total_cents for line in lines),
                open_cents=sum(line.open_cents for line in lines),
            )
            for fiscal_year, lines in grouped.items()
        ),
        key=lambda item: -item.fiscal_year,
    )


@dataclass(frozen=True)
class OpenBand:
    """One band of open cost: how many pools sit in it and what is still to recover."""

    band: str
    pools: int
    open_cents: Cents


BANDS = ((0, "fully recovered"), (100_000, "under a thousand"), (1_000_000, "under ten thousand"))


def band_for(open_cents: Cents) -> str:
    """Which band a pool's open cost falls in, the recovered ones first."""
    for limit, label in BANDS:
        if open_cents <= limit:
            return label
    return "ten thousand and over"


def by_band(rows: list[TrueUpQueueRow]) -> list[OpenBand]:
    """The pools banded by how much is still to recover, the recovered ones first."""
    grouped: dict[str, list[TrueUpQueueRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.open_cents), []).append(row)
    order = [label for _, label in BANDS] + ["ten thousand and over"]
    return [
        OpenBand(
            band=band,
            pools=len(grouped[band]),
            open_cents=sum(item.open_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class StatusQueue:
    """One pool status: how many pools are in it and what is still open to bill."""

    status: str
    pools: int
    total_cents: Cents
    open_cents: Cents


def by_status(rows: list[TrueUpQueueRow]) -> list[StatusQueue]:
    """The queue added up per pool status, the most still to recover first."""
    grouped: dict[str, list[TrueUpQueueRow]] = {}
    for row in rows:
        grouped.setdefault(row.status, []).append(row)
    return sorted(
        (
            StatusQueue(
                status=status,
                pools=len(items),
                total_cents=sum(item.total_cents for item in items),
                open_cents=sum(item.open_cents for item in items),
            )
            for status, items in grouped.items()
        ),
        key=lambda item: (-item.open_cents, item.status),
    )
