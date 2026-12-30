"""Spreadsheet exports: how the portfolio is collecting, and what it is owed.

A collection rate, a provision, a coverage figure and a scorecard all read the same invoices
from a different angle, so they share a file and leave the audit trail to its own.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.service.collection_days import CollectionDaysRow, SpeedBand
from leasewright.service.coverage import CoverageRow, CoverageTotal, CoverBand, TenantCover
from leasewright.service.payment_behaviour import PaymentBehaviourRow
from leasewright.service.provision import ProvisionBand, ProvisionReport, RateProvision
from leasewright.service.scorecard import (
    ConcernsGroup,
    PropertyScorecard,
    ScorecardRow,
    StateScorecard,
)

__all__ = [
    "COLLECTION_DAYS_COLUMNS",
    "COVERAGE_COLUMNS",
    "COVERAGE_TOTAL_COLUMNS",
    "PAYMENT_BEHAVIOUR_COLUMNS",
    "PROVISION_COLUMNS",
    "SCORECARD_COLUMNS",
    "collection_days_band_csv",
    "collection_days_csv",
    "coverage_band_csv",
    "coverage_by_property_csv",
    "coverage_csv",
    "coverage_tenant_csv",
    "payment_behaviour_csv",
    "provision_band_csv",
    "provision_csv",
    "provision_rate_csv",
    "scorecard_by_property_csv",
    "scorecard_by_state_csv",
    "scorecard_concerns_csv",
    "scorecard_csv",
]


PAYMENT_BEHAVIOUR_COLUMNS = (
    "tenant",
    "property_code",
    "payments",
    "on_time",
    "on_time_bp",
    "average_days_late",
    "worst_days_late",
)


def payment_behaviour_csv(rows: list[PaymentBehaviourRow]) -> str:
    """How each tenant pays as a sheet, which is what a credit review reads."""
    return write_sheet(
        PAYMENT_BEHAVIOUR_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "property_code": row.property_code,
                "payments": row.payments,
                "on_time": row.on_time,
                "on_time_bp": row.on_time_bp,
                "average_days_late": row.average_days_late,
                "worst_days_late": row.worst_days_late,
            }
            for row in rows
        ),
    )


COLLECTION_DAYS_COLUMNS = ("month", "settlements", "settled_cents", "average_days", "worst_days")


def collection_days_csv(rows: list[CollectionDaysRow]) -> str:
    """How long each month's cash took, as a sheet a lender reads as payment behaviour."""
    return write_sheet(
        COLLECTION_DAYS_COLUMNS,
        (
            {
                "month": row.month,
                "settlements": row.settlements,
                "settled_cents": row.settled_cents,
                "average_days": row.average_days,
                "worst_days": row.worst_days,
            }
            for row in rows
        ),
    )


PROVISION_COLUMNS = ("bucket", "invoices", "outstanding_cents", "rate_bp", "provision_cents")


def provision_csv(report: ProvisionReport) -> str:
    """The provision per ageing bucket as a sheet, with the rate each one was set aside at."""
    return write_sheet(
        PROVISION_COLUMNS,
        (
            {
                "bucket": row.bucket,
                "invoices": row.invoices,
                "outstanding_cents": row.outstanding_cents,
                "rate_bp": row.rate_bp,
                "provision_cents": row.provision_cents,
            }
            for row in report.rows
        ),
    )


COVERAGE_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "rent_cents",
    "deposit_cents",
    "guarantee_cents",
    "covered_cents",
    "cover_months_bp",
)


def coverage_csv(rows: list[CoverageRow]) -> str:
    """The cover behind each lease as a sheet, in months of the rent it carries."""
    return write_sheet(
        COVERAGE_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "rent_cents": row.rent_cents,
                "deposit_cents": row.deposit_cents,
                "guarantee_cents": row.guarantee_cents,
                "covered_cents": row.covered_cents,
                "cover_months_bp": row.cover_months_bp,
            }
            for row in rows
        ),
    )


SCORECARD_COLUMNS = (
    "tenant",
    "property_code",
    "outstanding_cents",
    "average_days_late",
    "uncovered_cents",
    "thinnest_cover_months_bp",
    "concerns",
    "state",
)


def scorecard_csv(rows: list[ScorecardRow]) -> str:
    """The four views merged per tenant as a sheet, with the concerns counted."""
    return write_sheet(
        SCORECARD_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "property_code": row.property_code,
                "outstanding_cents": row.outstanding_cents,
                "average_days_late": row.average_days_late,
                "uncovered_cents": row.uncovered_cents,
                "thinnest_cover_months_bp": row.thinnest_cover_months_bp,
                "concerns": row.concerns,
                "state": row.state,
            }
            for row in rows
        ),
    )


COVERAGE_TOTAL_COLUMNS = ("property_code", "leases", "thin", "rent_cents", "covered_cents")


def coverage_by_property_csv(rows: list[CoverageTotal]) -> str:
    """The cover per property as a sheet, one line per property."""
    return write_sheet(
        COVERAGE_TOTAL_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "thin": row.thin,
                "rent_cents": row.rent_cents,
                "covered_cents": row.covered_cents,
            }
            for row in rows
        ),
    )


SCORECARD_PROPERTY_COLUMNS = (
    "property_code",
    "tenants",
    "watching",
    "outstanding_cents",
    "uncovered_cents",
)


def scorecard_by_property_csv(rows: list[PropertyScorecard]) -> str:
    """The scorecard per property as a sheet, one line per property."""
    return write_sheet(
        SCORECARD_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "tenants": row.tenants,
                "watching": row.watching,
                "outstanding_cents": row.outstanding_cents,
                "uncovered_cents": row.uncovered_cents,
            }
            for row in rows
        ),
    )


PROVISION_BAND_COLUMNS = ("band", "buckets", "outstanding_cents", "provision_cents")


def provision_band_csv(rows: list[ProvisionBand]) -> str:
    """The provision per band of outstanding money as a sheet, the smallest band first."""
    return write_sheet(
        PROVISION_BAND_COLUMNS,
        (
            {
                "band": row.band,
                "buckets": row.buckets,
                "outstanding_cents": row.outstanding_cents,
                "provision_cents": row.provision_cents,
            }
            for row in rows
        ),
    )


COLLECTION_BAND_COLUMNS = ("band", "months", "settled_cents")


def collection_days_band_csv(rows: list[SpeedBand]) -> str:
    """The collection speed per band as a sheet, the fastest band first."""
    return write_sheet(
        COLLECTION_BAND_COLUMNS,
        (
            {"band": row.band, "months": row.months, "settled_cents": row.settled_cents}
            for row in rows
        ),
    )


SCORECARD_STATE_COLUMNS = ("state", "tenants", "outstanding_cents", "uncovered_cents")


def scorecard_by_state_csv(rows: list[StateScorecard]) -> str:
    """The scorecard per state as a sheet, one line per state."""
    return write_sheet(
        SCORECARD_STATE_COLUMNS,
        (
            {
                "state": row.state,
                "tenants": row.tenants,
                "outstanding_cents": row.outstanding_cents,
                "uncovered_cents": row.uncovered_cents,
            }
            for row in rows
        ),
    )


PROVISION_RATE_COLUMNS = ("rate_bp", "buckets", "outstanding_cents", "provision_cents")


def provision_rate_csv(rows: list[RateProvision]) -> str:
    """The provision per rate applied as a sheet, the heaviest rate last."""
    return write_sheet(
        PROVISION_RATE_COLUMNS,
        (
            {
                "rate_bp": row.rate_bp,
                "buckets": row.buckets,
                "outstanding_cents": row.outstanding_cents,
                "provision_cents": row.provision_cents,
            }
            for row in rows
        ),
    )


COVERAGE_BAND_COLUMNS = ("band", "leases", "thin", "rent_cents")


def coverage_band_csv(rows: list[CoverBand]) -> str:
    """The leases per cover band as a sheet, the thinnest first."""
    return write_sheet(
        COVERAGE_BAND_COLUMNS,
        (
            {
                "band": row.band,
                "leases": row.leases,
                "thin": row.thin,
                "rent_cents": row.rent_cents,
            }
            for row in rows
        ),
    )


SCORECARD_CONCERNS_COLUMNS = ("concerns", "tenants", "outstanding_cents", "uncovered_cents")


def scorecard_concerns_csv(rows: list[ConcernsGroup]) -> str:
    """The card per count of concerns as a sheet, the clean tenants first."""
    return write_sheet(
        SCORECARD_CONCERNS_COLUMNS,
        (
            {
                "concerns": row.concerns,
                "tenants": row.tenants,
                "outstanding_cents": row.outstanding_cents,
                "uncovered_cents": row.uncovered_cents,
            }
            for row in rows
        ),
    )


COVERAGE_TENANT_COLUMNS = ("tenant", "leases", "thin", "thinnest_months_bp", "rent_cents")


def coverage_tenant_csv(rows: list[TenantCover]) -> str:
    """The cover per tenant as a sheet, the thinnest cover first."""
    return write_sheet(
        COVERAGE_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "thin": row.thin,
                "thinnest_months_bp": row.thinnest_months_bp,
                "rent_cents": row.rent_cents,
            }
            for row in rows
        ),
    )
