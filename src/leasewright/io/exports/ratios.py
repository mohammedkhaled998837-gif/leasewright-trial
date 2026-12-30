"""Spreadsheet exports: the ratios that price one thing against another.

A share of the roll, a cost against a rent, a rate against what was billed: these are the answers
that only exist as a division, so they live together and leave the compared sheets to their own
file.
"""

from __future__ import annotations

from datetime import date

from leasewright.io.exports.sheet_rows import sheet_export
from leasewright.service.allocation_spread import SpreadRow
from leasewright.service.arrears_intensity import IntensityRow
from leasewright.service.arrears_velocity import VelocityRow
from leasewright.service.bad_debt_rate import RateRow
from leasewright.service.billing_lag import LagRow
from leasewright.service.correction_rate import CorrectionRate
from leasewright.service.cost_ratio import RatioRow
from leasewright.service.escalation_missing import MissingStepRow
from leasewright.service.fee_yield import FeeRow
from leasewright.service.income_density import DensityRow
from leasewright.service.notice_exposure import ExposureRow
from leasewright.service.notice_vs_term import NoticeTermRow
from leasewright.service.refund_lag import LagRow as RefundLagRow
from leasewright.service.rent_at_risk import RiskRow
from leasewright.service.rent_yield import YieldRow
from leasewright.service.scheduled_growth import GrowthRow
from leasewright.service.tenancy_length import TenancyRow
from leasewright.service.tenant_concentration import TenantShare
from leasewright.service.vacancy_cost import VacancyCostRow

__all__ = [
    "allocation_spread_csv",
    "arrears_intensity_csv",
    "arrears_velocity_csv",
    "bad_debt_rate_csv",
    "billing_lag_csv",
    "correction_rate_csv",
    "cost_ratio_csv",
    "escalation_missing_csv",
    "fee_yield_csv",
    "income_density_csv",
    "notice_exposure_csv",
    "notice_vs_term_csv",
    "refund_lag_csv",
    "rent_at_risk_csv",
    "rent_yield_csv",
    "scheduled_growth_csv",
    "tenancy_length_csv",
    "tenant_share_csv",
    "vacancy_cost_csv",
]


RENT_YIELD_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "area_sqm",
    "rent_per_sqm_cents",
    "market_per_sqm_cents",
    "gap_bp",
)


def rent_yield_csv(rows: list[YieldRow]) -> str:
    """The rent per square metre as a sheet, the furthest below market first."""
    return sheet_export(
        RENT_YIELD_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "unit_code": row.unit_code,
            "area_sqm": round(row.area_sqm, 3),
            "rent_per_sqm_cents": row.rent_per_sqm_cents,
            "market_per_sqm_cents": row.market_per_sqm_cents,
            "gap_bp": row.gap_bp,
        },
    )


ARREARS_VELOCITY_COLUMNS = (
    "tenant",
    "invoices",
    "outstanding_cents",
    "weighted_days",
    "slow_cents",
)


def arrears_velocity_csv(rows: list[VelocityRow]) -> str:
    """The arrears velocity per tenant as a sheet, the oldest money first."""
    return sheet_export(ARREARS_VELOCITY_COLUMNS, rows)


BAD_DEBT_RATE_COLUMNS = ("property_code", "billed_cents", "written_off_cents", "recovered_cents")


def bad_debt_rate_csv(rows: list[RateRow]) -> str:
    """The bad debt against what was billed as a sheet, the worst rate first."""
    return sheet_export(BAD_DEBT_RATE_COLUMNS, rows)


CORRECTION_RATE_COLUMNS = ("invoices", "corrections")


def correction_rate_csv(rows: list[CorrectionRate]) -> str:
    """The corrections against the invoices issued as a sheet."""
    return sheet_export(CORRECTION_RATE_COLUMNS, rows)


FEE_YIELD_COLUMNS = ("property_code", "invoices", "billed_cents", "outstanding_cents")


def fee_yield_csv(rows: list[FeeRow]) -> str:
    """The fees billed and what came in as a sheet, the worst yield first."""
    return sheet_export(FEE_YIELD_COLUMNS, rows)


COST_RATIO_COLUMNS = ("lease_code", "tenant", "property_code", "rent_cents", "cost_cents")


def cost_ratio_csv(rows: list[RatioRow]) -> str:
    """The cost against the rent per lease as a sheet, the heaviest first."""
    return sheet_export(COST_RATIO_COLUMNS, rows)


INCOME_DENSITY_COLUMNS = ("property_code", "billed_cents", "area_milli_sqm")


def income_density_csv(rows: list[DensityRow]) -> str:
    """The billing against the let area as a sheet, the densest first."""
    return sheet_export(INCOME_DENSITY_COLUMNS, rows)


TENANT_SHARE_COLUMNS = ("tenant", "leases", "rent_cents", "share_bp")


def tenant_share_csv(rows: list[TenantShare]) -> str:
    """The rent per tenant as a sheet, the largest first."""
    return sheet_export(TENANT_SHARE_COLUMNS, rows)


RENT_AT_RISK_COLUMNS = ("tenant", "concerns", "rent_cents")


def rent_at_risk_csv(rows: list[RiskRow]) -> str:
    """The rent per tenant with its concern count as a sheet, the most flagged first."""
    return sheet_export(RENT_AT_RISK_COLUMNS, rows)


NOTICE_EXPOSURE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "kind",
    "decide_by",
    "days_left",
    "rent_cents",
    "months_left",
    "at_stake_cents",
)


def notice_exposure_csv(rows: list[ExposureRow]) -> str:
    """The decisions at stake as a sheet, the nearest deadline first."""
    return sheet_export(
        NOTICE_EXPOSURE_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "kind": row.kind,
            "decide_by": row.decide_by.isoformat(),
            "days_left": row.days_left,
            "rent_cents": row.rent_cents,
            "months_left": row.months_left,
            "at_stake_cents": row.at_stake_cents,
        },
    )


BILLING_LAG_COLUMNS = ("number", "property_code", "period_end", "issued_on")


def billing_lag_csv(rows: list[LagRow]) -> str:
    """The billing lag per invoice as a sheet, the worst first."""
    return sheet_export(
        BILLING_LAG_COLUMNS,
        rows,
        values=lambda row: {
            "number": row.number,
            "property_code": row.property_code,
            "period_end": row.period_end.isoformat(),
            "issued_on": row.issued_on.isoformat(),
        },
    )


REFUND_LAG_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "ended_on",
    "refunded_on",
    "amount_cents",
)


def refund_lag_csv(rows: list[RefundLagRow]) -> str:
    """The refund lag per tenancy as a sheet, the longest wait first."""
    return sheet_export(
        REFUND_LAG_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "ended_on": row.ended_on.isoformat(),
            "refunded_on": row.refunded_on.isoformat(),
            "amount_cents": row.amount_cents,
        },
    )


SCHEDULED_GROWTH_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "effective_date",
    "rent_before_cents",
    "rent_after_cents",
)


def scheduled_growth_csv(rows: list[GrowthRow]) -> str:
    """The agreed steps as a sheet, the soonest first."""
    return sheet_export(
        SCHEDULED_GROWTH_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "effective_date": row.effective_date.isoformat(),
            "rent_before_cents": row.rent_before_cents,
            "rent_after_cents": row.rent_after_cents,
        },
    )


ALLOCATION_SPREAD_COLUMNS = (
    "pool_id",
    "pool_name",
    "property_code",
    "fiscal_year",
    "leases",
    "lowest_per_sqm_cents",
    "highest_per_sqm_cents",
)


def allocation_spread_csv(rows: list[SpreadRow]) -> str:
    """The per-square-metre spread per pool as a sheet, the widest first."""
    return sheet_export(ALLOCATION_SPREAD_COLUMNS, rows)


ARREARS_INTENSITY_COLUMNS = ("property_code", "units", "invoices", "outstanding_cents")


def arrears_intensity_csv(rows: list[IntensityRow]) -> str:
    """The open money per let unit as a sheet, the deepest first."""
    return sheet_export(ARREARS_INTENSITY_COLUMNS, rows)


TENANCY_LENGTH_COLUMNS = ("lease_code", "property_code", "started_on", "ended_on", "months")


def tenancy_length_csv(rows: list[TenancyRow]) -> str:
    """The ended tenancies as a sheet, the shortest first."""
    return sheet_export(
        TENANCY_LENGTH_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "started_on": row.started_on.isoformat(),
            "ended_on": row.ended_on.isoformat(),
            "months": row.months,
        },
    )


VACANCY_COST_COLUMNS = ("property_code", "unit_code", "days", "gaps", "market_rent_cents")


def vacancy_cost_csv(rows: list[VacancyCostRow]) -> str:
    """The empty days priced per unit as a sheet, the most expensive first."""
    return sheet_export(VACANCY_COST_COLUMNS, rows)


NOTICE_TERM_COLUMNS = (
    "lease_code",
    "property_code",
    "start_date",
    "end_date",
    "term_days",
    "notice_days",
    "impossible",
)


def notice_vs_term_csv(rows: list[NoticeTermRow]) -> str:
    """Every lease that asks for notice, the impossible ones first."""
    return sheet_export(
        NOTICE_TERM_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "start_date": row.start_date.isoformat(),
            "end_date": row.end_date.isoformat(),
            "term_days": row.term_days,
            "notice_days": row.notice_days,
            "impossible": "yes" if row.is_impossible else "",
        },
    )


MISSING_STEP_COLUMNS = (
    "lease_code",
    "property_code",
    "start_date",
    "end_date",
    "rent_cents",
    "steps",
    "missing",
)


def escalation_missing_csv(rows: list[MissingStepRow], *, as_of: date) -> str:
    """Every running lease with the steps it carries, the ones with none first."""
    return sheet_export(
        MISSING_STEP_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "start_date": row.start_date.isoformat(),
            "end_date": "" if row.end_date is None else row.end_date.isoformat(),
            "rent_cents": row.rent_cents,
            "steps": row.steps,
            "missing": "yes" if row.is_missing(as_of) else "",
        },
    )
