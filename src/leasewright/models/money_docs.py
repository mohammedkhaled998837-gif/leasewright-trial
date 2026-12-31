"""Money documents: invoices and their lines, payments and applications, CAM pools."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from leasewright.models.dates import parse_date
from leasewright.models.enums import CamPoolStatus, InvoiceStatus, PaymentMethod


@dataclass(frozen=True)
class Invoice:
    id: int
    number: str
    lease_id: int
    period_start: date
    period_end: date
    issue_date: date
    due_date: date
    status: InvoiceStatus
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    created_at: str
    updated_at: str
    replaces: str | None = None
    issued_on: str | None = None
    voided_on: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Invoice:
        return cls(
            id=row["id"],
            number=row["number"],
            replaces=row["replaces"],
            issued_on=row["issued_on"],
            voided_on=row["voided_on"],
            lease_id=row["lease_id"],
            period_start=parse_date(row["period_start"]),
            period_end=parse_date(row["period_end"]),
            issue_date=parse_date(row["issue_date"]),
            due_date=parse_date(row["due_date"]),
            status=InvoiceStatus(row["status"]),
            subtotal_cents=row["subtotal_cents"],
            tax_cents=row["tax_cents"],
            total_cents=row["total_cents"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def is_open(self) -> bool:
        return self.status in {InvoiceStatus.ISSUED, InvoiceStatus.PART_PAID}


@dataclass(frozen=True)
class InvoiceLine:
    id: int
    invoice_id: int
    charge_code_id: int
    description: str
    period_start: date
    period_end: date
    amount_cents: int
    taxable: bool
    source: str
    monthly_cents: int | None = None
    fixed_charge: bool = False

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> InvoiceLine:
        return cls(
            id=row["id"],
            invoice_id=row["invoice_id"],
            charge_code_id=row["charge_code_id"],
            description=row["description"],
            period_start=parse_date(row["period_start"]),
            period_end=parse_date(row["period_end"]),
            amount_cents=row["amount_cents"],
            taxable=bool(row["taxable"]),
            source=row["source"],
            monthly_cents=row["monthly_cents"],
            fixed_charge=bool(row["fixed_charge"]),
        )


@dataclass(frozen=True)
class Payment:
    id: int
    lease_id: int
    received_on: date
    amount_cents: int
    unapplied_cents: int
    method: PaymentMethod
    reference: str | None
    created_at: str
    reversed_on: str | None = None
    reversal_reason: str | None = None

    @property
    def is_reversed(self) -> bool:
        """A reversed payment is money that came back; it no longer pays anything."""
        return self.reversed_on is not None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Payment:
        return cls(
            id=row["id"],
            lease_id=row["lease_id"],
            received_on=parse_date(row["received_on"]),
            amount_cents=row["amount_cents"],
            unapplied_cents=row["unapplied_cents"],
            method=PaymentMethod(row["method"]),
            reference=row["reference"],
            created_at=row["created_at"],
            reversed_on=row["reversed_on"],
            reversal_reason=row["reversal_reason"],
        )


@dataclass(frozen=True)
class PaymentApplication:
    id: int
    payment_id: int
    invoice_id: int
    amount_cents: int
    applied_on: date

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> PaymentApplication:
        return cls(
            id=row["id"],
            payment_id=row["payment_id"],
            invoice_id=row["invoice_id"],
            amount_cents=row["amount_cents"],
            applied_on=parse_date(row["applied_on"]),
        )


@dataclass(frozen=True)
class CamPool:
    id: int
    property_id: int
    fiscal_year: int
    name: str
    total_cents: int
    status: CamPoolStatus
    created_at: str
    budget_cents: int | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> CamPool:
        return cls(
            id=row["id"],
            property_id=row["property_id"],
            fiscal_year=row["fiscal_year"],
            name=row["name"],
            total_cents=row["total_cents"],
            status=CamPoolStatus(row["status"]),
            created_at=row["created_at"],
            budget_cents=None if row["budget_cents"] is None else int(row["budget_cents"]),
        )


@dataclass(frozen=True)
class CamAllocation:
    id: int
    pool_id: int
    lease_id: int
    share_bp: int
    amount_cents: int

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> CamAllocation:
        return cls(
            id=row["id"],
            pool_id=row["pool_id"],
            lease_id=row["lease_id"],
            share_bp=row["share_bp"],
            amount_cents=row["amount_cents"],
        )
