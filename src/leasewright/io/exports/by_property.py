"""Spreadsheet exports: the cuts stated one property at a time.

These are the per-property answers, kept apart from the line-by-line money exports
they sit beside: one file per question keeps both readable.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.service.billing_gaps import PropertyGaps
from leasewright.service.deposit_gap import PropertyDepositGap
from leasewright.service.deposit_refund_queue import (
    PropertyRefunds,
)
from leasewright.service.escalation_calendar import PropertySteps, YearSteps
from leasewright.service.insurance_expiry import (
    PropertyInsurance,
)
from leasewright.service.ledger import PropertyPosting
from leasewright.service.notice_deadlines import PropertyNotices
from leasewright.service.payment_behaviour import PropertyBehaviour
from leasewright.service.renewal_uplift import PropertyUplift, TenantUplift
from leasewright.service.unit_vacancy import PropertyVacancy

__all__ = [
    "behaviour_by_property_csv",
    "deposit_gap_by_property_csv",
    "gaps_by_property_csv",
    "insurance_by_property_csv",
    "notices_by_property_csv",
    "postings_by_property_csv",
    "refunds_by_property_csv",
    "steps_by_property_csv",
    "steps_by_year_csv",
    "uplift_by_property_csv",
    "uplift_by_tenant_csv",
    "vacancy_by_property_csv",
]


BEHAVIOUR_BY_PROPERTY_COLUMNS = (
    "property_code",
    "tenants",
    "payments",
    "on_time",
    "on_time_bp",
    "worst_days_late",
)


def behaviour_by_property_csv(rows: list[PropertyBehaviour]) -> str:
    """Payment behaviour per property as a sheet, weighted by the payments it covers."""
    return write_sheet(
        BEHAVIOUR_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "tenants": row.tenants,
                "payments": row.payments,
                "on_time": row.on_time,
                "on_time_bp": row.on_time_bp,
                "worst_days_late": row.worst_days_late,
            }
            for row in rows
        ),
    )


VACANCY_BY_PROPERTY_COLUMNS = (
    "property_code",
    "units",
    "gaps",
    "days",
    "longest_gap_days",
    "average_gap_days",
)


def vacancy_by_property_csv(rows: list[PropertyVacancy]) -> str:
    """The empty days per property as a sheet, worst first."""
    return write_sheet(
        VACANCY_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "units": row.units,
                "gaps": row.gaps,
                "days": row.days,
                "longest_gap_days": row.longest_gap_days,
                "average_gap_days": row.average_gap_days,
            }
            for row in rows
        ),
    )


STEPS_BY_PROPERTY_COLUMNS = ("property_code", "steps", "leases", "step_cents")


def steps_by_property_csv(rows: list[PropertySteps]) -> str:
    """The rent steps per property as a sheet, largest addition first."""
    return write_sheet(
        STEPS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "steps": row.steps,
                "leases": row.leases,
                "step_cents": row.step_cents,
            }
            for row in rows
        ),
    )


POSTINGS_BY_PROPERTY_COLUMNS = ("property_code", "lines", "amount_cents")


def postings_by_property_csv(rows: list[PropertyPosting]) -> str:
    """The window per property as a sheet, so a posting run reconciles one property at a time."""
    return write_sheet(
        POSTINGS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "lines": row.lines,
                "amount_cents": row.amount_cents,
            }
            for row in rows
        ),
    )


INSURANCE_BY_PROPERTY_COLUMNS = (
    "property_code",
    "charges",
    "amount_cents",
    "outstanding_cents",
    "soonest_days_left",
)


def insurance_by_property_csv(rows: list[PropertyInsurance]) -> str:
    """The insurance lapses per property as a sheet, nearest lapse first."""
    return write_sheet(
        INSURANCE_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "charges": row.charges,
                "amount_cents": row.amount_cents,
                "outstanding_cents": row.outstanding_cents,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


REFUNDS_BY_PROPERTY_COLUMNS = (
    "property_code",
    "leases",
    "held_cents",
    "deducted_cents",
    "longest_days_since_end",
)


def refunds_by_property_csv(rows: list[PropertyRefunds]) -> str:
    """The held deposits per property as a sheet, the largest holding first."""
    return write_sheet(
        REFUNDS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "held_cents": row.held_cents,
                "deducted_cents": row.deducted_cents,
                "longest_days_since_end": row.longest_days_since_end,
            }
            for row in rows
        ),
    )


NOTICES_BY_PROPERTY_COLUMNS = ("property_code", "leases", "past_due", "soonest_days_left")


def notices_by_property_csv(rows: list[PropertyNotices]) -> str:
    """The notice decisions per property as a sheet, earliest deadline first."""
    return write_sheet(
        NOTICES_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "past_due": row.past_due,
                "soonest_days_left": row.soonest_days_left,
            }
            for row in rows
        ),
    )


GAPS_BY_PROPERTY_COLUMNS = ("property_code", "leases", "missing", "draft")


def gaps_by_property_csv(rows: list[PropertyGaps]) -> str:
    """The billing gaps per property as a sheet, the most leases unbilled first."""
    return write_sheet(
        GAPS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "missing": row.missing,
                "draft": row.draft,
            }
            for row in rows
        ),
    )


UPLIFT_BY_PROPERTY_COLUMNS = (
    "property_code",
    "renewals",
    "rent_before_cents",
    "rent_after_cents",
    "uplift_cents",
    "uplift_bp",
)


def uplift_by_property_csv(rows: list[PropertyUplift]) -> str:
    """The renewal uplift per property as a sheet, the largest uplift first."""
    return write_sheet(
        UPLIFT_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "renewals": row.renewals,
                "rent_before_cents": row.rent_before_cents,
                "rent_after_cents": row.rent_after_cents,
                "uplift_cents": row.uplift_cents,
                "uplift_bp": row.uplift_bp,
            }
            for row in rows
        ),
    )


DEPOSIT_GAP_BY_PROPERTY_COLUMNS = (
    "property_code",
    "leases",
    "agreed_cents",
    "held_cents",
    "gap_cents",
    "short_leases",
)


def deposit_gap_by_property_csv(rows: list[PropertyDepositGap]) -> str:
    """The deposit gap per property as a sheet, the largest shortfall first."""
    return write_sheet(
        DEPOSIT_GAP_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "agreed_cents": row.agreed_cents,
                "held_cents": row.held_cents,
                "gap_cents": row.gap_cents,
                "short_leases": row.short_leases,
            }
            for row in rows
        ),
    )


UPLIFT_BY_TENANT_COLUMNS = (
    "tenant",
    "renewals",
    "flat",
    "rent_before_cents",
    "rent_after_cents",
    "uplift_cents",
    "uplift_bp",
)


def uplift_by_tenant_csv(rows: list[TenantUplift]) -> str:
    """The renewal uplift per tenant as a sheet, the largest uplift first."""
    return write_sheet(
        UPLIFT_BY_TENANT_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "renewals": row.renewals,
                "flat": row.flat,
                "rent_before_cents": row.rent_before_cents,
                "rent_after_cents": row.rent_after_cents,
                "uplift_cents": row.uplift_cents,
                "uplift_bp": row.uplift_bp,
            }
            for row in rows
        ),
    )


STEPS_BY_YEAR_COLUMNS = ("year", "steps", "step_cents")


def steps_by_year_csv(rows: list[YearSteps]) -> str:
    """The rent steps per year as a sheet, the earliest year first."""
    return write_sheet(
        STEPS_BY_YEAR_COLUMNS,
        ({"year": row.year, "steps": row.steps, "step_cents": row.step_cents} for row in rows),
    )
