"""Spreadsheet exports: what covers a lease and what it is short of.

A deposit against a runway, a guarantee against arrears, a concession against the rent it sits on:
these read one record against a measure of time or money, so they share a file.
"""

from __future__ import annotations

from leasewright.io.exports.sheet_rows import sheet_export
from leasewright.service.cam_burden import BurdenRow
from leasewright.service.charge_idle import IdleCodeRow
from leasewright.service.charge_unposted import UnpostedChargeRow
from leasewright.service.deposit_after_end import AfterEndRow
from leasewright.service.deposit_hold_gap import DepositHoldRow
from leasewright.service.deposit_runway import Runway
from leasewright.service.deposit_shortfall import ShortfallRow
from leasewright.service.escalation_gap import GapRow as EscalationGapRow
from leasewright.service.guarantee_cover import CoverRow
from leasewright.service.insurance_gap import GapRow
from leasewright.service.invoice_balance import InvoiceBalanceRow
from leasewright.service.notice_compliance import ComplianceRow
from leasewright.service.renewal_capture import CaptureRow
from leasewright.service.rent_drift import RentDriftRow
from leasewright.service.rent_free_value import FreeValueRow
from leasewright.service.rent_vs_market import RentMarketRow
from leasewright.service.tenant_value import ValueRow
from leasewright.service.write_off_recovery import RecoveryRow

__all__ = [
    "cam_burden_csv",
    "charge_idle_csv",
    "charge_unposted_csv",
    "deposit_after_end_csv",
    "deposit_hold_gap_csv",
    "deposit_runway_csv",
    "deposit_shortfall_csv",
    "escalation_gap_csv",
    "guarantee_cover_csv",
    "insurance_gap_csv",
    "invoice_balance_csv",
    "notice_compliance_csv",
    "renewal_capture_csv",
    "rent_drift_csv",
    "rent_free_value_csv",
    "rent_vs_market_csv",
    "tenant_value_csv",
    "write_off_recovery_csv",
]


RENEWAL_CAPTURE_COLUMNS = (
    "property_code",
    "expiring_leases",
    "expiring_cents",
    "renewed_leases",
    "renewed_cents",
)


def renewal_capture_csv(rows: list[CaptureRow]) -> str:
    """The renewals against the rent that ended as a sheet, the worst capture first."""
    return sheet_export(RENEWAL_CAPTURE_COLUMNS, rows)


WRITE_OFF_RECOVERY_COLUMNS = ("period", "written_off_cents", "recovered_cents")


def write_off_recovery_csv(rows: list[RecoveryRow]) -> str:
    """The write-offs and what came back as a sheet, the oldest month first."""
    return sheet_export(WRITE_OFF_RECOVERY_COLUMNS, rows)


DEPOSIT_RUNWAY_COLUMNS = ("held_cents", "rent_cents", "leases", "deposits_held")


def deposit_runway_csv(rows: list[Runway]) -> str:
    """The deposits against the rent they secure as a sheet."""
    return sheet_export(DEPOSIT_RUNWAY_COLUMNS, rows)


CAM_BURDEN_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "area_milli_sqm",
    "fiscal_year",
    "pool_name",
    "amount_cents",
    "share_bp",
)


def cam_burden_csv(rows: list[BurdenRow]) -> str:
    """The shared cost per lease as a sheet, the heaviest per square metre first."""
    ordered = sorted(rows, key=lambda row: (-row.per_sqm_cents, row.lease_code))
    return sheet_export(CAM_BURDEN_COLUMNS, ordered)


INSURANCE_GAP_COLUMNS = ("lease_code", "tenant", "property_code", "unit_code", "rent_cents")


def insurance_gap_csv(rows: list[GapRow]) -> str:
    """The leases running without insurance as a sheet, the largest rent first."""
    return sheet_export(INSURANCE_GAP_COLUMNS, rows)


NOTICE_COMPLIANCE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "kind",
    "decide_by",
    "decided_on",
    "rent_cents",
)


def notice_compliance_csv(rows: list[ComplianceRow]) -> str:
    """The decided options against their deadlines as a sheet, the latest first."""
    return sheet_export(
        NOTICE_COMPLIANCE_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "kind": row.kind,
            "decide_by": row.decide_by.isoformat(),
            "decided_on": row.decided_on.isoformat(),
            "rent_cents": row.rent_cents,
        },
    )


ESCALATION_GAP_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "rent_cents",
    "ends_on",
)


def escalation_gap_csv(rows: list[EscalationGapRow]) -> str:
    """The leases with no step ahead as a sheet, the largest rent first."""
    return sheet_export(
        ESCALATION_GAP_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "unit_code": row.unit_code,
            "rent_cents": row.rent_cents,
            "ends_on": "" if row.ends_on is None else row.ends_on.isoformat(),
        },
    )


RENT_FREE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "start_date",
    "end_date",
    "percent_bp",
    "rent_cents",
)


def rent_free_value_csv(rows: list[FreeValueRow]) -> str:
    """The abatement windows as a sheet, the largest concession first."""
    return sheet_export(
        RENT_FREE_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "start_date": row.start_date.isoformat(),
            "end_date": row.end_date.isoformat(),
            "percent_bp": row.percent_bp,
            "rent_cents": row.rent_cents,
        },
    )


TENANT_VALUE_COLUMNS = (
    "tenant",
    "property_code",
    "invoices",
    "billed_cents",
    "outstanding_cents",
    "first_period",
    "last_period",
)


def tenant_value_csv(rows: list[ValueRow]) -> str:
    """The billing history per tenant as a sheet, the largest first."""
    return sheet_export(
        TENANT_VALUE_COLUMNS,
        rows,
        values=lambda row: {
            "tenant": row.tenant,
            "property_code": row.property_code,
            "invoices": row.invoices,
            "billed_cents": row.billed_cents,
            "outstanding_cents": row.outstanding_cents,
            "first_period": row.first_period.isoformat(),
            "last_period": row.last_period.isoformat(),
        },
    )


GUARANTEE_COVER_COLUMNS = ("property_code", "guarantees", "uncapped", "capped_cents", "rent_cents")


def guarantee_cover_csv(rows: list[CoverRow]) -> str:
    """The guarantee cover per property as a sheet, the thinnest first."""
    return sheet_export(GUARANTEE_COVER_COLUMNS, rows)


DEPOSIT_SHORTFALL_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "agreed_cents",
    "held_cents",
    "rent_cents",
)


def deposit_shortfall_csv(rows: list[ShortfallRow]) -> str:
    """The deposit shortfall per lease as a sheet, the deepest first."""
    return sheet_export(DEPOSIT_SHORTFALL_COLUMNS, rows)


IDLE_CODE_COLUMNS = ("code", "name", "kind", "live_charges", "lines", "is_idle")


def charge_idle_csv(rows: list[IdleCodeRow]) -> str:
    """Every configured code with what it billed, the idle ones first."""
    return sheet_export(
        IDLE_CODE_COLUMNS,
        rows,
        values=lambda row: {
            "code": row.code,
            "name": row.name,
            "kind": row.kind,
            "live_charges": row.live_charges,
            "lines": row.lines,
            "is_idle": "yes" if row.is_idle else "",
        },
    )


UNPOSTED_COLUMNS = (
    "lease_code",
    "property_code",
    "charge_code",
    "frequency",
    "amount_cents",
    "lines_in_window",
)


def charge_unposted_csv(rows: list[UnpostedChargeRow]) -> str:
    """Every live charge with what the window billed, the unposted ones first."""
    return sheet_export(UNPOSTED_COLUMNS, rows)


DEPOSIT_GAP_COLUMNS = (
    "lease_code",
    "property_code",
    "tenant",
    "stated_cents",
    "held_cents",
    "gap_cents",
)


def deposit_hold_gap_csv(rows: list[DepositHoldRow]) -> str:
    """Every lease's promised deposit against the held one, the widest gap first."""
    return sheet_export(DEPOSIT_GAP_COLUMNS, rows)


RENT_DRIFT_COLUMNS = (
    "lease_code",
    "property_code",
    "tenant",
    "stated_cents",
    "billed_cents",
    "drift_cents",
)


def rent_drift_csv(rows: list[RentDriftRow]) -> str:
    """Every running lease's stated rent against what its charges bill."""
    return sheet_export(RENT_DRIFT_COLUMNS, rows)


INVOICE_BALANCE_COLUMNS = (
    "number",
    "lease_code",
    "period_start",
    "period_end",
    "lines_cents",
    "subtotal_cents",
    "tax_cents",
    "total_cents",
)


def invoice_balance_csv(rows: list[InvoiceBalanceRow]) -> str:
    """Every bill with what its lines add to and what its header states."""
    return sheet_export(
        INVOICE_BALANCE_COLUMNS,
        rows,
        values=lambda row: {
            "number": row.number,
            "lease_code": row.lease_code,
            "period_start": row.period_start.isoformat(),
            "period_end": row.period_end.isoformat(),
            "lines_cents": row.lines_cents,
            "subtotal_cents": row.subtotal_cents,
            "tax_cents": row.tax_cents,
            "total_cents": row.total_cents,
        },
    )


RENT_MARKET_COLUMNS = (
    "lease_code",
    "property_code",
    "unit_code",
    "rent_cents",
    "market_cents",
    "gap_cents",
    "gap_bp",
)


def rent_vs_market_csv(rows: list[RentMarketRow]) -> str:
    """Every running lease against the market rent on its unit, the widest gap first."""
    return sheet_export(RENT_MARKET_COLUMNS, rows)


AFTER_END_COLUMNS = (
    "lease_code",
    "property_code",
    "terminated_on",
    "kind",
    "occurred_on",
    "amount_cents",
)


def deposit_after_end_csv(rows: list[AfterEndRow]) -> str:
    """Every deposit movement that landed after its lease ended."""
    return sheet_export(AFTER_END_COLUMNS, rows)
