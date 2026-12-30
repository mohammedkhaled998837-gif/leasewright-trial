"""Recurring charges as CSV: the sheet a manager already keeps, imported safely.

A property manager keeps recurring charges in a spreadsheet long before they
reach this tool, so the import has to survive a real sheet: a blank row, a code
that does not exist, an end date before the start. Each row is its own savepoint,
so a bad row is refused by number with its reason and the good rows still land.
"""

from __future__ import annotations

from datetime import date

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.io.importer import ImportOutcome, import_rows
from leasewright.io.sheet import read_sheet
from leasewright.models.enums import Frequency
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import LeaseChargeStore
from leasewright.store.leases import LeaseStore

CHARGE_COLUMNS = (
    "lease_code",
    "charge_code",
    "amount_cents",
    "frequency",
    "start_date",
    "end_date",
)
REQUIRED_COLUMNS = ("lease_code", "charge_code", "amount_cents", "start_date")


def read_charge_rows(text: str) -> list[dict[str, str]]:
    """Parse the sheet, refusing unknown or missing columns before any write."""
    return read_sheet(text, CHARGE_COLUMNS, REQUIRED_COLUMNS, label="charge CSV")


def import_charges(
    database: Database, audit: AuditTrail, text: str, *, actor: str, occurred_at: str
) -> ImportOutcome:
    """Create every recurring charge the sheet describes, row by row."""
    rows = read_charge_rows(text)
    leases = LeaseStore(database, audit)
    codes = ChargeCodeStore(database, audit)
    charges = LeaseChargeStore(database, audit)

    def apply_row(row: dict[str, str]) -> str:
        lease = leases.by_code((row["lease_code"] or "").strip())
        code = codes.by_code((row["charge_code"] or "").strip())
        charge = charges.add(
            actor=actor,
            occurred_at=occurred_at,
            lease_id=lease.id,
            charge_code_id=code.id,
            amount_cents=_amount(row),
            frequency=Frequency.parse(
                (row.get("frequency") or "").strip() or Frequency.MONTHLY.value,
                field="frequency",
            ),
            start_date=_day(row, "start_date"),
            end_date=_optional_day(row, "end_date"),
        )
        return f"{lease.code}/{code.code}/{charge.start_date.isoformat()}"

    return import_rows(database, rows, apply_row, savepoint="charge_import_row")


def _amount(row: dict[str, str]) -> int:
    raw = (row.get("amount_cents") or "").strip()
    if not raw:
        raise UnusableInput("a charge row needs an amount_cents", field="amount_cents")
    try:
        return int(raw)
    except ValueError as error:
        raise UnusableInput(
            f"amount_cents must be a whole number of cents, got {raw!r}",
            field="amount_cents",
        ) from error


def _day(row: dict[str, str], field: str) -> date:
    raw = (row.get(field) or "").strip()
    if not raw:
        raise UnusableInput(f"a charge row needs a {field}", field=field)
    try:
        return date.fromisoformat(raw)
    except ValueError as error:
        raise UnusableInput(
            f"{field} must be a date as YYYY-MM-DD, got {raw!r}", field=field
        ) from error


def _optional_day(row: dict[str, str], field: str) -> date | None:
    raw = (row.get(field) or "").strip()
    return _day(row, field) if raw else None
