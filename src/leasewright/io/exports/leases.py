"""Spreadsheet exports: leases.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from leasewright.io.exports._shared import _record
from leasewright.io.exports.portfolio import MONTH_COLUMNS, PENDING_COLUMNS
from leasewright.io.sheet import write_sheet
from leasewright.models.lease import Escalation, Guarantor, Lease, LeaseCharge
from leasewright.models.options import OptionRecord
from leasewright.service.late_fees import LateFeeRow
from leasewright.service.lease_backlog import BacklogHorizon, LeaseBacklogRow
from leasewright.service.notices import NoticeRow
from leasewright.service.provision import LeaseProvisionRow
from leasewright.service.renewal_forecast import PropertyForecast, SuccessorForecast
from leasewright.service.renewal_gaps import RenewalGapRow, RenewalGapTotal
from leasewright.service.renewal_months import (
    MonthRenewalRow,
    OutcomeRenewals,
    PropertyMonthRenewals,
)
from leasewright.service.renewal_pipeline import (
    DueOptionRow,
    PendingRenewalMonth,
    PendingRenewalRow,
    PendingRenewalTotal,
    PipelineRow,
    StagePipeline,
)
from leasewright.service.reports import (
    ForecastMonth,
    ForecastRow,
)

OPTION_DUE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "kind",
    "decide_by",
    "days_left",
)


def option_due_csv(rows: list[DueOptionRow]) -> str:
    """Open options whose notice deadline is close, for whoever has to decide."""
    return write_sheet(
        OPTION_DUE_COLUMNS,
        (_record(row, dates=("decide_by",)) for row in rows),
    )


RENEWAL_GAP_COLUMNS = (
    "lease_code",
    "successor_code",
    "tenant",
    "property_code",
    "missing_charges",
    "missing_escalations",
    "missing_abatements",
)


def renewal_gaps_csv(rows: list[RenewalGapRow]) -> str:
    """What each successor did not inherit, as a sheet, so the gap is a decision."""
    return write_sheet(RENEWAL_GAP_COLUMNS, (_renewal_gap_record(row) for row in rows))


RENEWAL_GAP_TOTAL_COLUMNS = (
    "property_code",
    "renewals",
    "missing_charges",
    "missing_escalations",
    "missing_abatements",
)


def renewal_gaps_by_property_csv(rows: list[RenewalGapTotal]) -> str:
    """The gaps per property as a sheet, one line per property instead of per renewal."""
    return write_sheet(RENEWAL_GAP_TOTAL_COLUMNS, (_record(row) for row in rows))


def _renewal_gap_record(row: RenewalGapRow) -> dict[str, object]:
    """A renewal gap as a sheet record, with the missing charge codes joined into one cell."""
    record = _record(row)
    record["missing_charges"] = " ".join(row.missing_charges)
    return record


FORECAST_COLUMNS = (
    "effective_date",
    "lease_code",
    "tenant",
    "kind",
    "current_rent_cents",
    "new_rent_cents",
    "change_cents",
)


def forecast_csv(rows: list[ForecastRow]) -> str:
    """Rent changes due, as a sheet: when, whose, and by how much."""
    return write_sheet(
        FORECAST_COLUMNS,
        (_record(row, dates=("effective_date",)) for row in rows),
    )


PIPELINE_COLUMNS = ("stage", "lease_code", "tenant", "property_code", "when", "days", "detail")


def renewal_pipeline_csv(rows: list[PipelineRow]) -> str:
    """Every renewal in flight as a sheet: the stage, the lease, and the date that matters."""
    return write_sheet(
        PIPELINE_COLUMNS,
        (_record(row, dates=("when",)) for row in rows),
    )


def renewals_pending_csv(rows: list[PendingRenewalRow]) -> str:
    """Renewals exercised with no running successor yet, as a sheet."""
    return write_sheet(
        PENDING_COLUMNS,
        (
            _record(
                row,
                dates=("exercised_on", "current_end", "successor_start"),
                empty=("successor_code", "successor_status"),
            )
            for row in rows
        ),
    )


def renewals_month_csv(rows: list[MonthRenewalRow]) -> str:
    """One month of renewals as a sheet: what landed, and what lapsed by default."""
    return write_sheet(
        MONTH_COLUMNS,
        (_record(row, dates=("when",)) for row in rows),
    )


RENEWAL_FORECAST_COLUMNS = (
    "lease_code",
    "successor_code",
    "tenant",
    "property_code",
    "months",
    "total_cents",
    "clashes",
)


def renewal_forecast_csv(rows: list[SuccessorForecast]) -> str:
    """What each waiting successor will bill, one row per successor."""
    return write_sheet(RENEWAL_FORECAST_COLUMNS, (_forecast_record(row) for row in rows))


def _forecast_record(row: SuccessorForecast) -> dict[str, object]:
    """A successor's forecast as a sheet record: how many months, the total, and any clash."""
    return {
        "lease_code": row.lease_code,
        "successor_code": row.successor_code,
        "tenant": row.tenant,
        "property_code": row.property_code,
        "months": len(row.months),
        "total_cents": row.total_cents,
        "clashes": " ".join(row.clashes),
    }


LATE_FEE_COLUMNS = (
    "invoice_number",
    "lease_code",
    "tenant",
    "property_code",
    "due_date",
    "days_late",
    "months_charged",
    "outstanding_cents",
    "fee_cents",
)


def late_fees_csv(rows: list[LateFeeRow]) -> str:
    """Interest owed per invoice as a sheet, with the months it was charged for."""
    return write_sheet(
        LATE_FEE_COLUMNS,
        (_record(row, dates=("due_date",)) for row in rows),
    )


LEASE_COLUMNS = ("code", "status", "start_date", "end_date", "base_rent_cents", "notice_days")


def leases_csv(rows: list[Lease]) -> str:
    """The lease list as a sheet, with the term and the rent each one carries."""
    return write_sheet(
        LEASE_COLUMNS,
        (
            {
                "code": row.code,
                "status": row.status.value,
                "start_date": row.start_date.isoformat(),
                "end_date": "" if row.end_date is None else row.end_date.isoformat(),
                "base_rent_cents": row.base_rent_cents,
                "notice_days": row.notice_days,
            }
            for row in rows
        ),
    )


LEASE_CHARGE_COLUMNS = ("charge_code", "amount_cents", "frequency", "start_date", "end_date")


def lease_charges_csv(rows: list[LeaseCharge], codes: dict[int, str]) -> str:
    """A lease's recurring charges as a sheet, in the codes a person typed."""
    return write_sheet(
        LEASE_CHARGE_COLUMNS,
        (
            {
                "charge_code": codes.get(row.charge_code_id, str(row.charge_code_id)),
                "amount_cents": row.amount_cents,
                "frequency": row.frequency.value,
                "start_date": row.start_date.isoformat(),
                "end_date": "" if row.end_date is None else row.end_date.isoformat(),
            }
            for row in rows
        ),
    )


ESCALATION_COLUMNS = ("effective_date", "kind", "percent_bp", "amount_cents", "floor_bp", "cap_bp")


def escalations_csv(rows: list[Escalation]) -> str:
    """A lease's escalation steps as a sheet, which is the rent schedule someone signed."""
    return write_sheet(
        ESCALATION_COLUMNS,
        (
            {
                "effective_date": row.effective_date.isoformat(),
                "kind": row.kind.value,
                "percent_bp": "" if row.percent_bp is None else row.percent_bp,
                "amount_cents": "" if row.amount_cents is None else row.amount_cents,
                "floor_bp": "" if row.floor_bp is None else row.floor_bp,
                "cap_bp": "" if row.cap_bp is None else row.cap_bp,
            }
            for row in rows
        ),
    )


GUARANTOR_COLUMNS = ("guarantor", "cap_cents", "expires")


def guarantors_csv(rows: list[Guarantor], names: dict[int, str]) -> str:
    """Who stands behind a lease, and for how much, as a sheet a credit file can hold."""
    return write_sheet(
        GUARANTOR_COLUMNS,
        (
            {
                "guarantor": names.get(row.party_id, str(row.party_id)),
                "cap_cents": "" if row.cap_cents is None else row.cap_cents,
                "expires": "" if row.expires_on is None else row.expires_on.isoformat(),
            }
            for row in rows
        ),
    )


OPTION_COLUMNS = ("id", "kind", "window_start", "window_end", "decide_by", "state_today")


def options_csv(rows: list[OptionRecord], today: date) -> str:
    """A lease's options as a sheet, with the day each one has to be decided by."""
    return write_sheet(
        OPTION_COLUMNS,
        (
            {
                "id": row.id,
                "kind": row.kind.value,
                "window_start": row.window_start.isoformat(),
                "window_end": row.window_end.isoformat(),
                "decide_by": row.as_option().notice_deadline.isoformat(),
                "state_today": row.as_option().state_on(today).value,
            }
            for row in rows
        ),
    )


DUNNING_STEP_COLUMNS = ("level", "days_past_due", "label")


def dunning_steps_csv(steps: Sequence[Any]) -> str:
    """The collection ladder as a sheet, which is what a manager signs off on."""
    return write_sheet(
        DUNNING_STEP_COLUMNS,
        (
            {
                "level": step.level,
                "days_past_due": step.days_past_due,
                "label": step.label,
            }
            for step in steps
        ),
    )


NOTICE_COLUMNS = (
    "notice_by",
    "days_left",
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "ends_on",
    "notice_days",
)


def notices_csv(rows: list[NoticeRow]) -> str:
    """The notice worklist as a sheet, one line per lease and the day its decision is due."""
    return write_sheet(
        NOTICE_COLUMNS,
        (
            {
                "notice_by": row.notice_by.isoformat(),
                "days_left": row.days_left,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "unit_code": row.unit_code,
                "ends_on": row.ends_on.isoformat(),
                "notice_days": row.notice_days,
            }
            for row in rows
        ),
    )


LEASE_BACKLOG_COLUMNS = (
    "lease_code",
    "property_code",
    "ends_on",
    "months_left",
    "rent_cents",
    "backlog_cents",
)


def lease_backlog_csv(rows: list[LeaseBacklogRow]) -> str:
    """The rent each lease still promises as a sheet, with the months it has left."""
    return write_sheet(
        LEASE_BACKLOG_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "property_code": row.property_code,
                "ends_on": "" if row.ends_on is None else row.ends_on.isoformat(),
                "months_left": row.months_left,
                "rent_cents": row.rent_cents,
                "backlog_cents": row.backlog_cents,
            }
            for row in rows
        ),
    )


LEASE_PROVISION_COLUMNS = (
    "lease_code",
    "tenant",
    "outstanding_cents",
    "worst_bucket",
    "provision_cents",
)


def lease_provision_csv(rows: list[LeaseProvisionRow]) -> str:
    """The provision per lease as a sheet, which is the line a tenant ledger carries."""
    return write_sheet(
        LEASE_PROVISION_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "outstanding_cents": row.outstanding_cents,
                "worst_bucket": row.worst_bucket,
                "provision_cents": row.provision_cents,
            }
            for row in rows
        ),
    )


__all__ = [
    "DUNNING_STEP_COLUMNS",
    "ESCALATION_COLUMNS",
    "FORECAST_COLUMNS",
    "GUARANTOR_COLUMNS",
    "LATE_FEE_COLUMNS",
    "LEASE_BACKLOG_COLUMNS",
    "LEASE_CHARGE_COLUMNS",
    "LEASE_COLUMNS",
    "LEASE_PROVISION_COLUMNS",
    "NOTICE_COLUMNS",
    "OPTION_COLUMNS",
    "OPTION_DUE_COLUMNS",
    "PIPELINE_COLUMNS",
    "RENEWAL_FORECAST_COLUMNS",
    "RENEWAL_GAP_COLUMNS",
    "dunning_steps_csv",
    "escalations_csv",
    "forecast_csv",
    "guarantors_csv",
    "late_fees_csv",
    "lease_backlog_csv",
    "lease_backlog_horizon_csv",
    "lease_charges_csv",
    "lease_provision_csv",
    "leases_csv",
    "notices_csv",
    "option_due_csv",
    "options_csv",
    "renewal_forecast_by_property_csv",
    "renewal_forecast_csv",
    "renewal_gaps_by_property_csv",
    "renewal_gaps_csv",
    "renewal_pipeline_csv",
    "renewals_month_by_outcome_csv",
    "renewals_month_by_property_csv",
    "renewals_month_csv",
    "renewals_pending_by_month_csv",
    "renewals_pending_by_property_csv",
    "renewals_pending_csv",
    "renewals_stage_csv",
    "rent_changes_by_month_csv",
]


PENDING_TOTAL_COLUMNS = ("property_code", "renewals", "late", "no_successor")


def renewals_pending_by_property_csv(rows: list[PendingRenewalTotal]) -> str:
    """The pending renewals per property as a sheet, one line per property."""
    return write_sheet(
        PENDING_TOTAL_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "renewals": row.renewals,
                "late": row.late,
                "no_successor": row.no_successor,
            }
            for row in rows
        ),
    )


MONTH_PROPERTY_COLUMNS = ("property_code", "renewals", "exercised", "lapsed")


def renewals_month_by_property_csv(rows: list[PropertyMonthRenewals]) -> str:
    """One month of renewals per property as a sheet, one line per property."""
    return write_sheet(
        MONTH_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "renewals": row.renewals,
                "exercised": row.exercised,
                "lapsed": row.lapsed,
            }
            for row in rows
        ),
    )


FORECAST_PROPERTY_COLUMNS = ("property_code", "successors", "billing_cents", "clashing")


def renewal_forecast_by_property_csv(rows: list[PropertyForecast]) -> str:
    """The waiting successors per property as a sheet, one line per property."""
    return write_sheet(
        FORECAST_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "successors": row.successors,
                "billing_cents": row.billing_cents,
                "clashing": row.clashing,
            }
            for row in rows
        ),
    )


PENDING_MONTH_COLUMNS = ("month", "renewals", "late", "no_successor")


def renewals_pending_by_month_csv(rows: list[PendingRenewalMonth]) -> str:
    """The pending renewals per month they were due to start as a sheet, earliest first."""
    return write_sheet(
        PENDING_MONTH_COLUMNS,
        (
            {
                "month": row.month,
                "renewals": row.renewals,
                "late": row.late,
                "no_successor": row.no_successor,
            }
            for row in rows
        ),
    )


FORECAST_MONTH_COLUMNS = ("month", "changes", "added_cents")


def rent_changes_by_month_csv(rows: list[ForecastMonth]) -> str:
    """The rent changes per month as a sheet, earliest month first."""
    return write_sheet(
        FORECAST_MONTH_COLUMNS,
        (
            {"month": row.month, "changes": row.changes, "added_cents": row.added_cents}
            for row in rows
        ),
    )


MONTH_OUTCOME_COLUMNS = ("outcome", "renewals")


def renewals_month_by_outcome_csv(rows: list[OutcomeRenewals]) -> str:
    """One month of renewals per outcome as a sheet, one line per outcome."""
    return write_sheet(
        MONTH_OUTCOME_COLUMNS,
        ({"outcome": row.outcome, "renewals": row.renewals} for row in rows),
    )


STAGE_PIPELINE_COLUMNS = ("stage", "renewals", "soonest_days")


def renewals_stage_csv(rows: list[StagePipeline]) -> str:
    """The renewals per stage as a sheet, the nearest deadline first."""
    return write_sheet(
        STAGE_PIPELINE_COLUMNS,
        (
            {"stage": row.stage, "renewals": row.renewals, "soonest_days": row.soonest_days}
            for row in rows
        ),
    )


BACKLOG_HORIZON_COLUMNS = ("horizon", "leases", "monthly_rent_cents", "backlog_cents")


def lease_backlog_horizon_csv(rows: list[BacklogHorizon]) -> str:
    """The contracted rent per horizon as a sheet, the soonest running out first."""
    return write_sheet(
        BACKLOG_HORIZON_COLUMNS,
        (
            {
                "horizon": row.horizon,
                "leases": row.leases,
                "monthly_rent_cents": row.monthly_rent_cents,
                "backlog_cents": row.backlog_cents,
            }
            for row in rows
        ),
    )
