"""Spreadsheet exports: the queues a manager works through.

Each sheet here answers one standing question: which deposit is short, which cover lapses, which
lease went unbilled. They sit apart from the money exports that state what was charged.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.models.money_docs import PaymentApplication
from leasewright.service.billing_gaps import BillingGapRow
from leasewright.service.cam_recovery import (
    PropertyRecovery,
    YearRecovery,
)
from leasewright.service.cam_true_up_queue import (
    OpenBand,
    PropertyTrueUps,
    StatusQueue,
    TrueUpQueueRow,
    YearTrueUps,
)
from leasewright.service.cash_forecast import WeekBucket
from leasewright.service.deposit_gap import DepositGapRow
from leasewright.service.deposit_interest import DepositInterestRow
from leasewright.service.deposit_refund_queue import RefundQueueRow
from leasewright.service.insurance_expiry import InsuranceExpiryRow
from leasewright.service.notice_deadlines import (
    MonthNotices,
    NoticeBand,
    NoticeRow,
    TenantNotices,
)
from leasewright.service.renewal_uplift import UpliftRow
from leasewright.service.revenue_mix import KindRow

DEPOSIT_INTEREST_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "held_cents",
    "held_from",
    "months_held",
    "rate_bp",
    "interest_cents",
)


def deposit_interest_csv(rows: list[DepositInterestRow]) -> str:
    """What each deposit has earned as a sheet, with the date it started being held."""
    return write_sheet(
        DEPOSIT_INTEREST_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "held_cents": row.held_cents,
                "held_from": row.held_from.isoformat(),
                "months_held": row.months_held,
                "rate_bp": row.rate_bp,
                "interest_cents": row.interest_cents,
            }
            for row in rows
        ),
    )


INSURANCE_EXPIRY_COLUMNS = (
    "ends_on",
    "days_left",
    "lease_code",
    "tenant",
    "property_code",
    "charge_code",
    "charge_name",
    "amount_cents",
    "frequency",
    "outstanding_cents",
)


def insurance_expiry_csv(rows: list[InsuranceExpiryRow]) -> str:
    """The insurance charges ending in the window as a sheet, with the arrears behind them."""
    return write_sheet(
        INSURANCE_EXPIRY_COLUMNS,
        (
            {
                "ends_on": row.ends_on.isoformat(),
                "days_left": row.days_left,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "charge_code": row.charge_code,
                "charge_name": row.charge_name,
                "amount_cents": row.amount_cents,
                "frequency": row.frequency,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


RENEWAL_UPLIFT_COLUMNS = (
    "exercised_on",
    "lease_code",
    "successor_code",
    "tenant",
    "property_code",
    "rent_before_cents",
    "rent_after_cents",
    "uplift_cents",
    "uplift_bp",
)


def renewal_uplift_csv(rows: list[UpliftRow]) -> str:
    """Each renewal's rent either side as a sheet, with the uplift in money and in basis points."""
    return write_sheet(
        RENEWAL_UPLIFT_COLUMNS,
        (
            {
                "exercised_on": row.exercised_on.isoformat(),
                "lease_code": row.lease_code,
                "successor_code": row.successor_code or "",
                "tenant": row.tenant,
                "property_code": row.property_code,
                "rent_before_cents": row.rent_before_cents,
                "rent_after_cents": row.rent_after_cents,
                "uplift_cents": row.uplift_cents,
                "uplift_bp": row.uplift_bp,
            }
            for row in rows
        ),
    )


CASH_FORECAST_COLUMNS = (
    "week_start",
    "week_end",
    "invoices",
    "due_cents",
    "overdue_cents",
    "total_cents",
)


def cash_forecast_csv(rows: list[WeekBucket]) -> str:
    """The forecast as a sheet, one row per week with the overdue money in the first."""
    return write_sheet(
        CASH_FORECAST_COLUMNS,
        (
            {
                "week_start": row.week_start.isoformat(),
                "week_end": row.week_end.isoformat(),
                "invoices": row.invoices,
                "due_cents": row.due_cents,
                "overdue_cents": row.overdue_cents,
                "total_cents": row.total_cents,
            }
            for row in rows
        ),
    )


REVENUE_MIX_COLUMNS = ("kind", "lines", "leases", "billed_cents", "taxable_cents", "taxable_bp")


def revenue_mix_csv(rows: list[KindRow]) -> str:
    """The window by charge kind as a sheet, with how much of each kind carried tax."""
    return write_sheet(
        REVENUE_MIX_COLUMNS,
        (
            {
                "kind": row.kind,
                "lines": row.lines,
                "leases": row.leases,
                "billed_cents": row.billed_cents,
                "taxable_cents": row.taxable_cents,
                "taxable_bp": row.taxable_bp,
            }
            for row in rows
        ),
    )


CAM_TRUE_UP_QUEUE_COLUMNS = (
    "property_code",
    "fiscal_year",
    "pool",
    "status",
    "total_cents",
    "billed_cents",
    "open_cents",
    "recovered_bp",
)


def cam_true_up_queue_csv(rows: list[TrueUpQueueRow]) -> str:
    """The pools still to true up as a sheet, oldest year first with what each one still owes."""
    return write_sheet(
        CAM_TRUE_UP_QUEUE_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "fiscal_year": row.fiscal_year,
                "pool": row.name,
                "status": row.status,
                "total_cents": row.total_cents,
                "billed_cents": row.billed_cents,
                "open_cents": row.open_cents,
                "recovered_bp": row.recovered_bp,
            }
            for row in rows
        ),
    )


DEPOSIT_REFUND_QUEUE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "status",
    "ended_on",
    "days_since_end",
    "deducted_cents",
    "held_cents",
)


def deposit_refund_queue_csv(rows: list[RefundQueueRow]) -> str:
    """The refunds owed as a sheet, longest wait first with what is left to hand back."""
    return write_sheet(
        DEPOSIT_REFUND_QUEUE_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "status": row.status,
                "ended_on": row.ended_on.isoformat(),
                "days_since_end": row.days_since_end,
                "deducted_cents": row.deducted_cents,
                "held_cents": row.held_cents,
            }
            for row in rows
        ),
    )


DEPOSIT_GAP_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "agreed_cents",
    "held_cents",
    "gap_cents",
    "held_bp",
)


def deposit_gap_csv(rows: list[DepositGapRow]) -> str:
    """The agreed and held deposits as a sheet, with the shortfall each lease carries."""
    return write_sheet(
        DEPOSIT_GAP_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "agreed_cents": row.agreed_cents,
                "held_cents": row.held_cents,
                "gap_cents": row.gap_cents,
                "held_bp": row.held_bp,
            }
            for row in rows
        ),
    )


NOTICE_DEADLINE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "end_date",
    "notice_days",
    "decide_by",
    "days_left",
)


def notice_deadlines_csv(rows: list[NoticeRow]) -> str:
    """The decisions ahead as a sheet, soonest first with the last day to act on each."""
    return write_sheet(
        NOTICE_DEADLINE_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "end_date": row.end_date.isoformat(),
                "notice_days": row.notice_days,
                "decide_by": row.decide_by.isoformat(),
                "days_left": row.days_left,
            }
            for row in rows
        ),
    )


BILLING_GAP_COLUMNS = ("lease_code", "tenant", "property_code", "period_start", "gap")


def billing_gaps_csv(rows: list[BillingGapRow]) -> str:
    """The leases nobody billed as a sheet, so the run can be repeated against it."""
    return write_sheet(
        BILLING_GAP_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "period_start": row.period_start.isoformat(),
                "gap": row.gap,
            }
            for row in rows
        ),
    )


PAYMENT_APPLICATION_COLUMNS = ("id", "payment_id", "invoice_id", "amount_cents", "applied_on")


def payment_applications_csv(rows: list[PaymentApplication]) -> str:
    """Where a payment was applied as a sheet, with the id each application is taken back by."""
    return write_sheet(
        PAYMENT_APPLICATION_COLUMNS,
        (
            {
                "id": row.id,
                "payment_id": row.payment_id,
                "invoice_id": row.invoice_id,
                "amount_cents": row.amount_cents,
                "applied_on": row.applied_on.isoformat(),
            }
            for row in rows
        ),
    )


RECOVERY_BY_PROPERTY_COLUMNS = (
    "property_code",
    "pools",
    "total_cents",
    "billed_cents",
    "collected_cents",
    "recovery_bp",
)


def recovery_by_property_csv(rows: list[PropertyRecovery]) -> str:
    """CAM recovery per property as a sheet, worst recovery first."""
    return write_sheet(
        RECOVERY_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "pools": row.pools,
                "total_cents": row.total_cents,
                "billed_cents": row.billed_cents,
                "collected_cents": row.collected_cents,
                "recovery_bp": row.recovery_bp,
            }
            for row in rows
        ),
    )


TRUE_UPS_BY_PROPERTY_COLUMNS = (
    "property_code",
    "pools",
    "total_cents",
    "billed_cents",
    "open_cents",
    "recovered_bp",
)


def true_ups_by_property_csv(rows: list[PropertyTrueUps]) -> str:
    """The open CAM recovery per property as a sheet, largest balance first."""
    return write_sheet(
        TRUE_UPS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "pools": row.pools,
                "total_cents": row.total_cents,
                "billed_cents": row.billed_cents,
                "open_cents": row.open_cents,
                "recovered_bp": row.recovered_bp,
            }
            for row in rows
        ),
    )


RECOVERY_BY_YEAR_COLUMNS = (
    "fiscal_year",
    "pools",
    "total_cents",
    "billed_cents",
    "collected_cents",
    "recovery_bp",
)


def recovery_by_year_csv(rows: list[YearRecovery]) -> str:
    """The CAM recovery per fiscal year as a sheet, most recent first."""
    return write_sheet(
        RECOVERY_BY_YEAR_COLUMNS,
        (
            {
                "fiscal_year": row.fiscal_year,
                "pools": row.pools,
                "total_cents": row.total_cents,
                "billed_cents": row.billed_cents,
                "collected_cents": row.collected_cents,
                "recovery_bp": row.recovery_bp,
            }
            for row in rows
        ),
    )


TRUE_UPS_BY_YEAR_COLUMNS = ("fiscal_year", "pools", "total_cents", "open_cents", "recovered_bp")


def true_ups_by_year_csv(rows: list[YearTrueUps]) -> str:
    """The open CAM recovery per fiscal year as a sheet, most recent first."""
    return write_sheet(
        TRUE_UPS_BY_YEAR_COLUMNS,
        (
            {
                "fiscal_year": row.fiscal_year,
                "pools": row.pools,
                "total_cents": row.total_cents,
                "open_cents": row.open_cents,
                "recovered_bp": row.recovered_bp,
            }
            for row in rows
        ),
    )


__all__ = [
    "billing_gaps_csv",
    "cam_true_up_band_csv",
    "cam_true_up_queue_csv",
    "cam_true_up_queue_status_csv",
    "cash_forecast_csv",
    "deposit_gap_csv",
    "deposit_interest_csv",
    "deposit_refund_queue_csv",
    "insurance_expiry_csv",
    "notice_deadlines_by_band_csv",
    "notice_deadlines_by_month_csv",
    "notice_deadlines_by_tenant_csv",
    "notice_deadlines_csv",
    "payment_applications_csv",
    "recovery_by_property_csv",
    "recovery_by_year_csv",
    "renewal_uplift_csv",
    "revenue_mix_csv",
    "true_ups_by_property_csv",
    "true_ups_by_year_csv",
]


NOTICE_DEADLINE_MONTH_COLUMNS = ("month", "leases", "past_due", "soonest_days_left")


def notice_deadlines_by_month_csv(rows: list[MonthNotices]) -> str:
    """The notice decisions per month as a sheet, one line per month."""
    return write_sheet(
        NOTICE_DEADLINE_MONTH_COLUMNS,
        (
            {
                "month": row.month,
                "leases": row.leases,
                "past_due": row.past_due,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


NOTICE_BAND_COLUMNS = ("band", "leases", "past_due")


def notice_deadlines_by_band_csv(rows: list[NoticeBand]) -> str:
    """The decisions per band of days left as a sheet, the ones already gone first."""
    return write_sheet(
        NOTICE_BAND_COLUMNS,
        ({"band": row.band, "leases": row.leases, "past_due": row.past_due} for row in rows),
    )


TRUE_UP_BAND_COLUMNS = ("band", "pools", "open_cents")


def cam_true_up_band_csv(rows: list[OpenBand]) -> str:
    """The CAM true-up pools per band of open cost as a sheet, the recovered ones first."""
    return write_sheet(
        TRUE_UP_BAND_COLUMNS,
        ({"band": row.band, "pools": row.pools, "open_cents": row.open_cents} for row in rows),
    )


NOTICE_TENANT_COLUMNS = ("tenant", "leases", "past_due", "soonest_days_left")


def notice_deadlines_by_tenant_csv(rows: list[TenantNotices]) -> str:
    """The notice decisions per tenant as a sheet, the nearest deadline first."""
    return write_sheet(
        NOTICE_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "past_due": row.past_due,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


TRUE_UP_STATUS_COLUMNS = ("status", "pools", "total_cents", "open_cents")


def cam_true_up_queue_status_csv(rows: list[StatusQueue]) -> str:
    """The pool queue per status as a sheet, the most still to recover first."""
    return write_sheet(
        TRUE_UP_STATUS_COLUMNS,
        (
            {
                "status": row.status,
                "pools": row.pools,
                "total_cents": row.total_cents,
                "open_cents": row.open_cents,
            }
            for row in rows
        ),
    )
