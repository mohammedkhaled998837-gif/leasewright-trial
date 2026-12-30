"""What each tenant has been worth since the tenancy began, which is how a rent is judged.

A monthly rent compares two tenants on one month. A tenant who has paid for eight years at a modest
rent is worth more than one who signed high and left, and no report added the bills up per tenant.
This states what each tenant has been billed since its first invoice, with the months it spans and
the arrears still open against it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

VALUE_SQL = (
    "SELECT pt.legal_name AS tenant, p.code AS property_code, "
    "COALESCE(sum(i.total_cents), 0) AS billed, count(DISTINCT i.id) AS invoices, "
    "min(i.period_start) AS first_period, max(i.period_end) AS last_period, "
    "COALESCE(sum(CASE WHEN b.status NOT IN ('draft', 'void') "
    "THEN b.outstanding_cents ELSE 0 END), 0) AS outstanding "
    "FROM invoices i JOIN invoice_balances b ON b.invoice_id = i.id "
    "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id JOIN parties pt ON pt.id = l.party_id "
    "WHERE i.status != 'void' AND (? IS NULL OR p.code = ?) "
    "GROUP BY pt.legal_name, p.code "
    "ORDER BY billed DESC"
)


@dataclass(frozen=True)
class ValueRow:
    """One tenant's billing history on one property."""

    tenant: str
    property_code: str
    invoices: int
    billed_cents: Cents
    outstanding_cents: Cents
    first_period: date
    last_period: date

    @property
    def collected_cents(self) -> Cents:
        return max(self.billed_cents - self.outstanding_cents, 0)

    @property
    def months(self) -> int:
        span = (self.last_period.year - self.first_period.year) * 12
        return max(span + self.last_period.month - self.first_period.month + 1, 1)

    @property
    def per_month_cents(self) -> Cents:
        return self.billed_cents // self.months


@dataclass(frozen=True)
class ValueTotal:
    """The book's billing history across the tenants on it."""

    tenants: int
    billed_cents: Cents
    outstanding_cents: Cents


class TenantValueService(AuditedComponent):
    """One grouped query over the invoices each tenant was ever issued."""

    def rows(self, *, property_code: str | None = None) -> tuple[list[ValueRow], ValueTotal]:
        found = self._database.query(VALUE_SQL, (property_code, property_code))
        rows = [
            ValueRow(
                tenant=row["tenant"],
                property_code=row["property_code"],
                invoices=int(row["invoices"]),
                billed_cents=int(row["billed"]),
                outstanding_cents=int(row["outstanding"]),
                first_period=date.fromisoformat(str(row["first_period"])),
                last_period=date.fromisoformat(str(row["last_period"])),
            )
            for row in found
        ]
        total = ValueTotal(
            tenants=len(rows),
            billed_cents=sum(row.billed_cents for row in rows),
            outstanding_cents=sum(row.outstanding_cents for row in rows),
        )
        return rows, total
