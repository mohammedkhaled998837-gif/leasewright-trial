"""Spreadsheet exports: the money sheets stated one property at a time.

Tax, deposit interest, revenue mix, bad debt, unapplied cash, receipts and notice dates
are all the same shape: one line per property, so they sit together and leave the rest
of the per-property sheets to their own file.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.service.cash_receipts import PropertyReceipts
from leasewright.service.deposit_interest import PropertyInterest
from leasewright.service.notices import PropertyNoticeDates
from leasewright.service.revenue_mix import PropertyMix
from leasewright.service.tax_summary import PropertyTax
from leasewright.service.unapplied_cash import PropertyUnapplied
from leasewright.service.write_off import MonthWriteOff, PropertyWriteOff

__all__ = [
    "bad_debt_by_property_csv",
    "bad_debt_month_csv",
    "interest_by_property_csv",
    "notice_dates_by_property_csv",
    "receipts_by_property_csv",
    "revenue_mix_by_property_csv",
    "tax_by_property_csv",
    "unapplied_by_property_csv",
]


TAX_BY_PROPERTY_COLUMNS = (
    "property_code",
    "months",
    "invoices",
    "taxable_cents",
    "tax_cents",
    "total_cents",
    "rate_bp",
)


def tax_by_property_csv(rows: list[PropertyTax]) -> str:
    """The window's tax per property as a sheet, most tax first."""
    return write_sheet(
        TAX_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "months": row.months,
                "invoices": row.invoices,
                "taxable_cents": row.taxable_cents,
                "tax_cents": row.tax_cents,
                "total_cents": row.total_cents,
                "rate_bp": row.rate_bp,
            }
            for row in rows
        ),
    )


INTEREST_BY_PROPERTY_COLUMNS = (
    "property_code",
    "leases",
    "held_cents",
    "interest_cents",
    "longest_months_held",
)


def interest_by_property_csv(rows: list[PropertyInterest]) -> str:
    """The deposit interest per property as a sheet, largest holding first."""
    return write_sheet(
        INTEREST_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "held_cents": row.held_cents,
                "interest_cents": row.interest_cents,
                "longest_months_held": row.longest_months_held,
            }
            for row in rows
        ),
    )


REVENUE_MIX_BY_PROPERTY_COLUMNS = (
    "property_code",
    "lines",
    "leases",
    "billed_cents",
    "rent_cents",
    "recovered_cents",
    "taxable_cents",
    "rent_bp",
)


def revenue_mix_by_property_csv(rows: list[PropertyMix]) -> str:
    """The window's mix per property as a sheet, largest billing first."""
    return write_sheet(
        REVENUE_MIX_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "lines": row.lines,
                "leases": row.leases,
                "billed_cents": row.billed_cents,
                "rent_cents": row.rent_cents,
                "recovered_cents": row.recovered_cents,
                "taxable_cents": row.taxable_cents,
                "rent_bp": row.rent_bp,
            }
            for row in rows
        ),
    )


BAD_DEBT_BY_PROPERTY_COLUMNS = (
    "property_code",
    "movements",
    "written_off_cents",
    "recovered_cents",
    "net_cents",
)


def bad_debt_by_property_csv(rows: list[PropertyWriteOff]) -> str:
    """The window's bad debt per property as a sheet, largest net loss first."""
    return write_sheet(
        BAD_DEBT_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "movements": row.movements,
                "written_off_cents": row.written_off_cents,
                "recovered_cents": row.recovered_cents,
                "net_cents": row.net_cents,
            }
            for row in rows
        ),
    )


UNAPPLIED_BY_PROPERTY_COLUMNS = ("property_code", "payments", "unapplied_cents", "oldest_days")


def unapplied_by_property_csv(rows: list[PropertyUnapplied]) -> str:
    """The unapplied cash per property as a sheet, most money first."""
    return write_sheet(
        UNAPPLIED_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "payments": row.payments,
                "unapplied_cents": row.unapplied_cents,
                "oldest_days": row.oldest_days,
            }
            for row in rows
        ),
    )


RECEIPTS_BY_PROPERTY_COLUMNS = (
    "property_code",
    "payments",
    "received_cents",
    "unapplied_cents",
    "applied_bp",
)


def receipts_by_property_csv(rows: list[PropertyReceipts]) -> str:
    """The window's cash per property as a sheet, most received first."""
    return write_sheet(
        RECEIPTS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "payments": row.payments,
                "received_cents": row.received_cents,
                "unapplied_cents": row.unapplied_cents,
                "applied_bp": row.applied_bp,
            }
            for row in rows
        ),
    )


NOTICE_DATES_BY_PROPERTY_COLUMNS = ("property_code", "leases", "overdue", "soonest_days_left")


def notice_dates_by_property_csv(rows: list[PropertyNoticeDates]) -> str:
    """The notice dates per property as a sheet, earliest deadline first."""
    return write_sheet(
        NOTICE_DATES_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "overdue": row.overdue,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


BAD_DEBT_MONTH_COLUMNS = ("period", "movements", "written_off_cents", "recovered_cents")


def bad_debt_month_csv(rows: list[MonthWriteOff]) -> str:
    """The bad debt per month as a sheet, the oldest month first."""
    return write_sheet(
        BAD_DEBT_MONTH_COLUMNS,
        (
            {
                "period": row.period,
                "movements": row.movements,
                "written_off_cents": row.written_off_cents,
                "recovered_cents": row.recovered_cents,
            }
            for row in rows
        ),
    )
