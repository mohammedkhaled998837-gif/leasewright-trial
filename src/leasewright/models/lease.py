"""Lease records: the agreement, its escalation steps and its recurring charges."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import ProrationBasis
from leasewright.models.dates import parse_date, parse_optional_date
from leasewright.models.enums import EscalationKind, Frequency, LeaseStatus


@dataclass(frozen=True)
class Lease:
    id: int
    code: str
    unit_id: int
    party_id: int
    status: LeaseStatus
    start_date: date
    end_date: date | None
    billing_day: int
    proration_basis: ProrationBasis
    base_rent_cents: int
    deposit_cents: int
    notice_days: int
    terminated_on: date | None
    termination_reason: str | None
    created_at: str
    updated_at: str
    tax_rate_bp: int | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Lease:
        return cls(
            id=row["id"],
            code=row["code"],
            unit_id=row["unit_id"],
            party_id=row["party_id"],
            status=LeaseStatus(row["status"]),
            start_date=parse_date(row["start_date"]),
            end_date=parse_optional_date(row["end_date"]),
            billing_day=row["billing_day"],
            proration_basis=ProrationBasis(row["proration_basis"]),
            base_rent_cents=row["base_rent_cents"],
            deposit_cents=row["deposit_cents"],
            notice_days=row["notice_days"],
            terminated_on=parse_optional_date(row["terminated_on"]),
            termination_reason=row["termination_reason"],
            tax_rate_bp=row["tax_rate_bp"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def is_open_ended(self) -> bool:
        return self.end_date is None

    def covers(self, day: date) -> bool:
        """Whether the lease term includes ``day``, ignoring status and termination."""
        if day < self.start_date:
            return False
        return self.end_date is None or day <= self.end_date


@dataclass(frozen=True)
class Escalation:
    id: int
    lease_id: int
    effective_date: date
    kind: EscalationKind
    percent_bp: int | None
    amount_cents: int | None
    floor_bp: int | None
    cap_bp: int | None
    note: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Escalation:
        return cls(
            id=row["id"],
            lease_id=row["lease_id"],
            effective_date=parse_date(row["effective_date"]),
            kind=EscalationKind(row["kind"]),
            percent_bp=row["percent_bp"],
            amount_cents=row["amount_cents"],
            floor_bp=row["floor_bp"],
            cap_bp=row["cap_bp"],
            note=row["note"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class LeaseCharge:
    id: int
    lease_id: int
    charge_code_id: int
    amount_cents: int
    frequency: Frequency
    start_date: date
    end_date: date | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> LeaseCharge:
        return cls(
            id=row["id"],
            lease_id=row["lease_id"],
            charge_code_id=row["charge_code_id"],
            amount_cents=row["amount_cents"],
            frequency=Frequency(row["frequency"]),
            start_date=parse_date(row["start_date"]),
            end_date=parse_optional_date(row["end_date"]),
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class Abatement:
    """A window where part of the rent is given up, as free rent or a concession."""

    id: int
    lease_id: int
    start_date: date
    end_date: date
    percent_bp: int
    reason: str
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Abatement:
        return cls(
            id=row["id"],
            lease_id=row["lease_id"],
            start_date=parse_date(row["start_date"]),
            end_date=parse_date(row["end_date"]),
            percent_bp=row["percent_bp"],
            reason=row["reason"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class Guarantor:
    """A party standing behind a lease, optionally up to a cap and until a date."""

    id: int
    lease_id: int
    party_id: int
    cap_cents: int | None
    expires_on: date | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Guarantor:
        return cls(
            id=row["id"],
            lease_id=row["lease_id"],
            party_id=row["party_id"],
            cap_cents=row["cap_cents"],
            expires_on=parse_optional_date(row["expires_on"]),
            created_at=row["created_at"],
        )
