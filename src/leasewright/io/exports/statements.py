"""Spreadsheet exports: statements.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

from leasewright.io.exports._shared import _record
from leasewright.io.exports.audit import ADJUSTMENT_COLUMNS
from leasewright.io.exports.money import _totals
from leasewright.io.sheet import write_sheet
from leasewright.service.adjustment_register import AdjustmentRow, TenantAdjustment
from leasewright.service.cash_position import CashPosition
from leasewright.service.charge_register import ChargeLine, PropertyTotal
from leasewright.service.close_check import CloseCheckRow
from leasewright.service.contracted_income import ContractedMonth, ContractedYear
from leasewright.service.income import IncomeRow, KindIncome
from leasewright.service.owner_distribution import (
    DistributionPreview,
    OwnerDistribution,
    OwnerDistributionService,
)
from leasewright.service.owner_statement import OwnerStatement
from leasewright.service.register import RegisterRow
from leasewright.service.statements import Statement, StatementLine
from leasewright.service.turnover import TurnoverBand, TurnoverRow

OWNER_STATEMENT_COLUMNS = (
    "property_code",
    "period_start",
    "period_end",
    "charge_code",
    "charge_name",
    "billed_cents",
    "credited_cents",
    "leases_billed",
    "collected_cents",
    "arrears_cents",
    "deposits_held_cents",
    "distributed_cents",
    "undistributed_cents",
)


def owner_statement_csv(statement: OwnerStatement) -> str:
    """One row per charge code, with the statement totals repeated on each row.

    The totals repeat on purpose: an owner who filters to one charge code still
    needs to see the period's collection and arrears, and a summary row would be
    lost the moment the sheet is sorted.
    """
    if not statement.lines:
        return write_sheet(OWNER_STATEMENT_COLUMNS, [_totals(statement, None)])
    return write_sheet(
        OWNER_STATEMENT_COLUMNS, [_totals(statement, line) for line in statement.lines]
    )


STATEMENT_LINE_COLUMNS = (
    "date",
    "reference",
    "description",
    "amount_cents",
    "balance_cents",
)


def statement_csv(statement: Statement) -> str:
    """One row per movement, in date order, with the balance after each."""
    return write_sheet(
        STATEMENT_LINE_COLUMNS,
        (_statement_record(line) for line in statement.lines),
    )


def _statement_record(line: StatementLine) -> dict[str, object]:
    """A statement line as a sheet record; the date column is called ``date``, not its field."""
    record = _record(line, dates=("occurred_on",))
    record["date"] = record.pop("occurred_on")
    return record


DISTRIBUTION_COLUMNS = (
    "id",
    "property_code",
    "period_start",
    "period_end",
    "collected_cents",
    "management_fee_cents",
    "reserve_cents",
    "distributed_cents",
    "status",
    "reversal_reason",
)


def distributions_csv(service: OwnerDistributionService, property_code: str | None = None) -> str:
    """One row per distribution, with the reason when one was reversed."""
    return write_sheet(
        DISTRIBUTION_COLUMNS,
        (_distribution_record(item) for item in service.all(property_code=property_code)),
    )


def _distribution_record(item: OwnerDistribution) -> dict[str, object]:
    """A distribution as a sheet record, with its state spelled out rather than a flag."""
    record = _record(item, dates=("period_start", "period_end"), empty=("reversal_reason",))
    record["status"] = "reversed" if item.is_reversed else "paid"
    return record


INCOME_COLUMNS = (
    "charge_code",
    "name",
    "kind",
    "line_count",
    "taxable_cents",
    "exempt_cents",
    "total_cents",
)


def income_csv(rows: list[IncomeRow]) -> str:
    """Income by charge code as a sheet, for whoever reports on the portfolio's revenue."""
    return write_sheet(
        INCOME_COLUMNS,
        (_record(row, dates=()) for row in rows),
    )


CASH_POSITION_COLUMNS = (
    "property_code",
    "period_start",
    "period_end",
    "billed_cents",
    "credited_cents",
    "net_billed_cents",
    "collected_cents",
    "refunded_cents",
    "written_off_cents",
    "uncollected_cents",
    "distributed_cents",
    "undistributed_cents",
    "deposits_held_cents",
    "arrears_cents",
)


def cash_position_csv(position: CashPosition) -> str:
    """One property's position as a single-row sheet, for the monthly report pack."""
    return write_sheet(
        CASH_POSITION_COLUMNS,
        [
            {
                "property_code": position.property_code,
                "period_start": position.period_start.isoformat(),
                "period_end": position.period_end.isoformat(),
                "billed_cents": position.billed_cents,
                "credited_cents": position.credited_cents,
                "net_billed_cents": position.net_billed_cents,
                "collected_cents": position.collected_cents,
                "refunded_cents": position.refunded_cents,
                "written_off_cents": position.written_off_cents,
                "uncollected_cents": position.uncollected_cents,
                "distributed_cents": position.distributed_cents,
                "undistributed_cents": position.undistributed_cents,
                "deposits_held_cents": position.deposits_held_cents,
                "arrears_cents": position.arrears_cents,
            }
        ],
    )


DISTRIBUTION_PREVIEW_COLUMNS = (
    "property_code",
    "collected_cents",
    "management_fee_cents",
    "reserve_cents",
    "distributable_cents",
    "state",
)


def distribution_preview_csv(rows: list[DistributionPreview]) -> str:
    """What a distribution run would pay as a sheet, with what stops each refusal."""
    return write_sheet(
        DISTRIBUTION_PREVIEW_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "collected_cents": row.collected_cents,
                "management_fee_cents": row.management_fee_cents,
                "reserve_cents": row.reserve_cents,
                "distributable_cents": row.distributable_cents,
                "state": (
                    "refused"
                    if row.refusal is not None
                    else ("already distributed" if row.existing_id is not None else "would pay")
                ),
            }
            for row in rows
        ),
    )


REGISTER_COLUMNS = (
    "month",
    "invoices",
    "subtotal_cents",
    "tax_cents",
    "total_cents",
    "outstanding_cents",
)


def register_csv(rows: list[RegisterRow]) -> str:
    """The register as a sheet: a month a line, with the tax and what is still open."""
    return write_sheet(
        REGISTER_COLUMNS,
        (
            {
                "month": row.month,
                "invoices": row.invoices,
                "subtotal_cents": row.subtotal_cents,
                "tax_cents": row.tax_cents,
                "total_cents": row.total_cents,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


TURNOVER_COLUMNS = (
    "property_code",
    "units",
    "ended",
    "started",
    "turnover_bp",
    "gaps",
    "gap_days",
    "average_gap_days",
)


def turnover_csv(rows: list[TurnoverRow]) -> str:
    """Turnover per property as a sheet, with the empty days it cost."""
    return write_sheet(
        TURNOVER_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "units": row.units,
                "ended": row.ended,
                "started": row.started,
                "turnover_bp": row.turnover_bp,
                "gaps": row.gaps,
                "gap_days": row.gap_days,
                "average_gap_days": row.average_gap_days,
            }
            for row in rows
        ),
    )


CLOSE_CHECK_COLUMNS = ("check", "state", "detail")


def close_check_csv(rows: list[CloseCheckRow]) -> str:
    """What to look at before a month is closed, as a sheet someone can tick off."""
    return write_sheet(
        CLOSE_CHECK_COLUMNS,
        ({"check": row.check, "state": row.state, "detail": row.detail} for row in rows),
    )


CONTRACTED_INCOME_COLUMNS = ("month", "leases", "rent_cents", "charges_cents", "total_cents")


def contracted_income_csv(rows: list[ContractedMonth]) -> str:
    """What the roll is due each coming month, as a sheet a budget is set against."""
    return write_sheet(
        CONTRACTED_INCOME_COLUMNS,
        (
            {
                "month": row.month,
                "leases": row.leases,
                "rent_cents": row.rent_cents,
                "charges_cents": row.charges_cents,
                "total_cents": row.total_cents,
            }
            for row in rows
        ),
    )


def adjustment_register_csv(rows: list[AdjustmentRow]) -> str:
    """Every credit and write-off in the window as a sheet, with the reason each one gives."""
    return write_sheet(
        ADJUSTMENT_COLUMNS,
        (
            {
                "at": row.at,
                "kind": row.kind,
                "number": row.number,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "amount_cents": row.amount_cents,
                "reason": row.reason,
            }
            for row in rows
        ),
    )


CHARGE_REGISTER_COLUMNS = (
    "charge_code",
    "lease_code",
    "tenant",
    "property_code",
    "frequency",
    "amount_cents",
    "monthly_cents",
    "start_date",
    "end_date",
)


def charge_register_csv(rows: list[ChargeLine]) -> str:
    """The charges in force as a sheet, each on a monthly footing beside what it bills."""
    return write_sheet(
        CHARGE_REGISTER_COLUMNS,
        (
            {
                "charge_code": row.charge_code,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "frequency": row.frequency,
                "amount_cents": row.amount_cents,
                "monthly_cents": row.monthly_cents,
                "start_date": row.start_date.isoformat(),
                "end_date": "" if row.end_date is None else row.end_date.isoformat(),
            }
            for row in rows
        ),
    )


CHARGE_REGISTER_PROPERTY_COLUMNS = (
    "property_code",
    "charges",
    "leases",
    "open_ended",
    "monthly_cents",
)


def charge_register_property_csv(totals: list[PropertyTotal]) -> str:
    """The charges by property as a sheet, with the open-ended count beside the money."""
    return write_sheet(
        CHARGE_REGISTER_PROPERTY_COLUMNS,
        (
            {
                "property_code": total.property_code,
                "charges": total.charges,
                "leases": total.leases,
                "open_ended": total.open_ended,
                "monthly_cents": total.monthly_cents,
            }
            for total in totals
        ),
    )


__all__ = [
    "CASH_POSITION_COLUMNS",
    "CHARGE_REGISTER_COLUMNS",
    "CHARGE_REGISTER_PROPERTY_COLUMNS",
    "CLOSE_CHECK_COLUMNS",
    "CONTRACTED_INCOME_COLUMNS",
    "DISTRIBUTION_COLUMNS",
    "DISTRIBUTION_PREVIEW_COLUMNS",
    "INCOME_COLUMNS",
    "OWNER_STATEMENT_COLUMNS",
    "REGISTER_COLUMNS",
    "STATEMENT_LINE_COLUMNS",
    "TURNOVER_COLUMNS",
    "adjustment_register_csv",
    "adjustment_tenant_csv",
    "cash_position_csv",
    "charge_register_csv",
    "charge_register_property_csv",
    "close_check_csv",
    "contracted_income_csv",
    "contracted_income_year_csv",
    "distribution_preview_csv",
    "distributions_csv",
    "income_by_kind_csv",
    "income_csv",
    "owner_statement_csv",
    "register_csv",
    "statement_csv",
    "turnover_band_csv",
    "turnover_csv",
]


INCOME_KIND_COLUMNS = ("kind", "codes", "lines", "taxable_cents", "exempt_cents")


def income_by_kind_csv(rows: list[KindIncome]) -> str:
    """Income by kind of charge as a sheet, one line per kind."""
    return write_sheet(
        INCOME_KIND_COLUMNS,
        (
            {
                "kind": row.kind,
                "codes": row.codes,
                "lines": row.lines,
                "taxable_cents": row.taxable_cents,
                "exempt_cents": row.exempt_cents,
            }
            for row in rows
        ),
    )


ADJUSTMENT_TENANT_COLUMNS = ("tenant", "adjustments", "amount_cents")


def adjustment_tenant_csv(rows: list[TenantAdjustment]) -> str:
    """The adjustments per tenant as a sheet, the largest amount first."""
    return write_sheet(
        ADJUSTMENT_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "adjustments": row.adjustments,
                "amount_cents": row.amount_cents,
            }
            for row in rows
        ),
    )


TURNOVER_BAND_COLUMNS = ("band", "properties", "ended", "gap_days")


def turnover_band_csv(rows: list[TurnoverBand]) -> str:
    """The properties per turnover band as a sheet, the stillest first."""
    return write_sheet(
        TURNOVER_BAND_COLUMNS,
        (
            {
                "band": row.band,
                "properties": row.properties,
                "ended": row.ended,
                "gap_days": row.gap_days,
            }
            for row in rows
        ),
    )


CONTRACTED_YEAR_COLUMNS = ("year", "months", "leases", "rent_cents", "charges_cents")


def contracted_income_year_csv(rows: list[ContractedYear]) -> str:
    """The contracted income per year as a sheet, the nearest year first."""
    return write_sheet(
        CONTRACTED_YEAR_COLUMNS,
        (
            {
                "year": row.year,
                "months": row.months,
                "leases": row.leases,
                "rent_cents": row.rent_cents,
                "charges_cents": row.charges_cents,
            }
            for row in rows
        ),
    )
