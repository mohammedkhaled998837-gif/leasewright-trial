"""Lease CSV: export the portfolio, import it back with per-row refusals.

Import is one transaction with a savepoint per row, so a bad row leaves the good
ones applied and reports exactly which rows failed and why. Unknown columns are
refused rather than ignored: a misspelled ``bass_rent_cents`` column that is
silently skipped looks like a successful import of zero rents.
"""

from __future__ import annotations

from datetime import date

from leasewright.audit import AuditTrail
from leasewright.calendar_math import ProrationBasis
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.io.importer import ImportOutcome, import_rows
from leasewright.io.sheet import read_sheet, write_sheet
from leasewright.store.leases import LeaseStore
from leasewright.store.portfolio import PartyStore, PropertyStore
from leasewright.store.units import UnitStore

LEASE_COLUMNS = (
    "code",
    "property_code",
    "unit_code",
    "tenant_code",
    "start_date",
    "end_date",
    "base_rent_cents",
    "deposit_cents",
    "billing_day",
    "proration",
    "notice_days",
)
REQUIRED_COLUMNS = (
    "code",
    "property_code",
    "unit_code",
    "tenant_code",
    "start_date",
    "base_rent_cents",
)
DEFAULT_PRORATION = ProrationBasis.ACTUAL_ACTUAL.value


def export_leases(database: Database) -> str:
    """Every lease as CSV, with the codes a person can read instead of ids."""
    rows = database.query(
        "SELECT l.code, p.code AS property_code, u.code AS unit_code, pt.code AS tenant_code, "
        "l.start_date, l.end_date, l.base_rent_cents, l.deposit_cents, l.billing_day, "
        "l.proration_basis, l.notice_days FROM leases l "
        "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
        "JOIN parties pt ON pt.id = l.party_id ORDER BY l.code"
    )
    return write_sheet(
        LEASE_COLUMNS,
        (
            {
                "code": row["code"],
                "property_code": row["property_code"],
                "unit_code": row["unit_code"],
                "tenant_code": row["tenant_code"],
                "start_date": row["start_date"],
                "end_date": row["end_date"] or "",
                "base_rent_cents": row["base_rent_cents"],
                "deposit_cents": row["deposit_cents"],
                "billing_day": row["billing_day"],
                "proration": row["proration_basis"],
                "notice_days": row["notice_days"],
            }
            for row in rows
        ),
    )


def read_lease_rows(text: str) -> list[dict[str, str]]:
    """Parse the CSV, refusing unknown or missing columns before any write."""
    return read_sheet(text, LEASE_COLUMNS, REQUIRED_COLUMNS, label="lease CSV")


def import_leases(
    database: Database, audit: AuditTrail, text: str, *, actor: str, occurred_at: str
) -> ImportOutcome:
    """Create every lease the CSV describes, reporting the rows it refused."""
    rows = read_lease_rows(text)
    leases = LeaseStore(database, audit)
    properties = PropertyStore(database, audit)
    units = UnitStore(database, audit)
    parties = PartyStore(database, audit)

    def apply_row(row: dict[str, str]) -> str:
        owner = properties.by_code(row["property_code"].strip())
        unit = units.by_code(owner.id, row["unit_code"].strip())
        tenant = parties.by_code(row["tenant_code"].strip())
        lease = leases.create(
            actor=actor,
            occurred_at=occurred_at,
            code=row["code"].strip(),
            unit_id=unit.id,
            party_id=tenant.id,
            start_date=_day(row, "start_date"),
            end_date=_optional_day(row, "end_date"),
            base_rent_cents=_integer_cents(row, "base_rent_cents"),
            deposit_cents=_integer_cents(row, "deposit_cents"),
            billing_day=_whole(row, "billing_day", default=1),
            proration_basis=ProrationBasis.coerce(
                row.get("proration") or DEFAULT_PRORATION, field="proration"
            ),
            notice_days=_whole(row, "notice_days", default=0),
        )
        return lease.code

    return import_rows(database, rows, apply_row, savepoint="lease_import_row")


def _day(row: dict[str, str], field: str) -> date:
    value = (row.get(field) or "").strip()
    if not value:
        raise UnusableInput(f"{field} is required", field=field)
    return _parse_day(value, field)


def _optional_day(row: dict[str, str], field: str) -> date | None:
    value = (row.get(field) or "").strip()
    return None if not value else _parse_day(value, field)


def _parse_day(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise UnusableInput(f"{field} is not an ISO date: {value!r}", field=field) from exc


def _integer_cents(row: dict[str, str], field: str) -> int:
    """A ``*_cents`` column is whole cents, not a decimal amount.

    The export writes cents, so the import must read cents; accepting ``2500.00``
    here would silently turn 2,500 cents into 250,000.
    """
    value = (row.get(field) or "0").strip() or "0"
    if not value.lstrip("-").isdigit():
        raise UnusableInput(
            f"{field} must be whole cents, not a decimal amount: {value!r}", field=field
        )
    return int(value)


def _whole(row: dict[str, str], field: str, *, default: int) -> int:
    value = (row.get(field) or "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise UnusableInput(f"{field} is not a whole number: {value!r}", field=field) from exc
