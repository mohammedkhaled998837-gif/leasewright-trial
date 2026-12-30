"""Spreadsheet exports: audit.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

import json

from leasewright.audit import AuditEntry
from leasewright.io.exports._shared import _record
from leasewright.io.exports.portfolio import EXPOSURE_TOTAL_COLUMNS
from leasewright.io.sheet import write_sheet
from leasewright.service.audit_trail import TrailEntry
from leasewright.service.cam_recovery import CamRecoveryRow, RecoveryBand, StatusRecovery
from leasewright.service.data_audit import Finding
from leasewright.service.escalation_calendar import StepFinding, StepFindingCode, StepFindingTotal
from leasewright.service.exposure import CoverGroup, ExposureBand, ExposureTotal
from leasewright.service.guarantee_expiry import (
    GuaranteeBand,
    GuaranteeExpiryRow,
    GuaranteeExpiryTotal,
    MonthGuarantee,
    TenantGuarantee,
)

AUDIT_COLUMNS = ("occurred_at", "actor", "action", "entity", "entity_id", "details")


def audit_csv(rows: list[AuditEntry]) -> str:
    """One record's history as a sheet: who changed what, when, and with which details."""
    return write_sheet(AUDIT_COLUMNS, (_audit_record(row) for row in rows))


def _audit_record(row: AuditEntry) -> dict[str, object]:
    """An audit entry as a sheet record, with its details kept whole as JSON."""
    record = _record(row)
    record["details"] = json.dumps(dict(row.details), sort_keys=True)
    return record


ADJUSTMENT_COLUMNS = ("at", "kind", "number", "lease_code", "tenant", "amount_cents", "reason")


DATA_AUDIT_COLUMNS = ("code", "severity", "lease_code", "tenant", "property_code", "detail")


def data_audit_csv(rows: list[Finding]) -> str:
    """The findings as a sheet, so the fixes can be handed round and ticked off."""
    return write_sheet(
        DATA_AUDIT_COLUMNS,
        (
            {
                "code": row.code,
                "severity": row.severity,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "detail": row.detail,
            }
            for row in rows
        ),
    )


STEP_AUDIT_COLUMNS = ("code", "severity", "lease_code", "tenant", "property_code", "detail")
STEP_AUDIT_TOTAL_COLUMNS = ("property_code", "findings", "high")


def step_audit_csv(rows: list[StepFinding]) -> str:
    """The step findings as a sheet, so each fix can be handed to the person who owns the lease."""
    return write_sheet(
        STEP_AUDIT_COLUMNS,
        (
            {
                "code": row.code,
                "severity": row.severity,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "detail": row.detail,
            }
            for row in rows
        ),
    )


AUDIT_TRAIL_COLUMNS = ("occurred_at", "actor", "action", "entity", "entity_id", "details")


def audit_trail_csv(rows: list[TrailEntry]) -> str:
    """The window's changes as a sheet, which is the evidence an auditor files."""
    return write_sheet(
        AUDIT_TRAIL_COLUMNS,
        (
            {
                "occurred_at": row.occurred_at,
                "actor": row.actor,
                "action": row.action,
                "entity": row.entity,
                "entity_id": row.entity_id,
                "details": row.details,
            }
            for row in rows
        ),
    )


def guarantee_expiry_csv(rows: list[GuaranteeExpiryRow]) -> str:
    """The lapsing guarantees as a sheet, with the arrears each one was covering."""
    return write_sheet(
        GUARANTEE_EXPIRY_COLUMNS,
        (
            {
                "expires_on": row.expires_on.isoformat(),
                "days_left": row.days_left,
                "guarantor": row.guarantor,
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "cap_cents": "" if row.cap_cents is None else row.cap_cents,
                "lease_ends_on": "" if row.lease_ends_on is None else row.lease_ends_on.isoformat(),
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


GUARANTEE_EXPIRY_TOTAL_COLUMNS = ("property_code", "guarantees", "uncapped", "outstanding_cents")


GUARANTEE_EXPIRY_COLUMNS = (
    "expires_on",
    "days_left",
    "guarantor",
    "lease_code",
    "tenant",
    "property_code",
    "cap_cents",
    "lease_ends_on",
    "outstanding_cents",
)


def cam_recovery_csv(rows: list[CamRecoveryRow]) -> str:
    """Each pool from cost to cash as a sheet, with the three ratios between them."""
    return write_sheet(
        CAM_RECOVERY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "fiscal_year": row.fiscal_year,
                "name": row.name,
                "status": row.status,
                "total_cents": row.total_cents,
                "allocated_cents": row.allocated_cents,
                "billed_cents": row.billed_cents,
                "collected_cents": row.collected_cents,
                "allocation_bp": row.allocation_bp,
                "billing_bp": row.billing_bp,
                "collection_bp": row.collection_bp,
            }
            for row in rows
        ),
    )


def exposure_totals_csv(totals: list[ExposureTotal]) -> str:
    """The exposure per property as a sheet, which is the line a report quotes."""
    return write_sheet(
        EXPOSURE_TOTAL_COLUMNS,
        (
            {
                "property_code": total.property_code,
                "tenants": total.tenants,
                "outstanding_cents": total.outstanding_cents,
                "uncovered_cents": total.uncovered_cents,
            }
            for total in totals
        ),
    )


CAM_RECOVERY_COLUMNS = (
    "property_code",
    "fiscal_year",
    "name",
    "status",
    "total_cents",
    "allocated_cents",
    "billed_cents",
    "collected_cents",
    "allocation_bp",
    "billing_bp",
    "collection_bp",
)

RENT_GAP_TOTAL_COLUMNS = (
    "property_code",
    "leases",
    "rent_cents",
    "market_rent_cents",
    "gap_cents",
    "under_market",
)

__all__ = [
    "ADJUSTMENT_COLUMNS",
    "AUDIT_COLUMNS",
    "AUDIT_TRAIL_COLUMNS",
    "CAM_RECOVERY_COLUMNS",
    "DATA_AUDIT_COLUMNS",
    "GUARANTEE_EXPIRY_COLUMNS",
    "RENT_GAP_TOTAL_COLUMNS",
    "STEP_AUDIT_COLUMNS",
    "audit_csv",
    "audit_trail_csv",
    "cam_recovery_band_csv",
    "cam_recovery_by_status_csv",
    "cam_recovery_csv",
    "data_audit_csv",
    "exposure_by_band_csv",
    "exposure_cover_csv",
    "exposure_totals_csv",
    "guarantee_expiry_by_band_csv",
    "guarantee_expiry_by_property_csv",
    "guarantee_expiry_csv",
    "guarantee_expiry_month_csv",
    "guarantee_expiry_tenant_csv",
    "step_audit_by_code_csv",
    "step_audit_by_property_csv",
    "step_audit_csv",
]


def step_audit_by_property_csv(rows: list[StepFindingTotal]) -> str:
    """The step findings per property as a sheet, one line per property instead of per finding."""
    return write_sheet(STEP_AUDIT_TOTAL_COLUMNS, (_record(row) for row in rows))


def guarantee_expiry_by_property_csv(rows: list[GuaranteeExpiryTotal]) -> str:
    """The lapsing guarantees per property as a sheet, one line per property."""
    return write_sheet(GUARANTEE_EXPIRY_TOTAL_COLUMNS, (_record(row) for row in rows))


STEP_AUDIT_CODE_COLUMNS = ("code", "findings", "high")


def step_audit_by_code_csv(rows: list[StepFindingCode]) -> str:
    """The step findings per kind as a sheet, worst first, so the fixes can be ordered."""
    return write_sheet(
        STEP_AUDIT_CODE_COLUMNS,
        ({"code": row.code, "findings": row.findings, "high": row.high} for row in rows),
    )


STATUS_RECOVERY_COLUMNS = ("status", "pools", "total_cents", "allocated_cents", "collected_cents")


def cam_recovery_by_status_csv(rows: list[StatusRecovery]) -> str:
    """The pools per status as a sheet, so the open ones are separated from the closed."""
    return write_sheet(
        STATUS_RECOVERY_COLUMNS,
        (
            {
                "status": row.status,
                "pools": row.pools,
                "total_cents": row.total_cents,
                "allocated_cents": row.allocated_cents,
                "collected_cents": row.collected_cents,
            }
            for row in rows
        ),
    )


GUARANTEE_BAND_COLUMNS = ("band", "guarantees", "uncapped", "outstanding_cents")


def guarantee_expiry_by_band_csv(rows: list[GuaranteeBand]) -> str:
    """The lapsing guarantees per band of days left as a sheet, nearest band first."""
    return write_sheet(
        GUARANTEE_BAND_COLUMNS,
        (
            {
                "band": row.band,
                "guarantees": row.guarantees,
                "uncapped": row.uncapped,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


EXPOSURE_BAND_COLUMNS = ("band", "tenants", "uncovered_cents")


def exposure_by_band_csv(rows: list[ExposureBand]) -> str:
    """The exposure per band of uncovered money as a sheet, the covered tenants first."""
    return write_sheet(
        EXPOSURE_BAND_COLUMNS,
        (
            {"band": row.band, "tenants": row.tenants, "uncovered_cents": row.uncovered_cents}
            for row in rows
        ),
    )


CAM_RECOVERY_BAND_COLUMNS = ("band", "pools", "unallocated_cents")


def cam_recovery_band_csv(rows: list[RecoveryBand]) -> str:
    """The CAM pools per band of unallocated cost as a sheet, the allocated ones first."""
    return write_sheet(
        CAM_RECOVERY_BAND_COLUMNS,
        (
            {"band": row.band, "pools": row.pools, "unallocated_cents": row.unallocated_cents}
            for row in rows
        ),
    )


EXPOSURE_COVER_COLUMNS = ("cover", "tenants", "outstanding_cents", "uncovered_cents")


def exposure_cover_csv(rows: list[CoverGroup]) -> str:
    """The exposure per kind of cover as a sheet, the tenants with no cover first."""
    return write_sheet(
        EXPOSURE_COVER_COLUMNS,
        (
            {
                "cover": row.cover,
                "tenants": row.tenants,
                "outstanding_cents": row.outstanding_cents,
                "uncovered_cents": row.uncovered_cents,
            }
            for row in rows
        ),
    )


GUARANTEE_TENANT_COLUMNS = ("tenant", "guarantees", "uncapped", "outstanding_cents")


def guarantee_expiry_tenant_csv(rows: list[TenantGuarantee]) -> str:
    """The lapses per tenant as a sheet, the most owed behind them first."""
    return write_sheet(
        GUARANTEE_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "guarantees": row.guarantees,
                "uncapped": row.uncapped,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )


GUARANTEE_MONTH_COLUMNS = ("period", "guarantees", "uncapped", "outstanding_cents")


def guarantee_expiry_month_csv(rows: list[MonthGuarantee]) -> str:
    """The lapses per month as a sheet, the soonest month first."""
    return write_sheet(
        GUARANTEE_MONTH_COLUMNS,
        (
            {
                "period": row.period,
                "guarantees": row.guarantees,
                "uncapped": row.uncapped,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ),
    )
