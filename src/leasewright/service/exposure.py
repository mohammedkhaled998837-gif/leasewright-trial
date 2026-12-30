"""What a tenant owes, and what stands behind it.

Arrears answer "who owes us" and the deposit and the guarantee answer "what covers it", and
neither answers the question a credit meeting asks: after the deposit and the guarantee, how
much of this is ours to lose. This walks the open invoices, adds what each lease holds as a
deposit and what its guarantors cap, and reports the uncovered part per tenant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.arrears import ArrearsService
from leasewright.store.deposits import DepositStore
from leasewright.store.guarantees import GuarantorStore
from leasewright.wiring import AuditedComponent

LEASE_ID_SQL = "SELECT id FROM leases WHERE code = ?"


@dataclass(frozen=True)
class ExposureRow:
    """One tenant's position: what is owed, what covers it, and what is uncovered."""

    tenant: str
    property_code: str
    leases: int
    outstanding_cents: Cents
    deposit_held_cents: Cents
    guarantee_cents: Cents
    uncovered_cents: Cents
    uncapped_guarantee: bool


@dataclass(frozen=True)
class ExposureTotal:
    property_code: str
    tenants: int
    outstanding_cents: Cents
    uncovered_cents: Cents


@dataclass(frozen=True)
class ExposureBand:
    """One band of uncovered money: how many tenants sit in it and what it comes to."""

    band: str
    tenants: int
    uncovered_cents: Cents


BANDS = ((0, "fully covered"), (100_000, "under a thousand"), (1_000_000, "under ten thousand"))


def band_for(uncovered_cents: Cents) -> str:
    """Which band an exposure falls in, the covered ones first."""
    for limit, label in BANDS:
        if uncovered_cents <= limit:
            return label
    return "ten thousand and over"


class ExposureService(AuditedComponent):
    """Arrears per lease, plus the deposit and the guarantee behind each one."""

    def exposure(self, *, as_of: date, property_code: str | None = None) -> list[ExposureRow]:
        arrears = ArrearsService(self._database, self._audit).by_lease(
            as_of=as_of, property_code=property_code
        )
        deposits = DepositStore(self._database, self._audit)
        guarantees = GuarantorStore(self._database, self._audit)
        by_tenant: dict[tuple[str, str], dict[str, int | bool]] = {}
        for row in arrears:
            lease_row = self._database.query_one(LEASE_ID_SQL, (row.lease_code,))
            if lease_row is None:
                continue
            lease_id = int(lease_row["id"])
            key = (row.tenant, row.property_code)
            entry = by_tenant.setdefault(
                key,
                {
                    "leases": 0,
                    "outstanding": 0,
                    "deposit": 0,
                    "guarantee": 0,
                    "uncapped": False,
                },
            )
            entry["leases"] = _as_int(entry["leases"]) + 1
            entry["outstanding"] = _as_int(entry["outstanding"]) + row.outstanding_cents
            entry["deposit"] = _as_int(entry["deposit"]) + deposits.ledger(lease_id).held_cents
            for guarantor in guarantees.all(lease_id):
                if guarantor.cap_cents is None:
                    entry["uncapped"] = True
                else:
                    entry["guarantee"] = _as_int(entry["guarantee"]) + guarantor.cap_cents
        found: list[ExposureRow] = []
        for (tenant, property_code_value), entry in sorted(by_tenant.items()):
            outstanding = _as_int(entry["outstanding"])
            covered = _as_int(entry["deposit"]) + _as_int(entry["guarantee"])
            uncapped = entry["uncapped"] is True
            found.append(
                ExposureRow(
                    tenant=tenant,
                    property_code=property_code_value,
                    leases=_as_int(entry["leases"]),
                    outstanding_cents=outstanding,
                    deposit_held_cents=_as_int(entry["deposit"]),
                    guarantee_cents=_as_int(entry["guarantee"]),
                    uncovered_cents=0 if uncapped else max(outstanding - covered, 0),
                    uncapped_guarantee=uncapped,
                )
            )
        return found

    def by_band(self, rows: list[ExposureRow]) -> list[ExposureBand]:
        """The exposure banded by how much of it is uncovered, the covered tenants first."""
        grouped: dict[str, list[ExposureRow]] = {}
        for row in rows:
            grouped.setdefault(band_for(row.uncovered_cents), []).append(row)
        order = [label for _, label in BANDS] + ["ten thousand and over"]
        return [
            ExposureBand(
                band=band,
                tenants=len(grouped[band]),
                uncovered_cents=sum(item.uncovered_cents for item in grouped[band]),
            )
            for band in order
            if band in grouped
        ]

    def totals(self, rows: list[ExposureRow]) -> list[ExposureTotal]:
        """The same rows added up per property, which is the number a report quotes."""
        by_property: dict[str, list[ExposureRow]] = {}
        for row in rows:
            by_property.setdefault(row.property_code, []).append(row)
        return [
            ExposureTotal(
                property_code=property_code,
                tenants=len(items),
                outstanding_cents=sum(item.outstanding_cents for item in items),
                uncovered_cents=sum(item.uncovered_cents for item in items),
            )
            for property_code, items in sorted(by_property.items())
        ]


def _as_int(value: int | bool) -> int:
    """The counter behind one tenant, which starts at zero and only ever counts up."""
    return value if isinstance(value, int) else int(value)


@dataclass(frozen=True)
class CoverGroup:
    """One kind of cover a tenant has: how many tenants and what is left uncovered."""

    cover: str
    tenants: int
    outstanding_cents: Cents
    uncovered_cents: Cents


def cover_of(row: ExposureRow) -> str:
    """What a tenant's position is actually covered by, the weakest cover named first."""
    if row.deposit_held_cents > 0 and row.guarantee_cents > 0:
        return "deposit and guarantee"
    if row.guarantee_cents > 0:
        return "guarantee only"
    if row.deposit_held_cents > 0:
        return "deposit only"
    return "nothing at all"


COVER_ORDER = ("nothing at all", "deposit only", "guarantee only", "deposit and guarantee")


def by_cover(rows: list[ExposureRow]) -> list[CoverGroup]:
    """The exposure added up by what covers it, the tenants with no cover first."""
    grouped: dict[str, list[ExposureRow]] = {}
    for row in rows:
        grouped.setdefault(cover_of(row), []).append(row)
    return [
        CoverGroup(
            cover=cover,
            tenants=len(grouped[cover]),
            outstanding_cents=sum(item.outstanding_cents for item in grouped[cover]),
            uncovered_cents=sum(item.uncovered_cents for item in grouped[cover]),
        )
        for cover in COVER_ORDER
        if cover in grouped
    ]
