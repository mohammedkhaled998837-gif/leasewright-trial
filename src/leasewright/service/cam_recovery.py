"""How much of each CAM pool came back: allocated to the tenants, billed, and collected.

A pool reconciles lease by lease, which is what a true-up works from. The manager who funded the
pool asks a different question: of what this year cost, how much was ever put on a tenant, how
much of that reached an invoice, and how much of the invoice was paid. Those three ratios are
where a pool leaks, and no single report stated them together.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.models.enums import ChargeKind, InvoiceStatus
from leasewright.money import Cents, apply_ratio, remainder
from leasewright.service.movements import movements
from leasewright.store.cam import CamPoolStore
from leasewright.store.portfolio import PropertyStore
from leasewright.wiring import AuditedComponent

# A payment settles a whole invoice. Apply its paid fraction once to the
# pre-tax CAM supply, even when the document includes rent or several CAM lines.
RECOVERY_SQL = """
SELECT b.applied_cents, b.total_cents, sum(il.amount_cents) +
       CASE WHEN i.cam_pool_id IS NULL THEN coalesce((
           SELECT sum(t.amount_cents) FROM cam_true_ups t
           WHERE t.invoice_id=i.id AND t.pool_id=? AND t.applied_on <= (SELECT day FROM cutoff)
       ),0) ELSE 0 END AS billed
FROM invoice_lines il JOIN documents i ON i.id=il.invoice_id
JOIN balances b ON i.id=b.invoice_id JOIN charge_codes c ON c.id=il.charge_code_id
WHERE c.kind=? AND i.status!=? AND (i.cam_pool_id=? OR
      (i.cam_pool_id IS NULL AND i.period_start>=? AND i.period_end<=?))
AND i.lease_id IN (SELECT lease_id FROM cam_allocations WHERE pool_id=?)
GROUP BY i.id
"""


@dataclass(frozen=True)
class StatusRecovery:
    """One pool status read together: how many pools and how much of the cost came back."""

    status: str
    pools: int
    total_cents: Cents
    allocated_cents: Cents
    collected_cents: Cents


@dataclass(frozen=True)
class CamRecoveryRow:
    """One pool: what it cost, what was put on a tenant, what was billed and what was paid."""

    property_code: str
    fiscal_year: int
    name: str
    status: str
    total_cents: Cents
    allocated_cents: Cents
    billed_cents: Cents
    collected_cents: Cents
    allocation_bp: int
    billing_bp: int
    collection_bp: int


class CamRecoveryService(AuditedComponent):
    """The pool's total, its allocations and the two invoice queries the reconciliation uses."""

    def recovery(
        self, *, fiscal_year: int | None = None, property_code: str | None = None
    ) -> list[CamRecoveryRow]:
        property_id = None
        if property_code is not None:
            property_id = PropertyStore(self._database, self._audit).by_code(property_code).id
        pools = CamPoolStore(self._database, self._audit).all(property_id=property_id)
        names = {
            row["id"]: row["code"]
            for row in self._database.query("SELECT id, code FROM properties")
        }
        found: list[CamRecoveryRow] = []
        for pool in pools:
            if fiscal_year is not None and pool.fiscal_year != fiscal_year:
                continue
            allocations = CamPoolStore(self._database, self._audit).allocations(pool.id)
            allocated = sum(allocation.amount_cents for allocation in allocations)
            period = CamPoolStore(self._database, self._audit).fiscal_period(pool)
            window = (
                pool.id,
                ChargeKind.CAM.value,
                InvoiceStatus.VOID.value,
                pool.id,
                period.start.isoformat(),
                period.end.isoformat(),
                pool.id,
            )
            bills = movements(self._database, RECOVERY_SQL, window, through=period.end)
            billed = sum(int(bill["billed"]) for bill in bills)
            collected = sum(
                apply_ratio(bill["billed"], bill["applied_cents"], bill["total_cents"])
                for bill in bills
                if bill["total_cents"] > 0
            )
            found.append(
                CamRecoveryRow(
                    property_code=names.get(pool.property_id, str(pool.property_id)),
                    fiscal_year=pool.fiscal_year,
                    name=pool.name,
                    status=pool.status.value,
                    total_cents=pool.total_cents,
                    allocated_cents=allocated,
                    billed_cents=billed,
                    collected_cents=collected,
                    allocation_bp=_share(allocated, pool.total_cents),
                    billing_bp=_share(billed, allocated),
                    collection_bp=_share(collected, billed),
                )
            )
        return found

    def by_status(self, rows: list[CamRecoveryRow]) -> list[StatusRecovery]:
        """The pools read by status, which is how far each one has got through its billing."""
        grouped: dict[str, list[CamRecoveryRow]] = {}
        for row in rows:
            grouped.setdefault(row.status, []).append(row)
        return [
            StatusRecovery(
                status=status,
                pools=len(items),
                total_cents=sum(item.total_cents for item in items),
                allocated_cents=sum(item.allocated_cents for item in items),
                collected_cents=sum(item.collected_cents for item in items),
            )
            for status, items in sorted(grouped.items())
        ]


def _share(part: Cents, whole: Cents) -> int:
    """``part`` of ``whole`` in basis points, with nothing to divide meaning nothing recovered."""
    if whole <= 0:
        return 0
    return apply_ratio(10_000, part, whole)


@dataclass(frozen=True)
class PropertyRecovery:
    """One property's pools added up: cost, what reached a tenant, and what was collected."""

    property_code: str
    pools: int
    total_cents: Cents
    billed_cents: Cents
    collected_cents: Cents

    @property
    def recovery_bp(self) -> int:
        """What share of the cost the tenants have actually paid, which is the number to chase."""
        if self.total_cents <= 0:
            return 0
        return self.collected_cents * 10_000 // self.total_cents


def by_property(rows: list[CamRecoveryRow]) -> list[PropertyRecovery]:
    """The pools added up per property, worst recovery first, so the property to chase leads."""
    grouped: dict[str, list[CamRecoveryRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyRecovery(
                property_code=property_code,
                pools=len(lines),
                total_cents=sum(line.total_cents for line in lines),
                billed_cents=sum(line.billed_cents for line in lines),
                collected_cents=sum(line.collected_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (item.recovery_bp, item.property_code),
    )


@dataclass(frozen=True)
class YearRecovery:
    """One fiscal year's pools: what they cost and how much of it reached the tenants."""

    fiscal_year: int
    pools: int
    total_cents: Cents
    billed_cents: Cents
    collected_cents: Cents

    @property
    def recovery_bp(self) -> int:
        """What share of the year's cost the tenants have paid, which is the year's open balance."""
        if self.total_cents <= 0:
            return 0
        return self.collected_cents * 10_000 // self.total_cents


def by_year(rows: list[CamRecoveryRow]) -> list[YearRecovery]:
    """The pools added up per fiscal year, most recent first, so an old balance is not lost."""
    grouped: dict[int, list[CamRecoveryRow]] = {}
    for row in rows:
        grouped.setdefault(row.fiscal_year, []).append(row)
    return sorted(
        (
            YearRecovery(
                fiscal_year=fiscal_year,
                pools=len(lines),
                total_cents=sum(line.total_cents for line in lines),
                billed_cents=sum(line.billed_cents for line in lines),
                collected_cents=sum(line.collected_cents for line in lines),
            )
            for fiscal_year, lines in grouped.items()
        ),
        key=lambda item: -item.fiscal_year,
    )


@dataclass(frozen=True)
class UnallocatedPool:
    """One pool whose cost did not reach the tenants in full, and what the landlord keeps."""

    property_code: str
    fiscal_year: int
    name: str
    total_cents: Cents
    allocated_cents: Cents

    @property
    def unallocated_cents(self) -> Cents:
        """What nobody was charged for: the cost the landlord carries on this pool."""
        pool_total: Cents = self.total_cents
        return pool_total - self.allocated_cents

    @property
    def allocated_bp(self) -> int:
        """How much of the pool reached a tenant, which is the share that will come back."""
        if self.total_cents <= 0:
            return 0
        return self.allocated_cents * 10_000 // self.total_cents


def unallocated(rows: list[CamRecoveryRow]) -> list[UnallocatedPool]:
    """The pools with cost left unallocated, largest gap first, which is the money to chase."""
    return sorted(
        (
            UnallocatedPool(
                property_code=row.property_code,
                fiscal_year=row.fiscal_year,
                name=row.name,
                total_cents=row.total_cents,
                allocated_cents=row.allocated_cents,
            )
            for row in rows
            if row.total_cents > row.allocated_cents
        ),
        key=lambda item: (-item.unallocated_cents, item.property_code, item.name),
    )


@dataclass(frozen=True)
class RecoveryBand:
    """One band of unallocated cost: how many pools sit in it and what never reached a tenant."""

    band: str
    pools: int
    unallocated_cents: Cents


BANDS = ((0, "fully allocated"), (100_000, "under a thousand"), (1_000_000, "under ten thousand"))


def band_for(unallocated_cents: Cents) -> str:
    """Which band a pool's unallocated cost falls in, the fully allocated ones first."""
    for limit, label in BANDS:
        if unallocated_cents <= limit:
            return label
    return "ten thousand and over"


def by_recovery_band(rows: list[CamRecoveryRow]) -> list[RecoveryBand]:
    """The pools banded by how much of their cost never reached a tenant, allocated first."""
    grouped: dict[str, list[CamRecoveryRow]] = {}
    for row in rows:
        band = band_for(remainder(row.total_cents, row.allocated_cents))
        grouped.setdefault(band, []).append(row)
    order = [label for _, label in BANDS] + ["ten thousand and over"]
    return [
        RecoveryBand(
            band=band,
            pools=len(grouped[band]),
            unallocated_cents=sum(
                remainder(item.total_cents, item.allocated_cents) for item in grouped[band]
            ),
        )
        for band in order
        if band in grouped
    ]
