"""Spreadsheet exports: the cuts stated by band, by age or by code.

These answer a question about a range rather than about a property: how old the money
is, how much of it sits in a band, or what one code billed. They live apart from the
per-property sheets so neither file grows past what a reader holds in one pass.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.service.adjustment_register import MonthAdjustment
from leasewright.service.charge_register import FrequencyCharges, MonthCharges
from leasewright.service.deposit_gap import GapBand
from leasewright.service.deposit_interest import DepositAge, InterestBand
from leasewright.service.deposit_refund_queue import RefundAge, RefundBand
from leasewright.service.escalation_calendar import TenantSteps
from leasewright.service.insurance_expiry import CodeInsurance, InsuranceBand
from leasewright.service.notice_exposure import ExposureTotal
from leasewright.service.payment_behaviour import BehaviourBand, WorstBand
from leasewright.service.step_totals import MonthSteps
from leasewright.service.unapplied_cash import UnappliedBand, UnappliedTenant
from leasewright.service.unit_vacancy import UnitGapBand
from leasewright.service.write_off import ReasonWriteOff, TenantWriteOff

__all__ = [
    "adjustment_month_csv",
    "bad_debt_by_reason_csv",
    "bad_debt_by_tenant_csv",
    "behaviour_by_band_csv",
    "behaviour_worst_csv",
    "charge_register_frequency_csv",
    "charge_register_month_csv",
    "deposit_age_csv",
    "deposit_gap_by_band_csv",
    "deposit_interest_band_csv",
    "insurance_by_band_csv",
    "insurance_by_code_csv",
    "notice_exposure_total_csv",
    "refunds_by_age_csv",
    "refunds_by_band_csv",
    "steps_by_month_csv",
    "steps_by_tenant_csv",
    "unapplied_band_csv",
    "unapplied_tenant_csv",
    "unit_vacancy_gap_csv",
]

__all__ = [
    "adjustment_month_csv",
    "bad_debt_by_reason_csv",
    "bad_debt_by_tenant_csv",
    "behaviour_by_band_csv",
    "behaviour_worst_csv",
    "charge_register_frequency_csv",
    "charge_register_month_csv",
    "deposit_age_csv",
    "deposit_gap_by_band_csv",
    "deposit_interest_band_csv",
    "insurance_by_band_csv",
    "insurance_by_code_csv",
    "notice_exposure_total_csv",
    "refunds_by_age_csv",
    "refunds_by_band_csv",
    "steps_by_month_csv",
    "steps_by_tenant_csv",
    "unapplied_band_csv",
    "unapplied_tenant_csv",
    "unit_vacancy_gap_csv",
]


DEPOSIT_AGE_COLUMNS = ("bucket", "leases", "held_cents")


def deposit_age_csv(rows: list[DepositAge]) -> str:
    """The deposit age profile as a sheet, longest band last."""
    return write_sheet(
        DEPOSIT_AGE_COLUMNS,
        (
            {"bucket": row.bucket, "leases": row.leases, "held_cents": row.held_cents}
            for row in rows
        ),
    )


REFUNDS_BY_AGE_COLUMNS = ("bucket", "leases", "held_cents")


def refunds_by_age_csv(rows: list[RefundAge]) -> str:
    """The held deposits banded by waiting time as a sheet, longest band last."""
    return write_sheet(
        REFUNDS_BY_AGE_COLUMNS,
        (
            {"bucket": row.bucket, "leases": row.leases, "held_cents": row.held_cents}
            for row in rows
        ),
    )


STEPS_BY_MONTH_COLUMNS = ("month", "steps", "leases", "step_cents")


def steps_by_month_csv(rows: list[MonthSteps]) -> str:
    """The rent steps per month as a sheet, earliest month first."""
    return write_sheet(
        STEPS_BY_MONTH_COLUMNS,
        (
            {
                "month": row.month,
                "steps": row.steps,
                "leases": row.leases,
                "step_cents": row.step_cents,
            }
            for row in rows
        ),
    )


FREQUENCY_CHARGE_COLUMNS = ("frequency", "charges", "leases", "monthly_cents")


def charge_register_frequency_csv(rows: list[FrequencyCharges]) -> str:
    """The charges in force per billing frequency as a sheet, one line per frequency."""
    return write_sheet(
        FREQUENCY_CHARGE_COLUMNS,
        (
            {
                "frequency": row.frequency,
                "charges": row.charges,
                "leases": row.leases,
                "monthly_cents": row.monthly_cents,
            }
            for row in rows
        ),
    )


INSURANCE_BAND_COLUMNS = ("band", "charges", "amount_cents", "outstanding_cents")


def insurance_by_band_csv(rows: list[InsuranceBand]) -> str:
    """The expiring insurance per band of days left as a sheet, nearest band first."""
    return write_sheet(
        INSURANCE_BAND_COLUMNS,
        (
            {
                "band": row.band,
                "charges": row.charges,
                "amount_cents": row.amount_cents,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


GAP_BAND_COLUMNS = ("band", "leases", "gap_cents")


def deposit_gap_by_band_csv(rows: list[GapBand]) -> str:
    """The deposit shortfalls per band as a sheet, the worst band last."""
    return write_sheet(
        GAP_BAND_COLUMNS,
        ({"band": row.band, "leases": row.leases, "gap_cents": row.gap_cents} for row in rows),
    )


REFUND_BAND_COLUMNS = ("band", "refunds", "held_cents")


def refunds_by_band_csv(rows: list[RefundBand]) -> str:
    """The refunds per band of waiting as a sheet, the shortest wait first."""
    return write_sheet(
        REFUND_BAND_COLUMNS,
        ({"band": row.band, "refunds": row.refunds, "held_cents": row.held_cents} for row in rows),
    )


BEHAVIOUR_BAND_COLUMNS = ("band", "rows", "late_days")


def behaviour_by_band_csv(rows: list[BehaviourBand]) -> str:
    """The payment behaviour per band of lateness as a sheet, the freshest band first."""
    return write_sheet(
        BEHAVIOUR_BAND_COLUMNS,
        ({"band": row.band, "rows": row.rows, "late_days": row.late_days} for row in rows),
    )


INTEREST_BAND_COLUMNS = ("band", "leases", "interest_cents")


def deposit_interest_band_csv(rows: list[InterestBand]) -> str:
    """The deposit interest per band of holding time as a sheet, the shortest first."""
    return write_sheet(
        INTEREST_BAND_COLUMNS,
        (
            {"band": row.band, "leases": row.leases, "interest_cents": row.interest_cents}
            for row in rows
        ),
    )


INSURANCE_CODE_COLUMNS = ("charge_code", "charges", "amount_cents", "outstanding_cents")


def insurance_by_code_csv(rows: list[CodeInsurance]) -> str:
    """The lapsing insurance per charge code as a sheet, the biggest exposure first."""
    return write_sheet(
        INSURANCE_CODE_COLUMNS,
        (
            {
                "charge_code": row.charge_code,
                "charges": row.charges,
                "amount_cents": row.amount_cents,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


CHARGE_MONTH_COLUMNS = ("month", "charges", "leases", "monthly_cents")


def charge_register_month_csv(rows: list[MonthCharges]) -> str:
    """The charges in force per month they started as a sheet, earliest month first."""
    return write_sheet(
        CHARGE_MONTH_COLUMNS,
        (
            {
                "month": row.month,
                "charges": row.charges,
                "leases": row.leases,
                "monthly_cents": row.monthly_cents,
            }
            for row in rows
        ),
    )


UNAPPLIED_BAND_COLUMNS = ("band", "receipts", "unapplied_cents")


def unapplied_band_csv(rows: list[UnappliedBand]) -> str:
    """The unapplied cash per band of waiting as a sheet, the freshest first."""
    return write_sheet(
        UNAPPLIED_BAND_COLUMNS,
        (
            {"band": row.band, "receipts": row.receipts, "unapplied_cents": row.unapplied_cents}
            for row in rows
        ),
    )


UNAPPLIED_TENANT_COLUMNS = ("tenant", "receipts", "unapplied_cents", "oldest_days")


def unapplied_tenant_csv(rows: list[UnappliedTenant]) -> str:
    """The unapplied cash per tenant as a sheet, the largest balance first."""
    return write_sheet(
        UNAPPLIED_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "receipts": row.receipts,
                "unapplied_cents": row.unapplied_cents,
                "oldest_days": row.oldest_days,
            }
            for row in rows
        ),
    )


BEHAVIOUR_WORST_COLUMNS = ("band", "tenants", "late_days")


def behaviour_worst_csv(rows: list[WorstBand]) -> str:
    """The tenants per worst-lateness band as a sheet, the promptest first."""
    return write_sheet(
        BEHAVIOUR_WORST_COLUMNS,
        ({"band": row.band, "tenants": row.tenants, "late_days": row.late_days} for row in rows),
    )


STEPS_BY_TENANT_COLUMNS = ("tenant", "steps", "step_cents")


def steps_by_tenant_csv(rows: list[TenantSteps]) -> str:
    """The rent steps per tenant as a sheet, the largest step first."""
    return write_sheet(
        STEPS_BY_TENANT_COLUMNS,
        ({"tenant": row.tenant, "steps": row.steps, "step_cents": row.step_cents} for row in rows),
    )


BAD_DEBT_BY_TENANT_COLUMNS = (
    "tenant",
    "movements",
    "written_off_cents",
    "recovered_cents",
    "net_cents",
)


def bad_debt_by_tenant_csv(rows: list[TenantWriteOff]) -> str:
    """The bad debt per tenant as a sheet, the largest net loss first."""
    return write_sheet(
        BAD_DEBT_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "movements": row.movements,
                "written_off_cents": row.written_off_cents,
                "recovered_cents": row.recovered_cents,
                "net_cents": row.net_cents,
            }
            for row in rows
        ),
    )


BAD_DEBT_BY_REASON_COLUMNS = (
    "reason",
    "movements",
    "written_off_cents",
    "recovered_cents",
)


def bad_debt_by_reason_csv(rows: list[ReasonWriteOff]) -> str:
    """The bad debt per stated reason as a sheet, the largest loss first."""
    return write_sheet(
        BAD_DEBT_BY_REASON_COLUMNS,
        (
            {
                "reason": row.reason,
                "movements": row.movements,
                "written_off_cents": row.written_off_cents,
                "recovered_cents": row.recovered_cents,
            }
            for row in rows
        ),
    )


UNIT_VACANCY_GAP_COLUMNS = ("band", "units", "days")


def unit_vacancy_gap_csv(rows: list[UnitGapBand]) -> str:
    """The units per longest-gap band as a sheet, the shortest gap first."""
    return write_sheet(
        UNIT_VACANCY_GAP_COLUMNS,
        ({"band": row.band, "units": row.units, "days": row.days} for row in rows),
    )


ADJUSTMENT_MONTH_COLUMNS = ("period", "adjustments", "amount_cents")


def adjustment_month_csv(rows: list[MonthAdjustment]) -> str:
    """The adjustments per month as a sheet, the oldest month first."""
    return write_sheet(
        ADJUSTMENT_MONTH_COLUMNS,
        (
            {
                "period": row.period,
                "adjustments": row.adjustments,
                "amount_cents": row.amount_cents,
            }
            for row in rows
        ),
    )


NOTICE_HORIZON_COLUMNS = ("horizon", "decisions", "at_stake_cents")


def notice_exposure_total_csv(rows: list[ExposureTotal]) -> str:
    """The deadlines per horizon as a sheet, the soonest first."""
    return write_sheet(
        NOTICE_HORIZON_COLUMNS,
        (
            {
                "horizon": row.horizon,
                "decisions": row.decisions,
                "at_stake_cents": row.at_stake_cents,
            }
            for row in rows
        ),
    )
