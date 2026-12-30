"""Spreadsheet exports: money.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.io.exports._shared import _record
from leasewright.io.exports.portfolio import TOTAL_COLUMNS
from leasewright.io.exports.roll import RENT_ROLL_TOTAL_COLUMNS, VACANCY_TOTAL_COLUMNS
from leasewright.io.sheet import write_sheet
from leasewright.service.arrears import ArrearsBand, ArrearsRow, ArrearsService
from leasewright.service.cash_receipts import CashReceiptRow, CashReceiptsService
from leasewright.service.owner_statement import OwnerLine, OwnerStatement
from leasewright.service.reports import (
    AgingRow,
    RentRollTotal,
    ReportService,
)
from leasewright.service.roll_movement import RollMovementRow
from leasewright.service.tax_summary import TaxRow, TaxSummaryService
from leasewright.service.tenant_ledger import LedgerBucketTotal, LedgerMonth, LedgerRow
from leasewright.service.unapplied_cash import LeaseUnapplied, UnappliedRow
from leasewright.service.vacancy import (
    VacancyTotal,
)
from leasewright.service.write_off import WriteOffReport, WriteOffRow

AGING_COLUMNS = (
    "as_of",
    "lease_code",
    "tenant",
    "invoice_number",
    "due_date",
    "days_late",
    "bucket",
    "outstanding_cents",
)


def aging_csv(
    database: Database,
    audit: AuditTrail,
    *,
    as_of: date,
    lease_code: str | None = None,
) -> str:
    """Render the aging report for ``as_of`` as CSV, oldest invoice first."""
    rows = ReportService(database, audit).aging(as_of=as_of, lease_code=lease_code)
    return write_sheet(AGING_COLUMNS, (_aging_record(row, as_of) for row in rows))


def _aging_record(row: AgingRow, as_of: date) -> dict[str, object]:
    return {
        "as_of": as_of.isoformat(),
        "lease_code": row.lease_code,
        "tenant": row.tenant,
        "invoice_number": row.invoice_number,
        "due_date": row.due_date.isoformat(),
        "days_late": row.days_late,
        "bucket": row.bucket,
        "outstanding_cents": row.outstanding_cents,
    }


ARREARS_COLUMNS = (
    "as_of",
    "lease_code",
    "tenant",
    "property_code",
    "open_invoices",
    "oldest_due",
    "days_late",
    "outstanding_cents",
    "last_paid_on",
)


def arrears_csv(
    database: Database,
    audit: AuditTrail,
    *,
    as_of: date,
    property_code: str | None = None,
) -> str:
    """One row per lease in arrears, oldest first."""
    rows = ArrearsService(database, audit).by_lease(as_of=as_of, property_code=property_code)
    return write_sheet(ARREARS_COLUMNS, (_arrears_record(row, as_of) for row in rows))


def _arrears_record(row: ArrearsRow, as_of: date) -> dict[str, object]:
    record = _record(row, dates=("oldest_due", "last_paid_on"))
    record["as_of"] = as_of.isoformat()
    return record


MOVEMENT_COLUMNS = (
    "movement",
    "received_on",
    "payment_id",
    "lease_code",
    "tenant",
    "method",
    "reference",
    "amount_cents",
    "unapplied_cents",
    "reason",
)

RECEIPT_COLUMNS = (
    "received_on",
    "payment_id",
    "lease_code",
    "tenant",
    "method",
    "reference",
    "amount_cents",
    "unapplied_cents",
)


def cash_receipts_csv(  # noqa: PLR0913 - the filter is the caller's, the shape is the sheet
    database: Database,
    audit: AuditTrail,
    *,
    period_start: date,
    period_end: date,
    method: str | None = None,
    property_code: str | None = None,
) -> str:
    """One row per movement in the window: money received, and money sent back.

    The screen totals both, so the sheet has to carry both: a spreadsheet that listed only the
    receipts told an accountant the portfolio kept money it had refunded.
    """
    service = CashReceiptsService(database, audit)
    rows = service.receipts(
        period_start=period_start,
        period_end=period_end,
        method=method,
        property_code=property_code,
    )
    refunds = service.refunds(period_start=period_start, period_end=period_end)
    records = [_receipt_record(row) for row in rows]
    records.extend(_refund_record(row) for row in refunds)
    records.sort(key=lambda record: (str(record["received_on"]), str(record["movement"])))
    return write_sheet(MOVEMENT_COLUMNS, records)


def _receipt_record(row: CashReceiptRow) -> dict[str, object]:
    """A receipt as a movement record; the movement column is the only thing it adds."""
    record = _record(row, dates=("received_on",), empty=("reference",))
    record["movement"] = "received"
    record["reason"] = ""
    return record


def _refund_record(row: dict[str, Any]) -> dict[str, object]:
    """A refund as a movement record: money out, so no method and nothing left unapplied."""
    return {
        "movement": "refunded",
        "received_on": str(row["refunded_on"]),
        "payment_id": int(row["payment_id"]),
        "lease_code": str(row["lease_code"]),
        "tenant": str(row["tenant"]),
        "method": "",
        "reference": "",
        "amount_cents": int(row["amount_cents"]),
        "unapplied_cents": 0,
        "reason": str(row["reason"]),
    }


def _totals(statement: OwnerStatement, line: OwnerLine | None) -> dict[str, object]:
    """One row: the charge code's own figures, plus the statement totals."""
    record = _record(statement, dates=("period_start", "period_end"))
    # Computed on the statement rather than stored on it, so it is not one of its fields.
    record["undistributed_cents"] = statement.undistributed_cents
    record["charge_code"] = "" if line is None else line.charge_code
    record["charge_name"] = "nothing billed" if line is None else line.name
    record["billed_cents"] = 0 if line is None else line.billed_cents
    return record


TAX_COLUMNS = (
    "month",
    "property_code",
    "invoices",
    "taxable_cents",
    "tax_cents",
    "rate_bp",
    "total_cents",
)


def tax_summary_csv(
    database: Database,
    audit: AuditTrail,
    *,
    period_start: date,
    period_end: date,
    property_code: str | None = None,
) -> str:
    """Render the tax summary as CSV, one row per month and property."""
    rows = TaxSummaryService(database, audit).summary(
        period_start=period_start, period_end=period_end, property_code=property_code
    )
    return write_sheet(TAX_COLUMNS, (_tax_record(row) for row in rows))


def _tax_record(row: TaxRow) -> dict[str, object]:
    """The tax row as a sheet record, plus the rate the tax actually came out at."""
    record = _record(row)
    record["rate_bp"] = row.rate_bp
    return record


BAD_DEBT_COLUMNS = (
    "date",
    "invoice_number",
    "lease_code",
    "tenant",
    "movement",
    "amount_cents",
    "reason",
)


def bad_debt_csv(report: WriteOffReport) -> str:
    """One row per movement of a written-off debt, for the accountant's own ledger."""
    return write_sheet(BAD_DEBT_COLUMNS, (_bad_debt_record(row) for row in report.rows))


def _bad_debt_record(row: WriteOffRow) -> dict[str, object]:
    """A write-off movement as a sheet record; two columns carry a different name."""
    record = _record(row, dates=("occurred_on",))
    record["date"] = record.pop("occurred_on")
    record["movement"] = record.pop("kind")
    return record


UNAPPLIED_COLUMNS = (
    "received_on",
    "payment_id",
    "lease_code",
    "tenant",
    "method",
    "reference",
    "amount_cents",
    "unapplied_cents",
    "age_days",
)


def unapplied_cash_csv(rows: list[UnappliedRow]) -> str:
    """The cash worklist as a sheet: what is held and never put against a bill."""
    return write_sheet(
        UNAPPLIED_COLUMNS,
        (_record(row, dates=("received_on",), empty=("reference",)) for row in rows),
    )


LEDGER_COLUMNS = (
    "invoice_number",
    "period_start",
    "period_end",
    "due_date",
    "days_late",
    "bucket",
    "total_cents",
    "paid_cents",
    "outstanding_cents",
    "last_reminder",
)


def tenant_ledger_csv(rows: list[LedgerRow]) -> str:
    """One tenant's open invoices as a sheet, for whoever chases the money."""
    records = []
    for row in rows:
        record = _record(row, dates=("period_start", "period_end", "due_date", "last_reminder"))
        record["invoice_number"] = record.pop("number")
        records.append(record)
    return write_sheet(LEDGER_COLUMNS, records)


def totals_csv(totals: Sequence[Any]) -> str:
    """A per-property summary as a sheet, so a summary can leave the terminal too.

    Every summary row carries the same three columns - the key, how many rows it covers and
    what they add up to - whatever its own type calls them.
    """
    return write_sheet(
        TOTAL_COLUMNS,
        (
            {
                "key": getattr(item, "key", getattr(item, "property_code", "")),
                "rows": getattr(item, "rows", getattr(item, "gaps", 0)),
                "total": getattr(item, "total", getattr(item, "days", 0)),
            }
            for item in totals
        ),
    )


def rent_roll_totals_csv(totals: list[RentRollTotal]) -> str:
    """The roll per property as a sheet: let, empty and what the let ones earn."""
    return write_sheet(
        RENT_ROLL_TOTAL_COLUMNS,
        (
            {
                "property_code": total.property_code,
                "let_units": total.let_units,
                "vacant_units": total.vacant_units,
                "rent_cents": total.rent_cents,
                "lost_rent_cents": total.lost_rent_cents,
            }
            for total in totals
        ),
    )


def vacancy_totals_csv(rows: list[VacancyTotal]) -> str:
    """The empty days per property as a sheet, with what each gap would have earned."""
    return write_sheet(
        VACANCY_TOTAL_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "gaps": row.gaps,
                "days": row.days,
                "lost_rent_cents": row.lost_rent_cents,
            }
            for row in rows
        ),
    )


ROLL_MOVEMENT_COLUMNS = (
    "on_date",
    "kind",
    "property_code",
    "unit_code",
    "lease_code",
    "tenant",
    "rent_before_cents",
    "rent_after_cents",
    "delta_cents",
)


def roll_movement_csv(rows: list[RollMovementRow]) -> str:
    """Every reason the roll moved as a sheet, with what each one moved it by."""
    return write_sheet(
        ROLL_MOVEMENT_COLUMNS,
        (
            {
                "on_date": row.on_date.isoformat(),
                "kind": row.kind,
                "property_code": row.property_code,
                "unit_code": row.unit_code,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "rent_before_cents": row.rent_before_cents,
                "rent_after_cents": row.rent_after_cents,
                "delta_cents": row.delta_cents,
            }
            for row in rows
        ),
    )


ROLL_MOVEMENT_TOTAL_COLUMNS = ("property_code", "started", "ended", "stepped", "delta_cents")


UNAPPLIED_BY_LEASE_COLUMNS = (
    "lease_code",
    "tenant",
    "payments",
    "unapplied_cents",
    "oldest_days",
)


def unapplied_by_lease_csv(rows: list[LeaseUnapplied]) -> str:
    """The unapplied cash by lease as a sheet, so one call can settle a tenant's payments."""
    return write_sheet(
        UNAPPLIED_BY_LEASE_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "payments": row.payments,
                "unapplied_cents": row.unapplied_cents,
                "oldest_days": row.oldest_days,
            }
            for row in rows
        ),
    )


__all__ = [
    "AGING_COLUMNS",
    "ARREARS_COLUMNS",
    "BAD_DEBT_COLUMNS",
    "LEDGER_COLUMNS",
    "MOVEMENT_COLUMNS",
    "RECEIPT_COLUMNS",
    "ROLL_MOVEMENT_COLUMNS",
    "ROLL_MOVEMENT_TOTAL_COLUMNS",
    "TAX_COLUMNS",
    "UNAPPLIED_COLUMNS",
    "aging_csv",
    "arrears_by_band_csv",
    "arrears_by_month_csv",
    "arrears_csv",
    "bad_debt_csv",
    "cash_receipts_csv",
    "rent_roll_totals_csv",
    "roll_movement_csv",
    "tax_summary_csv",
    "tenant_ledger_by_bucket_csv",
    "tenant_ledger_by_month_csv",
    "tenant_ledger_csv",
    "totals_csv",
    "unapplied_by_lease_csv",
    "unapplied_cash_csv",
    "vacancy_totals_csv",
]


ARREARS_BY_MONTH_COLUMNS = ("month", "leases", "outstanding_cents")


def arrears_by_month_csv(months: dict[str, list[ArrearsRow]]) -> str:
    """The arrears per month the oldest unpaid invoice fell due in, earliest month first."""
    return write_sheet(
        ARREARS_BY_MONTH_COLUMNS,
        (
            {
                "month": month,
                "leases": len(items),
                "outstanding_cents": sum(item.outstanding_cents for item in items),
            }
            for month, items in sorted(months.items())
        ),
    )


LEDGER_BUCKET_COLUMNS = ("bucket", "invoices", "outstanding_cents", "worst_days")


def tenant_ledger_by_bucket_csv(rows: list[LedgerBucketTotal]) -> str:
    """One tenant's open invoices by age bucket as a sheet, worst bucket first."""
    return write_sheet(
        LEDGER_BUCKET_COLUMNS,
        (
            {
                "bucket": row.bucket,
                "invoices": row.invoices,
                "outstanding_cents": row.outstanding_cents,
                "worst_days": row.worst_days,
            }
            for row in rows
        ),
    )


ARREARS_BAND_COLUMNS = ("band", "leases", "outstanding_cents")


def arrears_by_band_csv(rows: list[ArrearsBand]) -> str:
    """The arrears per band of lateness as a sheet, the freshest band first."""
    return write_sheet(
        ARREARS_BAND_COLUMNS,
        (
            {"band": row.band, "leases": row.leases, "outstanding_cents": row.outstanding_cents}
            for row in rows
        ),
    )


LEDGER_MONTH_COLUMNS = ("month", "invoices", "outstanding_cents")


def tenant_ledger_by_month_csv(rows: list[LedgerMonth]) -> str:
    """One lease's open invoices per month as a sheet, earliest month first."""
    return write_sheet(
        LEDGER_MONTH_COLUMNS,
        (
            {
                "month": row.month,
                "invoices": row.invoices,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )
