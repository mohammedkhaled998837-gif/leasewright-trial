"""Spreadsheet exports: charges.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

from leasewright.io.exports.audit import RENT_GAP_TOTAL_COLUMNS
from leasewright.io.exports.money import ROLL_MOVEMENT_TOTAL_COLUMNS
from leasewright.io.sheet import write_sheet
from leasewright.models.portfolio import ChargeCode
from leasewright.service.arrears import ArrearsAgingRow
from leasewright.service.cam_year import PropertyYear
from leasewright.service.deposit_movements import (
    DepositMovementProperty,
    DepositMovementRow,
    MovementMonth,
    MovementTenant,
)
from leasewright.service.escalation_calendar import EscalationStep
from leasewright.service.lease_backlog import BacklogTotal
from leasewright.service.ledger import LedgerLine, LedgerLineTotal
from leasewright.service.percentage_rent_portfolio import PortfolioRow
from leasewright.service.rent_gap import RentGapTotal
from leasewright.service.roll_movement import MonthMovement, RollMovementTotal
from leasewright.service.tax_summary import TaxCodeRow

CHARGE_CODE_COLUMNS = ("code", "name", "kind", "allocation_basis", "taxable")


def charge_codes_csv(rows: list[ChargeCode]) -> str:
    """The charge-code list as a sheet, so a new property's codes can be copied in."""
    return write_sheet(
        CHARGE_CODE_COLUMNS,
        (
            {
                "code": row.code,
                "name": row.name,
                "kind": row.kind.value,
                "allocation_basis": row.allocation_basis.value,
                "taxable": "yes" if row.taxable else "no",
            }
            for row in rows
        ),
    )


def arrears_aging_csv(rows: list[ArrearsAgingRow]) -> str:
    """Each lease's arrears across the buckets as a sheet, oldest money named separately."""
    return write_sheet(
        ARREARS_AGING_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "current_cents": row.amount_in(0),
                "late_30_cents": row.amount_in(1),
                "late_60_cents": row.amount_in(2),
                "late_90_cents": row.amount_in(3),
                "over_90_cents": row.amount_in(4),
                "total_cents": row.total_cents,
            }
            for row in rows
        ),
    )


def percentage_rent_portfolio_csv(rows: list[PortfolioRow]) -> str:
    """Every lease carrying a percentage-rent term as a sheet, with what it still owes."""
    return write_sheet(
        PERCENTAGE_RENT_PORTFOLIO_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "lease_year": row.lease_year,
                "sales_cents": row.sales_cents,
                "computed_cents": row.computed_cents,
                "billed_cents": row.billed_cents,
                "owed_cents": row.owed_cents,
            }
            for row in rows
        ),
    )


ARREARS_AGING_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "current_cents",
    "late_30_cents",
    "late_60_cents",
    "late_90_cents",
    "over_90_cents",
    "total_cents",
)


def tax_code_csv(rows: list[TaxCodeRow]) -> str:
    """The taxable and exempt bases by charge code, which is what a filing is checked against."""
    return write_sheet(
        TAX_CODE_COLUMNS,
        (
            {
                "charge_code": row.charge_code,
                "charge_name": row.charge_name,
                "lines": row.lines,
                "taxable_cents": row.taxable_cents,
                "exempt_cents": row.exempt_cents,
            }
            for row in rows
        ),
    )


PERCENTAGE_RENT_PORTFOLIO_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "lease_year",
    "sales_cents",
    "computed_cents",
    "billed_cents",
    "owed_cents",
)


def cam_year_csv(year: PropertyYear) -> str:
    """One property's CAM year as a sheet, so a fiscal-year close can be filed with the pools."""
    return write_sheet(
        CAM_YEAR_COLUMNS,
        (
            {
                "pool": pool.name,
                "status": pool.status,
                "total_cents": pool.total_cents,
                "billed_cents": pool.billed_cents,
                "true_up_cents": pool.true_up_cents,
                "open_cents": pool.open_cents,
            }
            for pool in year.pools
        ),
    )


TAX_CODE_COLUMNS = ("charge_code", "charge_name", "lines", "taxable_cents", "exempt_cents")


def ledger_accounts_csv(totals: list[LedgerLineTotal]) -> str:
    """The window per account as a sheet, with the taxable money kept apart from the exempt."""
    return write_sheet(
        POSTING_ACCOUNT_COLUMNS,
        (
            {
                "charge_code": total.charge_code,
                "lines": total.lines,
                "amount_cents": total.amount_cents,
                "taxable_cents": total.taxable_cents,
                "exempt_cents": total.exempt_cents,
            }
            for total in totals
        ),
    )


CAM_YEAR_COLUMNS = (
    "pool",
    "status",
    "total_cents",
    "billed_cents",
    "true_up_cents",
    "open_cents",
)


def ledger_csv(rows: list[LedgerLine]) -> str:
    """Every invoice line as a sheet, which is what an accountant posts into a ledger."""
    return write_sheet(
        POSTING_COLUMNS,
        (
            {
                "invoice_number": row.invoice_number,
                "issue_date": row.issue_date.isoformat(),
                "status": row.status,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "charge_code": row.charge_code,
                "description": row.description,
                "period_start": row.period_start.isoformat(),
                "period_end": row.period_end.isoformat(),
                "amount_cents": row.amount_cents,
                "taxable": "yes" if row.taxable else "no",
            }
            for row in rows
        ),
    )


POSTING_ACCOUNT_COLUMNS = ("charge_code", "lines", "amount_cents", "taxable_cents", "exempt_cents")

POSTING_COLUMNS = (
    "invoice_number",
    "issue_date",
    "status",
    "lease_code",
    "tenant",
    "property_code",
    "charge_code",
    "description",
    "period_start",
    "period_end",
    "amount_cents",
    "taxable",
)


def deposit_movements_csv(rows: list[DepositMovementRow]) -> str:
    """The deposit ledger over a window as a sheet, with the reason each movement gives."""
    return write_sheet(
        DEPOSIT_MOVEMENT_COLUMNS,
        (
            {
                "occurred_on": row.occurred_on.isoformat(),
                "kind": row.kind,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "amount_cents": row.amount_cents,
                "reason": row.reason or "",
            }
            for row in rows
        ),
    )


BACKLOG_TOTAL_COLUMNS = (
    "property_code",
    "leases",
    "months_left",
    "monthly_rent_cents",
    "backlog_cents",
    "open_ended",
)

DEPOSIT_MOVEMENT_COLUMNS = (
    "occurred_on",
    "kind",
    "lease_code",
    "tenant",
    "property_code",
    "amount_cents",
    "reason",
)


def lease_backlog_totals_csv(totals: list[BacklogTotal]) -> str:
    """The backlog per property as a sheet, which is the line a valuation is built on."""
    return write_sheet(
        BACKLOG_TOTAL_COLUMNS,
        (
            {
                "property_code": total.property_code,
                "leases": total.leases,
                "months_left": total.months_left,
                "monthly_rent_cents": total.monthly_rent_cents,
                "backlog_cents": total.backlog_cents,
                "open_ended": total.open_ended,
            }
            for total in totals
        ),
    )


def rent_gap_totals_csv(totals: list[RentGapTotal]) -> str:
    """The gap per property as a sheet, which is the line a review quotes."""
    return write_sheet(
        RENT_GAP_TOTAL_COLUMNS,
        (
            {
                "property_code": total.property_code,
                "leases": total.leases,
                "rent_cents": total.rent_cents,
                "market_rent_cents": total.market_rent_cents,
                "gap_cents": total.gap_cents,
                "under_market": total.under_market,
            }
            for total in totals
        ),
    )


def escalation_calendar_csv(rows: list[EscalationStep]) -> str:
    """The window's rent steps as a sheet, with the rent either side of each one."""
    return write_sheet(
        ESCALATION_CALENDAR_COLUMNS,
        (
            {
                "effective_date": step.effective_date.isoformat(),
                "lease_code": step.lease_code,
                "tenant": step.tenant,
                "property_code": step.property_code,
                "kind": step.kind,
                "percent_bp": "" if step.percent_bp is None else step.percent_bp,
                "amount_cents": "" if step.amount_cents is None else step.amount_cents,
                "rent_before_cents": step.rent_before_cents,
                "rent_after_cents": step.rent_after_cents,
                "step_cents": step.step_cents,
            }
            for step in rows
        ),
    )


def roll_movement_totals_csv(totals: list[RollMovementTotal]) -> str:
    """The movement per property as a sheet, which is the line a report quotes."""
    return write_sheet(
        ROLL_MOVEMENT_TOTAL_COLUMNS,
        (
            {
                "property_code": total.property_code,
                "started": total.started,
                "ended": total.ended,
                "stepped": total.stepped,
                "delta_cents": total.delta_cents,
            }
            for total in totals
        ),
    )


ESCALATION_CALENDAR_COLUMNS = (
    "effective_date",
    "lease_code",
    "tenant",
    "property_code",
    "kind",
    "percent_bp",
    "amount_cents",
    "rent_before_cents",
    "rent_after_cents",
    "step_cents",
)

__all__ = [
    "ARREARS_AGING_COLUMNS",
    "BACKLOG_TOTAL_COLUMNS",
    "CAM_YEAR_COLUMNS",
    "CHARGE_CODE_COLUMNS",
    "DEPOSIT_MOVEMENT_COLUMNS",
    "ESCALATION_CALENDAR_COLUMNS",
    "PERCENTAGE_RENT_PORTFOLIO_COLUMNS",
    "POSTING_ACCOUNT_COLUMNS",
    "POSTING_COLUMNS",
    "TAX_CODE_COLUMNS",
    "arrears_aging_csv",
    "cam_year_csv",
    "charge_codes_csv",
    "deposit_movement_tenant_csv",
    "deposit_movements_by_month_csv",
    "deposit_movements_by_property_csv",
    "deposit_movements_csv",
    "escalation_calendar_csv",
    "lease_backlog_totals_csv",
    "ledger_accounts_csv",
    "ledger_csv",
    "percentage_rent_portfolio_csv",
    "rent_gap_totals_csv",
    "roll_movement_month_csv",
    "roll_movement_totals_csv",
    "tax_code_csv",
]


DEPOSIT_MOVEMENT_PROPERTY_COLUMNS = ("property_code", "movements", "amount_cents")


def deposit_movements_by_property_csv(rows: list[DepositMovementProperty]) -> str:
    """The deposit ledger per property as a sheet, one line per property."""
    return write_sheet(
        DEPOSIT_MOVEMENT_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "movements": row.movements,
                "amount_cents": row.amount_cents,
            }
            for row in rows
        ),
    )


DEPOSIT_MOVEMENT_MONTH_COLUMNS = ("month", "movements", "amount_cents")


def deposit_movements_by_month_csv(rows: list[MovementMonth]) -> str:
    """The deposit ledger per month as a sheet, earliest month first."""
    return write_sheet(
        DEPOSIT_MOVEMENT_MONTH_COLUMNS,
        (
            {"month": row.month, "movements": row.movements, "amount_cents": row.amount_cents}
            for row in rows
        ),
    )


ROLL_MONTH_COLUMNS = ("period", "started", "ended", "stepped", "delta_cents")


def roll_movement_month_csv(rows: list[MonthMovement]) -> str:
    """The movement per month as a sheet, the oldest month first."""
    return write_sheet(
        ROLL_MONTH_COLUMNS,
        (
            {
                "period": row.period,
                "started": row.started,
                "ended": row.ended,
                "stepped": row.stepped,
                "delta_cents": row.delta_cents,
            }
            for row in rows
        ),
    )


DEPOSIT_MOVEMENT_TENANT_COLUMNS = ("tenant", "movements", "in_cents", "out_cents")


def deposit_movement_tenant_csv(rows: list[MovementTenant]) -> str:
    """The deposit ledger per tenant as a sheet, the largest movement first."""
    return write_sheet(
        DEPOSIT_MOVEMENT_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "movements": row.movements,
                "in_cents": row.in_cents,
                "out_cents": row.out_cents,
            }
            for row in rows
        ),
    )
