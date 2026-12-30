"""Spreadsheet exports: the cuts stated one tenant at a time.

A tenant holding several leases is one statement and one conversation, so these sit apart from the
per-property cuts they mirror.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.service.billing_gaps import TenantGaps
from leasewright.service.deposit_gap import TenantDepositGap
from leasewright.service.deposit_interest import TenantInterest
from leasewright.service.deposit_refund_queue import TenantRefunds
from leasewright.service.insurance_expiry import TenantInsurance
from leasewright.service.lease_costs import TenantCosts
from leasewright.service.ledger import TenantPosting
from leasewright.service.notices import TenantNoticeDates
from leasewright.service.rent_gap import TenantRentGap
from leasewright.service.reports import TenantRollTotal

POSTINGS_BY_TENANT_COLUMNS = ("tenant", "lines", "amount_cents")


def postings_by_tenant_csv(rows: list[TenantPosting]) -> str:
    """The window per tenant as a sheet, largest first."""
    return write_sheet(
        POSTINGS_BY_TENANT_COLUMNS,
        (
            {"tenant": row.tenant, "lines": row.lines, "amount_cents": row.amount_cents}
            for row in rows
        ),
    )


DEPOSIT_GAP_BY_TENANT_COLUMNS = ("tenant", "leases", "agreed_cents", "held_cents", "gap_cents")


def deposit_gap_by_tenant_csv(rows: list[TenantDepositGap]) -> str:
    """The deposit gap per tenant as a sheet, largest shortfall first."""
    return write_sheet(
        DEPOSIT_GAP_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "agreed_cents": row.agreed_cents,
                "held_cents": row.held_cents,
                "gap_cents": row.gap_cents,
            }
            for row in rows
        ),
    )


RENT_GAP_BY_TENANT_COLUMNS = (
    "tenant",
    "leases",
    "rent_cents",
    "market_rent_cents",
    "gap_cents",
    "gap_bp",
)


def rent_gap_by_tenant_csv(rows: list[TenantRentGap]) -> str:
    """The rent gap per tenant as a sheet, the largest under-market tenant first."""
    return write_sheet(
        RENT_GAP_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "rent_cents": row.rent_cents,
                "market_rent_cents": row.market_rent_cents,
                "gap_cents": row.gap_cents,
                "gap_bp": row.gap_bp,
            }
            for row in rows
        ),
    )


REFUNDS_BY_TENANT_COLUMNS = ("tenant", "leases", "held_cents", "longest_days_since_end")


def refunds_by_tenant_csv(rows: list[TenantRefunds]) -> str:
    """The held deposits per tenant as a sheet, the largest holding first."""
    return write_sheet(
        REFUNDS_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "held_cents": row.held_cents,
                "longest_days_since_end": row.longest_days_since_end,
            }
            for row in rows
        ),
    )


RENT_ROLL_BY_TENANT_COLUMNS = ("tenant", "leases", "rent_cents")


def rent_roll_by_tenant_csv(rows: list[TenantRollTotal]) -> str:
    """The roll per tenant as a sheet, largest rent first."""
    return write_sheet(
        RENT_ROLL_BY_TENANT_COLUMNS,
        (
            {"tenant": row.tenant, "leases": row.leases, "rent_cents": row.rent_cents}
            for row in rows
        ),
    )


INSURANCE_BY_TENANT_COLUMNS = (
    "tenant",
    "charges",
    "amount_cents",
    "outstanding_cents",
    "soonest_days_left",
)


def insurance_by_tenant_csv(rows: list[TenantInsurance]) -> str:
    """The insurance lapses per tenant as a sheet, nearest lapse first."""
    return write_sheet(
        INSURANCE_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "charges": row.charges,
                "amount_cents": row.amount_cents,
                "outstanding_cents": row.outstanding_cents,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


GAPS_BY_TENANT_COLUMNS = ("tenant", "leases", "missing", "draft")


def gaps_by_tenant_csv(rows: list[TenantGaps]) -> str:
    """The billing gaps per tenant as a sheet, the most leases unbilled first."""
    return write_sheet(
        GAPS_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "missing": row.missing,
                "draft": row.draft,
            }
            for row in rows
        ),
    )


INTEREST_BY_TENANT_COLUMNS = ("tenant", "leases", "held_cents", "interest_cents")


def interest_by_tenant_csv(rows: list[TenantInterest]) -> str:
    """The deposit interest per tenant as a sheet, largest holding first."""
    return write_sheet(
        INTEREST_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "held_cents": row.held_cents,
                "interest_cents": row.interest_cents,
            }
            for row in rows
        ),
    )


NOTICE_DATES_BY_TENANT_COLUMNS = ("tenant", "leases", "overdue", "soonest_days_left")


def notice_dates_by_tenant_csv(rows: list[TenantNoticeDates]) -> str:
    """The notice dates per tenant as a sheet, earliest deadline first."""
    return write_sheet(
        NOTICE_DATES_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "overdue": row.overdue,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


LEASE_COSTS_BY_TENANT_COLUMNS = (
    "tenant",
    "leases",
    "billed_cents",
    "rent_cents",
    "recovered_cents",
    "tax_cents",
    "rent_bp",
)


def lease_costs_by_tenant_csv(rows: list[TenantCosts]) -> str:
    """What each tenant's leases were billed as a sheet, largest bill first."""
    return write_sheet(
        LEASE_COSTS_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "leases": row.leases,
                "billed_cents": row.billed_cents,
                "rent_cents": row.rent_cents,
                "recovered_cents": row.recovered_cents,
                "tax_cents": row.tax_cents,
                "rent_bp": row.rent_bp,
            }
            for row in rows
        ),
    )


__all__ = [
    "deposit_gap_by_tenant_csv",
    "gaps_by_tenant_csv",
    "insurance_by_tenant_csv",
    "interest_by_tenant_csv",
    "lease_costs_by_tenant_csv",
    "notice_dates_by_tenant_csv",
    "postings_by_tenant_csv",
    "refunds_by_tenant_csv",
    "rent_gap_by_tenant_csv",
    "rent_roll_by_tenant_csv",
]
