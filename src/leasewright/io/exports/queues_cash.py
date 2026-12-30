"""Spreadsheet writers for the cash, receipts and recovery queues.

Split from queues so neither module carries every queue writer.
"""

from leasewright.io.sheet import write_sheet
from leasewright.service.arrears import ArrearsBucket
from leasewright.service.billing_gaps import GapKind
from leasewright.service.cam_recovery import (
    UnallocatedPool,
)
from leasewright.service.cash_forecast import MonthBucket
from leasewright.service.cash_receipts import MethodReceipts, PeriodReceipts
from leasewright.service.deposit_interest import PeriodInterest
from leasewright.service.deposit_refund_queue import PeriodRefunds
from leasewright.service.expiring import MonthExpiring, PropertyExpiring
from leasewright.service.insurance_expiry import PeriodInsurance
from leasewright.service.late_fees import LateFeeBand, LateFeeRow
from leasewright.service.lease_costs import PeriodCosts
from leasewright.service.ledger import MonthPosting, StatusPosting
from leasewright.service.notices import MonthNoticeDates, PeriodNoticeDates
from leasewright.service.portfolio_reports import ConcessionTotal
from leasewright.service.renewal_pipeline import OptionGroup, TenantRenewals
from leasewright.service.revenue_mix import PeriodMix
from leasewright.service.tax_summary import PeriodTax
from leasewright.service.unapplied_cash import MethodUnapplied, PeriodUnapplied
from leasewright.service.unit_vacancy import VacancyBand

UNALLOCATED_POOLS_COLUMNS = (
    "property_code",
    "fiscal_year",
    "name",
    "total_cents",
    "allocated_cents",
    "unallocated_cents",
    "allocated_bp",
)


def unallocated_pools_csv(rows: list[UnallocatedPool]) -> str:
    """The pools with cost left unallocated as a sheet, largest gap first."""
    return write_sheet(
        UNALLOCATED_POOLS_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "fiscal_year": row.fiscal_year,
                "name": row.name,
                "total_cents": row.total_cents,
                "allocated_cents": row.allocated_cents,
                "unallocated_cents": row.unallocated_cents,
                "allocated_bp": row.allocated_bp,
            }
            for row in rows
        ),
    )


RECEIPTS_BY_METHOD_COLUMNS = ("method", "payments", "received_cents", "unapplied_cents")


def receipts_by_method_csv(rows: list[MethodReceipts]) -> str:
    """The window's cash per payment method as a sheet, most received first."""
    return write_sheet(
        RECEIPTS_BY_METHOD_COLUMNS,
        (
            {
                "method": row.method,
                "payments": row.payments,
                "received_cents": row.received_cents,
                "unapplied_cents": row.unapplied_cents,
            }
            for row in rows
        ),
    )


UNAPPLIED_BY_METHOD_COLUMNS = ("method", "payments", "unapplied_cents", "oldest_days")


def unapplied_by_method_csv(rows: list[MethodUnapplied]) -> str:
    """The unapplied cash per payment method as a sheet, most money first."""
    return write_sheet(
        UNAPPLIED_BY_METHOD_COLUMNS,
        (
            {
                "method": row.method,
                "payments": row.payments,
                "unapplied_cents": row.unapplied_cents,
                "oldest_days": row.oldest_days,
            }
            for row in rows
        ),
    )


NOTICE_DATES_BY_MONTH_COLUMNS = ("month", "leases", "overdue")


def notice_dates_by_month_csv(rows: list[MonthNoticeDates]) -> str:
    """The notice dates per calendar month as a sheet, earliest month first."""
    return write_sheet(
        NOTICE_DATES_BY_MONTH_COLUMNS,
        ({"month": row.month, "leases": row.leases, "overdue": row.overdue} for row in rows),
    )


ARREARS_BY_BUCKET_COLUMNS = ("bucket", "leases", "outstanding_cents")


def arrears_by_bucket_csv(rows: list[ArrearsBucket]) -> str:
    """The arrears ladder as a sheet, one rung per line."""
    return write_sheet(
        ARREARS_BY_BUCKET_COLUMNS,
        (
            {
                "bucket": row.bucket,
                "leases": row.leases,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


TAX_BY_PERIOD_COLUMNS = (
    "period",
    "months",
    "invoices",
    "taxable_cents",
    "tax_cents",
    "rate_bp",
)


def tax_by_period_csv(rows: list[PeriodTax]) -> str:
    """The tax per quarter or year as a sheet, earliest period first."""
    return write_sheet(
        TAX_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "months": row.months,
                "invoices": row.invoices,
                "taxable_cents": row.taxable_cents,
                "tax_cents": row.tax_cents,
                "rate_bp": row.rate_bp,
            }
            for row in rows
        ),
    )


RECEIPTS_BY_PERIOD_COLUMNS = (
    "period",
    "payments",
    "received_cents",
    "unapplied_cents",
    "applied_bp",
)


def receipts_by_period_csv(rows: list[PeriodReceipts]) -> str:
    """The window's cash per quarter or year as a sheet, earliest period first."""
    return write_sheet(
        RECEIPTS_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "payments": row.payments,
                "received_cents": row.received_cents,
                "unapplied_cents": row.unapplied_cents,
                "applied_bp": row.applied_bp,
            }
            for row in rows
        ),
    )


UNAPPLIED_BY_PERIOD_COLUMNS = ("period", "payments", "unapplied_cents", "oldest_days")


def unapplied_by_period_csv(rows: list[PeriodUnapplied]) -> str:
    """The unapplied cash per quarter or year as a sheet, earliest period first."""
    return write_sheet(
        UNAPPLIED_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "payments": row.payments,
                "unapplied_cents": row.unapplied_cents,
                "oldest_days": row.oldest_days,
            }
            for row in rows
        ),
    )


INSURANCE_BY_PERIOD_COLUMNS = ("period", "charges", "amount_cents", "outstanding_cents")


def insurance_by_period_csv(rows: list[PeriodInsurance]) -> str:
    """The insurance lapses per month or quarter as a sheet, earliest period first."""
    return write_sheet(
        INSURANCE_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "charges": row.charges,
                "amount_cents": row.amount_cents,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


INTEREST_BY_PERIOD_COLUMNS = ("period", "leases", "held_cents", "interest_cents")


def interest_by_period_csv(rows: list[PeriodInterest]) -> str:
    """The deposits per period taken in as a sheet, earliest period first."""
    return write_sheet(
        INTEREST_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "leases": row.leases,
                "held_cents": row.held_cents,
                "interest_cents": row.interest_cents,
            }
            for row in rows
        ),
    )


NOTICE_DATES_BY_PERIOD_COLUMNS = ("period", "leases", "overdue")


def notice_dates_by_period_csv(rows: list[PeriodNoticeDates]) -> str:
    """The notice dates per quarter as a sheet, earliest quarter first."""
    return write_sheet(
        NOTICE_DATES_BY_PERIOD_COLUMNS,
        ({"period": row.period, "leases": row.leases, "overdue": row.overdue} for row in rows),
    )


LEASE_COSTS_BY_PERIOD_COLUMNS = (
    "period",
    "lines",
    "billed_cents",
    "rent_cents",
    "recovered_cents",
    "tax_cents",
    "rent_bp",
)


def lease_costs_by_period_csv(rows: list[PeriodCosts]) -> str:
    """What the leases were billed per quarter or year as a sheet, earliest period first."""
    return write_sheet(
        LEASE_COSTS_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "lines": row.lines,
                "billed_cents": row.billed_cents,
                "rent_cents": row.rent_cents,
                "recovered_cents": row.recovered_cents,
                "tax_cents": row.tax_cents,
                "rent_bp": row.rent_bp,
            }
            for row in rows
        ),
    )


REVENUE_MIX_BY_PERIOD_COLUMNS = (
    "period",
    "lines",
    "leases",
    "billed_cents",
    "taxable_cents",
    "taxable_bp",
)


def revenue_mix_by_period_csv(rows: list[PeriodMix]) -> str:
    """The window's mix per quarter or year as a sheet, earliest period first."""
    return write_sheet(
        REVENUE_MIX_BY_PERIOD_COLUMNS,
        (
            {
                "period": row.period,
                "lines": row.lines,
                "leases": row.leases,
                "billed_cents": row.billed_cents,
                "taxable_cents": row.taxable_cents,
                "taxable_bp": row.taxable_bp,
            }
            for row in rows
        ),
    )


REFUNDS_BY_PERIOD_COLUMNS = ("period", "leases", "held_cents")


def refunds_by_period_csv(rows: list[PeriodRefunds]) -> str:
    """The held deposits per period the term ended in as a sheet, earliest first."""
    return write_sheet(
        REFUNDS_BY_PERIOD_COLUMNS,
        (
            {"period": row.period, "leases": row.leases, "held_cents": row.held_cents}
            for row in rows
        ),
    )


LATE_FEES_BY_MONTH_COLUMNS = ("month", "invoices", "fee_cents")


def late_fees_by_month_csv(months: dict[str, list[LateFeeRow]]) -> str:
    """The interest per month the invoices fell due in as a sheet, earliest month first."""
    return write_sheet(
        LATE_FEES_BY_MONTH_COLUMNS,
        (
            {
                "month": month,
                "invoices": len(lines),
                "fee_cents": sum(line.fee_cents for line in lines),
            }
            for month, lines in sorted(months.items())
        ),
    )


LATE_FEES_BY_QUARTER_COLUMNS = ("quarter", "invoices", "fee_cents")


def late_fees_by_quarter_csv(quarters: dict[str, list[LateFeeRow]]) -> str:
    """The interest per quarter the invoices fell due in as a sheet, earliest quarter first."""
    return write_sheet(
        LATE_FEES_BY_QUARTER_COLUMNS,
        (
            {
                "quarter": quarter,
                "invoices": len(lines),
                "fee_cents": sum(line.fee_cents for line in lines),
            }
            for quarter, lines in sorted(quarters.items())
        ),
    )


POSTINGS_BY_MONTH_COLUMNS = ("month", "lines", "amount_cents")


def postings_by_month_csv(rows: list[MonthPosting]) -> str:
    """The window per month as a sheet, earliest month first."""
    return write_sheet(
        POSTINGS_BY_MONTH_COLUMNS,
        (
            {"month": row.month, "lines": row.lines, "amount_cents": row.amount_cents}
            for row in rows
        ),
    )


POSTINGS_BY_STATUS_COLUMNS = ("status", "lines", "amount_cents")


def postings_by_status_csv(rows: list[StatusPosting]) -> str:
    """The window per invoice status as a sheet, largest posting first."""
    return write_sheet(
        POSTINGS_BY_STATUS_COLUMNS,
        (
            {"status": row.status, "lines": row.lines, "amount_cents": row.amount_cents}
            for row in rows
        ),
    )


GAPS_BY_KIND_COLUMNS = ("gap", "leases")


def gaps_by_kind_csv(rows: list[GapKind]) -> str:
    """The month's gaps by kind as a sheet, the worse kind first."""
    return write_sheet(
        GAPS_BY_KIND_COLUMNS,
        ({"gap": row.gap, "leases": row.leases} for row in rows),
    )


VACANCY_BANDS_COLUMNS = ("band", "units", "days")


def vacancy_bands_csv(rows: list[VacancyBand]) -> str:
    """The units banded by longest empty stretch as a sheet, longest band last."""
    return write_sheet(
        VACANCY_BANDS_COLUMNS,
        ({"band": row.band, "units": row.units, "days": row.days} for row in rows),
    )


FORECAST_BY_MONTH_COLUMNS = ("month", "invoices", "due_cents", "overdue_cents", "total_cents")


def forecast_by_month_csv(rows: list[MonthBucket]) -> str:
    """The forecast per month as a sheet, earliest month first."""
    return write_sheet(
        FORECAST_BY_MONTH_COLUMNS,
        (
            {
                "month": row.month,
                "invoices": row.invoices,
                "due_cents": row.due_cents,
                "overdue_cents": row.overdue_cents,
                "total_cents": row.total_cents,
            }
            for row in rows
        ),
    )


EXPIRING_BY_PROPERTY_COLUMNS = (
    "property_code",
    "leases",
    "rent_cents",
    "with_option",
    "soonest_days_left",
)


def expiring_by_property_csv(rows: list[PropertyExpiring]) -> str:
    """The expiries per property as a sheet, soonest first."""
    return write_sheet(
        EXPIRING_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "rent_cents": row.rent_cents,
                "with_option": row.with_option,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


EXPIRING_BY_MONTH_COLUMNS = ("month", "leases", "rent_cents")


def expiring_by_month_csv(rows: list[MonthExpiring]) -> str:
    """The expiries per calendar month as a sheet, earliest month first."""
    return write_sheet(
        EXPIRING_BY_MONTH_COLUMNS,
        ({"month": row.month, "leases": row.leases, "rent_cents": row.rent_cents} for row in rows),
    )


CONCESSION_TOTALS_COLUMNS = ("key", "leases", "days", "given_cents")


def concession_totals_csv(rows: list[ConcessionTotal]) -> str:
    """The concessions added up by party as a sheet, largest giveaway first."""
    return write_sheet(
        CONCESSION_TOTALS_COLUMNS,
        (
            {
                "key": row.key,
                "leases": row.rows,
                "days": row.days,
                "given_cents": row.given_cents,
            }
            for row in rows
        ),
    )


OPTION_GROUPS_COLUMNS = ("key", "options", "soonest_days_left")


def option_groups_csv(rows: list[OptionGroup]) -> str:
    """The due options grouped as a sheet, the nearest deadline first."""
    return write_sheet(
        OPTION_GROUPS_COLUMNS,
        (
            {
                "key": row.key,
                "options": row.options,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


__all__ = [
    "arrears_by_bucket_csv",
    "concession_totals_csv",
    "expiring_by_month_csv",
    "expiring_by_property_csv",
    "forecast_by_month_csv",
    "gaps_by_kind_csv",
    "insurance_by_period_csv",
    "interest_by_period_csv",
    "late_fees_band_csv",
    "late_fees_by_month_csv",
    "late_fees_by_quarter_csv",
    "lease_costs_by_period_csv",
    "notice_dates_by_month_csv",
    "notice_dates_by_period_csv",
    "option_groups_csv",
    "postings_by_month_csv",
    "postings_by_status_csv",
    "receipts_by_method_csv",
    "receipts_by_period_csv",
    "refunds_by_period_csv",
    "renewals_tenant_csv",
    "revenue_mix_by_period_csv",
    "tax_by_period_csv",
    "unallocated_pools_csv",
    "unapplied_by_method_csv",
    "unapplied_by_period_csv",
    "vacancy_bands_csv",
]


LATE_FEES_BAND_COLUMNS = ("band", "invoices", "fee_cents")


def late_fees_band_csv(rows: list[LateFeeBand]) -> str:
    """The interest per band of lateness as a sheet, the freshest band first."""
    return write_sheet(
        LATE_FEES_BAND_COLUMNS,
        ({"band": row.band, "invoices": row.invoices, "fee_cents": row.fee_cents} for row in rows),
    )


RENEWALS_TENANT_COLUMNS = ("tenant", "renewals", "soonest_days")


def renewals_tenant_csv(rows: list[TenantRenewals]) -> str:
    """The renewals in flight per tenant as a sheet, the nearest renewal first."""
    return write_sheet(
        RENEWALS_TENANT_COLUMNS,
        (
            {"tenant": row.tenant, "renewals": row.renewals, "soonest_days": row.soonest_days}
            for row in rows
        ),
    )
