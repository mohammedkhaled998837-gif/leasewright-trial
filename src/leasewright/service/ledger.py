"""One line per invoice line in a window: the export an accountant posts into a ledger.

The income report adds the billing up by charge code and the invoice list states one total per
invoice, and neither is a line an accountant can post: a ledger wants the date, the account, the
tenant and the amount on one row. This states exactly that, per line, with the totals per charge
code underneath, so a month's billing can be posted without retyping a report.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

LINES_SQL = (
    "SELECT i.number AS invoice_number, il.day AS issue_date, "
    "CASE WHEN il.kind='invoice' THEN b.status ELSE il.kind END AS status, l.code AS lease_code, "
    "pt.legal_name AS tenant, p.code AS property_code, c.code AS charge_code, "
    "il.description, il.period_start, il.period_end, il.amount_cents, il.taxable "
    "FROM posting_lines il JOIN invoices i ON i.id = il.invoice_id "
    "JOIN codes c ON c.id IS il.charge_code_id "
    "LEFT JOIN balances b ON b.invoice_id=i.id "
    "JOIN leases l ON l.id = i.lease_id JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE il.posting_day BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY il.day, i.number, il.id"
)


@dataclass(frozen=True)
class LedgerLine:
    """One posting line: when it was issued, which account it hits, who owes it and how much."""

    invoice_number: str
    issue_date: date
    status: str
    lease_code: str
    tenant: str
    property_code: str
    charge_code: str
    description: str
    period_start: date
    period_end: date
    amount_cents: Cents
    taxable: bool


@dataclass(frozen=True)
class LedgerLineTotal:
    """One account's share of the window, split by whether the lines carry tax."""

    charge_code: str
    lines: int
    amount_cents: Cents
    taxable_cents: Cents

    @property
    def exempt_cents(self) -> Cents:
        return self.amount_cents - self.taxable_cents


class LedgerService(AuditedComponent):
    """One query over the lines; the totals are the same rows added up per charge code."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[LedgerLine]:
        return [
            LedgerLine(
                invoice_number=row["invoice_number"],
                issue_date=date.fromisoformat(row["issue_date"]),
                status=row["status"],
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                charge_code=row["charge_code"],
                description=row["description"],
                period_start=date.fromisoformat(row["period_start"]),
                period_end=date.fromisoformat(row["period_end"]),
                amount_cents=int(row["amount_cents"]),
                taxable=bool(row["taxable"]),
            )
            for row in movements(
                self._database,
                LINES_SQL,
                (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
                through=to_date,
                monthly=True,
            )
        ]

    def totals(self, rows: list[LedgerLine]) -> list[LedgerLineTotal]:
        """The window added up per charge code, which is the account the ledger posts to."""
        return self.by_account(rows)

    def by_account(self, rows: list[LedgerLine]) -> list[LedgerLineTotal]:
        """The same rows per account, with the taxable money kept apart from the exempt.

        A ledger posts tax on the taxable lines only, so an account total that mixes the two cannot
        be checked against the tax the period declared; the split is stated beside the total.
        """
        by_code: dict[str, list[LedgerLine]] = {}
        for row in rows:
            by_code.setdefault(row.charge_code, []).append(row)
        return [
            LedgerLineTotal(
                charge_code=code,
                lines=len(items),
                amount_cents=sum(item.amount_cents for item in items),
                taxable_cents=sum(item.amount_cents for item in items if item.taxable),
            )
            for code, items in sorted(by_code.items())
        ]


@dataclass(frozen=True)
class PropertyPosting:
    """One property's share of the window: how many lines, and what they post."""

    property_code: str
    lines: int
    amount_cents: Cents

    @property
    def taxable_cents(self) -> Cents:
        return 0


def by_property(rows: list[LedgerLine]) -> list[PropertyPosting]:
    """The window per property, so a posting run can be reconciled one property at a time."""
    grouped: dict[str, list[LedgerLine]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyPosting(
                property_code=property_code,
                lines=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.amount_cents, item.property_code),
    )


@dataclass(frozen=True)
class TenantPosting:
    """One tenant's share of the window: how many lines and what they post."""

    tenant: str
    lines: int
    amount_cents: Cents


def by_tenant(rows: list[LedgerLine]) -> list[TenantPosting]:
    """The window per tenant, largest first, so a group of leases reads as one line."""
    grouped: dict[str, list[LedgerLine]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantPosting(
                tenant=tenant,
                lines=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.amount_cents, item.tenant),
    )


@dataclass(frozen=True)
class MonthPosting:
    """One month of the window: how many lines it carried and what they posted."""

    month: str
    lines: int
    amount_cents: Cents


@dataclass(frozen=True)
class StatusPosting:
    """One invoice status: how many lines sit at it and what they post."""

    status: str
    lines: int
    amount_cents: Cents


def by_month(rows: list[LedgerLine]) -> list[MonthPosting]:
    """The window per month issued, earliest first, so a period is reconciled at a glance."""
    grouped: dict[str, list[LedgerLine]] = {}
    for row in rows:
        grouped.setdefault(row.issue_date.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthPosting(
                month=month,
                lines=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
            )
            for month, lines in grouped.items()
        ),
        key=lambda item: item.month,
    )


def by_status(rows: list[LedgerLine]) -> list[StatusPosting]:
    """The window per invoice status, largest posting first, so the open money is separated out."""
    grouped: dict[str, list[LedgerLine]] = {}
    for row in rows:
        grouped.setdefault(row.status, []).append(row)
    return sorted(
        (
            StatusPosting(
                status=status,
                lines=len(lines),
                amount_cents=sum(line.amount_cents for line in lines),
            )
            for status, lines in grouped.items()
        ),
        key=lambda item: (-item.amount_cents, item.status),
    )
