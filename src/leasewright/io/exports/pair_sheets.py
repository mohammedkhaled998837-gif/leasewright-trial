"""Spreadsheet exports: two records of the same thing, side by side.

Each sheet here names a fact the tool keeps twice - a bill and its lines, a payment and where its
money went, a unit's status and the lease on it - and prints the rows where the two disagree.
"""

from __future__ import annotations

from datetime import date

from leasewright.io.exports.sheet_rows import sheet_export
from leasewright.service.abatement_billed import AbatementBilledRow
from leasewright.service.abatement_stack import StackedAbatementRow
from leasewright.service.adjust_heavy import HeavyAdjustRow
from leasewright.service.billing_months import BillingMonthRow
from leasewright.service.cam_allocated import CamAllocatedRow
from leasewright.service.cam_budget_gap import CamBudgetRow
from leasewright.service.cam_lease_cover import CamLeaseCoverRow
from leasewright.service.cash_before_bill import CashBeforeBillRow
from leasewright.service.cash_cross_lease import CrossLeaseRow
from leasewright.service.charge_vs_line import ChargeLineRow
from leasewright.service.charge_window_gap import ChargeGapRow
from leasewright.service.deposit_open import OpenDepositRow
from leasewright.service.escalation_unbilled import UnbilledRow
from leasewright.service.first_bill import FirstBillRow
from leasewright.service.guarantee_expiry_gap import GuaranteeExpiryRow
from leasewright.service.invoice_unissued import UnissuedInvoiceRow
from leasewright.service.invoice_zero import ZeroInvoiceRow
from leasewright.service.lease_overlap import OverlapRow
from leasewright.service.lease_status_gap import LeaseStatusRow
from leasewright.service.no_security import NoSecurityRow
from leasewright.service.open_ended import OpenEndedRow
from leasewright.service.party_contact import ContactRow
from leasewright.service.party_duplicate import DuplicateRow
from leasewright.service.payment_balance import PaymentBalanceRow
from leasewright.service.payment_no_reference import NoReferenceRow
from leasewright.service.refund_open_bills import RefundOpenRow
from leasewright.service.rent_per_area import PerAreaRow
from leasewright.service.tax_flag_gap import TaxFlagRow
from leasewright.service.tax_missing import MissingTaxRow
from leasewright.service.tenant_no_contact import NoContactRow
from leasewright.service.term_billed import TermBilledRow
from leasewright.service.unit_market_zero import ZeroMarketRow
from leasewright.service.unit_occupancy import UnitOccupancyRow
from leasewright.service.unit_status_drift import DriftRow
from leasewright.service.vacant_since import VacantRow

__all__ = [
    "abatement_billed_csv",
    "abatement_stack_csv",
    "adjust_heavy_csv",
    "billing_months_csv",
    "cam_allocated_csv",
    "cam_budget_gap_csv",
    "cam_lease_cover_csv",
    "cash_before_bill_csv",
    "cash_cross_lease_csv",
    "charge_vs_line_csv",
    "charge_window_gap_csv",
    "deposit_open_csv",
    "escalation_unbilled_csv",
    "first_bill_csv",
    "guarantee_expiry_gap_csv",
    "invoice_unissued_csv",
    "invoice_zero_csv",
    "lease_overlap_csv",
    "lease_status_gap_csv",
    "no_security_csv",
    "open_ended_csv",
    "party_contact_csv",
    "party_duplicate_csv",
    "payment_balance_csv",
    "payment_no_reference_csv",
    "refund_open_bills_csv",
    "rent_per_area_csv",
    "tax_flag_gap_csv",
    "tax_missing_csv",
    "tenant_no_contact_csv",
    "term_billed_csv",
    "unit_market_zero_csv",
    "unit_occupancy_csv",
    "unit_status_drift_csv",
    "vacant_since_csv",
]


PAYMENT_BALANCE_COLUMNS = (
    "payment_id",
    "lease_code",
    "received_on",
    "reference",
    "amount_cents",
    "applied_cents",
    "unapplied_cents",
    "gap_cents",
)


def payment_balance_csv(rows: list[PaymentBalanceRow]) -> str:
    """Every payment with what it states and where the money went."""
    return sheet_export(
        PAYMENT_BALANCE_COLUMNS,
        rows,
        values=lambda row: {
            "payment_id": row.payment_id,
            "lease_code": row.lease_code,
            "received_on": row.received_on.isoformat(),
            "reference": row.reference,
            "amount_cents": row.amount_cents,
            "applied_cents": row.applied_cents,
            "unapplied_cents": row.unapplied_cents,
            "gap_cents": row.gap_cents,
        },
    )


CAM_ALLOCATED_COLUMNS = (
    "pool_id",
    "name",
    "property_code",
    "fiscal_year",
    "status",
    "total_cents",
    "allocated_cents",
    "owner_cents",
    "tenants",
)


def cam_allocated_csv(rows: list[CamAllocatedRow]) -> str:
    """Every pool with what it states and what it put on the tenants."""
    return sheet_export(CAM_ALLOCATED_COLUMNS, rows)


TERM_BILLED_COLUMNS = (
    "lease_code",
    "property_code",
    "start_date",
    "end_date",
    "first_billed",
    "last_billed",
    "invoices",
    "days_unbilled",
)


def term_billed_csv(rows: list[TermBilledRow]) -> str:
    """Every running lease with the window its bills cover."""
    return sheet_export(
        TERM_BILLED_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "start_date": row.start_date.isoformat(),
            "end_date": "" if row.end_date is None else row.end_date.isoformat(),
            "first_billed": "" if row.first_billed is None else row.first_billed.isoformat(),
            "last_billed": "" if row.last_billed is None else row.last_billed.isoformat(),
            "invoices": row.invoices,
            "days_unbilled": row.days_unbilled,
        },
    )


CHARGE_LINE_COLUMNS = (
    "lease_code",
    "charge_code",
    "frequency",
    "charge_cents",
    "line_cents",
    "gap_cents",
)


def charge_vs_line_csv(rows: list[ChargeLineRow]) -> str:
    """Every live charge against the last figure a bill carried for it."""
    return sheet_export(
        CHARGE_LINE_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "charge_code": row.charge_code,
            "frequency": row.frequency,
            "charge_cents": row.charge_cents,
            "line_cents": "" if row.line_cents is None else row.line_cents,
            "gap_cents": row.gap_cents,
        },
    )


OPEN_DEPOSIT_COLUMNS = (
    "lease_code",
    "property_code",
    "tenant",
    "terminated_on",
    "days_waiting",
    "held_cents",
)


def deposit_open_csv(rows: list[OpenDepositRow], *, as_of: date) -> str:
    """Every ended lease still holding a deposit, the longest wait first."""
    return sheet_export(
        OPEN_DEPOSIT_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "tenant": row.tenant,
            "terminated_on": row.terminated_on.isoformat(),
            "days_waiting": row.days_waiting(as_of),
            "held_cents": row.held_cents,
        },
    )


CASH_BEFORE_BILL_COLUMNS = (
    "payment_id",
    "lease_code",
    "invoice_number",
    "received_on",
    "issue_date",
    "days_early",
    "amount_cents",
)


def cash_before_bill_csv(rows: list[CashBeforeBillRow]) -> str:
    """Every application where the cash landed before the bill existed."""
    return sheet_export(
        CASH_BEFORE_BILL_COLUMNS,
        rows,
        values=lambda row: {
            "payment_id": row.payment_id,
            "lease_code": row.lease_code,
            "invoice_number": row.invoice_number,
            "received_on": row.received_on.isoformat(),
            "issue_date": row.issue_date.isoformat(),
            "days_early": row.days_early,
            "amount_cents": row.amount_cents,
        },
    )


UNIT_OCCUPANCY_COLUMNS = (
    "unit_code",
    "property_code",
    "unit_status",
    "running_leases",
    "lease_codes",
    "disagrees",
)


def unit_occupancy_csv(rows: list[UnitOccupancyRow]) -> str:
    """Every unit with the status it carries and the leases that run on it."""
    return sheet_export(
        UNIT_OCCUPANCY_COLUMNS,
        rows,
        values=lambda row: {
            "unit_code": row.unit_code,
            "property_code": row.property_code,
            "unit_status": row.unit_status,
            "running_leases": row.running_leases,
            "lease_codes": row.lease_codes,
            "disagrees": row.explanation,
        },
    )


ABATEMENT_BILLED_COLUMNS = ("lease_code", "property_code", "abatements", "credit_cents")


def abatement_billed_csv(rows: list[AbatementBilledRow]) -> str:
    """Every lease granting a concession and the credit its bills carry."""
    return sheet_export(ABATEMENT_BILLED_COLUMNS, rows)


LEASE_STATUS_COLUMNS = (
    "lease_code",
    "property_code",
    "status",
    "start_date",
    "end_date",
    "disagrees",
)


def lease_status_gap_csv(rows: list[LeaseStatusRow], *, as_of: date) -> str:
    """Every lease with the status it carries and what its dates say."""
    return sheet_export(
        LEASE_STATUS_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "status": row.status,
            "start_date": row.start_date.isoformat(),
            "end_date": "" if row.end_date is None else row.end_date.isoformat(),
            "disagrees": row.explanation(as_of),
        },
    )


BILLING_MONTH_COLUMNS = (
    "lease_code",
    "property_code",
    "start_date",
    "end_date",
    "billed",
    "missing",
)


def billing_months_csv(rows: list[BillingMonthRow]) -> str:
    """Every running lease with the months its bills do not cover."""
    return sheet_export(
        BILLING_MONTH_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "start_date": row.start_date.isoformat(),
            "end_date": "" if row.end_date is None else row.end_date.isoformat(),
            "billed": " ".join(row.billed_months),
            "missing": " ".join(row.missing_months),
        },
    )


CHARGE_GAP_COLUMNS = ("lease_code", "property_code", "charge_code", "gap_start", "gap_end", "days")


def charge_window_gap_csv(rows: list[ChargeGapRow]) -> str:
    """Every hole between two charges on one code, the longest first."""
    return sheet_export(
        CHARGE_GAP_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "charge_code": row.charge_code,
            "gap_start": row.gap_start.isoformat(),
            "gap_end": row.gap_end.isoformat(),
            "days": row.days,
        },
    )


GUARANTEE_EXPIRY_COLUMNS = (
    "lease_code",
    "property_code",
    "party",
    "expires_on",
    "lease_end",
    "days_short",
)


def guarantee_expiry_gap_csv(rows: list[GuaranteeExpiryRow]) -> str:
    """Every guarantee with an expiry against the term it covers."""
    return sheet_export(
        GUARANTEE_EXPIRY_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "party": row.party,
            "expires_on": row.expires_on.isoformat(),
            "lease_end": row.lease_end.isoformat(),
            "days_short": row.days_short,
        },
    )


UNISSUED_COLUMNS = (
    "number",
    "lease_code",
    "property_code",
    "period_start",
    "period_end",
    "total_cents",
    "days_waiting",
)


def invoice_unissued_csv(rows: list[UnissuedInvoiceRow], *, as_of: date) -> str:
    """Every draft still waiting, the longest first."""
    return sheet_export(
        UNISSUED_COLUMNS,
        rows,
        values=lambda row: {
            "number": row.number,
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "period_start": row.period_start.isoformat(),
            "period_end": row.period_end.isoformat(),
            "total_cents": row.total_cents,
            "days_waiting": row.days_waiting(as_of),
        },
    )


CAM_BUDGET_COLUMNS = (
    "pool_id",
    "name",
    "property_code",
    "fiscal_year",
    "budget_cents",
    "total_cents",
    "variance_cents",
    "over_bp",
)


def cam_budget_gap_csv(rows: list[CamBudgetRow]) -> str:
    """Every budgeted pool against the cost it carries, the widest overspend first."""
    return sheet_export(CAM_BUDGET_COLUMNS, rows)


TAX_FLAG_COLUMNS = (
    "number",
    "lease_code",
    "charge_code",
    "code_taxable",
    "line_taxable",
    "amount_cents",
    "period_start",
)


def tax_flag_gap_csv(rows: list[TaxFlagRow]) -> str:
    """Every billed line whose tax flag contradicts its charge code."""
    return sheet_export(
        TAX_FLAG_COLUMNS,
        rows,
        values=lambda row: {
            "number": row.number,
            "lease_code": row.lease_code,
            "charge_code": row.charge_code,
            "code_taxable": "yes" if row.code_taxable else "no",
            "line_taxable": "yes" if row.line_taxable else "no",
            "amount_cents": row.amount_cents,
            "period_start": row.period_start.isoformat(),
        },
    )


FIRST_BILL_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "started_on",
    "first_period",
    "rent_cents",
)


def first_bill_csv(rows: list[FirstBillRow]) -> str:
    """The first bill lag per lease as a sheet, the worst first."""
    return sheet_export(
        FIRST_BILL_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "tenant": row.tenant,
            "property_code": row.property_code,
            "started_on": row.started_on.isoformat(),
            "first_period": "" if row.first_period is None else row.first_period.isoformat(),
            "rent_cents": row.rent_cents,
        },
    )


CROSS_LEASE_COLUMNS = (
    "payment_id",
    "paid_on_lease",
    "billed_lease",
    "invoice_number",
    "received_on",
    "amount_cents",
)


def cash_cross_lease_csv(rows: list[CrossLeaseRow]) -> str:
    """Every application where the payment and the bill belong to different leases."""
    return sheet_export(CROSS_LEASE_COLUMNS, rows)


REFUND_OPEN_COLUMNS = (
    "lease_code",
    "property_code",
    "tenant",
    "refunded_on",
    "refunded_cents",
    "outstanding_cents",
)


def refund_open_bills_csv(rows: list[RefundOpenRow]) -> str:
    """Every refunded lease with what it still owed when the deposit went back."""
    return sheet_export(REFUND_OPEN_COLUMNS, rows)


MISSING_TAX_COLUMNS = ("number", "lease_code", "period_start", "taxable_cents", "tax_cents")


def tax_missing_csv(rows: list[MissingTaxRow]) -> str:
    """Every bill that carried taxable lines and charged no tax."""
    return sheet_export(MISSING_TAX_COLUMNS, rows)


PARTY_CONTACT_COLUMNS = ("party_code", "tenant", "email", "billing_street", "leases")


def party_contact_csv(rows: list[ContactRow]) -> str:
    """Every tenant on a running lease and the ways a letter could reach them."""
    return sheet_export(PARTY_CONTACT_COLUMNS, rows)


ABATEMENT_STACK_COLUMNS = (
    "lease_code",
    "property_code",
    "first_start",
    "first_end",
    "second_start",
    "second_end",
    "overlap_days",
    "stacked_bp",
)


def abatement_stack_csv(rows: list[StackedAbatementRow]) -> str:
    """Every pair of concessions that share days on one lease."""
    return sheet_export(
        ABATEMENT_STACK_COLUMNS,
        rows,
        values=lambda row: {
            "lease_code": row.lease_code,
            "property_code": row.property_code,
            "first_start": row.first_start.isoformat(),
            "first_end": row.first_end.isoformat(),
            "second_start": row.second_start.isoformat(),
            "second_end": row.second_end.isoformat(),
            "overlap_days": row.overlap_days,
            "stacked_bp": row.stacked_bp,
        },
    )


ZERO_INVOICE_COLUMNS = (
    "number",
    "lease_code",
    "property_code",
    "period_start",
    "period_end",
    "lines",
)


def invoice_zero_csv(rows: list[ZeroInvoiceRow]) -> str:
    """Every bill whose total is nothing, the empty ones first."""
    return sheet_export(ZERO_INVOICE_COLUMNS, rows)


NO_REFERENCE_COLUMNS = ("payment_id", "lease_code", "received_on", "method", "amount_cents")


def payment_no_reference_csv(rows: list[NoReferenceRow]) -> str:
    """Every payment that carries no reference to match."""
    return sheet_export(NO_REFERENCE_COLUMNS, rows)


CAM_COVER_COLUMNS = ("pool_id", "name", "fiscal_year", "lease_code", "amount_cents", "ended_on")


def cam_lease_cover_csv(rows: list[CamLeaseCoverRow]) -> str:
    """Every pool share that sits on a lease already ended."""
    return sheet_export(CAM_COVER_COLUMNS, rows)


NO_SECURITY_COLUMNS = (
    "lease_code",
    "property_code",
    "tenant",
    "start_date",
    "stated_cents",
    "held_cents",
)


def no_security_csv(rows: list[NoSecurityRow]) -> str:
    """Every running lease with the security it promises and the security it holds."""
    return sheet_export(NO_SECURITY_COLUMNS, rows)


ZERO_MARKET_COLUMNS = ("unit_code", "property_code", "status", "area_milli_sqm")


def unit_market_zero_csv(rows: list[ZeroMarketRow]) -> str:
    """Every unit with no market rent to compare against."""
    return sheet_export(ZERO_MARKET_COLUMNS, rows)


ADJUST_HEAVY_COLUMNS = (
    "number",
    "lease_code",
    "period_start",
    "subtotal_cents",
    "adjustments_cents",
    "share_bp",
)


def adjust_heavy_csv(rows: list[HeavyAdjustRow]) -> str:
    """Every corrected bill with the share its corrections take."""
    return sheet_export(
        ADJUST_HEAVY_COLUMNS,
        rows,
        values=lambda row: {
            "number": row.number,
            "lease_code": row.lease_code,
            "period_start": row.period_start.isoformat(),
            "subtotal_cents": row.subtotal_cents,
            "adjustments_cents": row.adjustments_cents,
            "share_bp": row.share_bp,
        },
    )


OPEN_ENDED_COLUMNS = (
    "lease_code",
    "property_code",
    "tenant",
    "start_date",
    "rent_cents",
    "notice_days",
)


def open_ended_csv(rows: list[OpenEndedRow]) -> str:
    """Every running lease that carries no end date."""
    return sheet_export(OPEN_ENDED_COLUMNS, rows)


DUPLICATE_COLUMNS = ("legal_name", "codes", "code_list", "names")


def party_duplicate_csv(rows: list[DuplicateRow]) -> str:
    """Every legal name carried by more than one party code."""
    return sheet_export(DUPLICATE_COLUMNS, rows)


OVERLAP_COLUMNS = (
    "first_code",
    "second_code",
    "property_code",
    "unit_code",
    "first_start",
    "first_end",
    "second_start",
    "second_end",
    "rent_cents",
    "overlap_days",
)


def lease_overlap_csv(rows: list[OverlapRow]) -> str:
    """Every unit let to two running leases over the same days."""
    return sheet_export(OVERLAP_COLUMNS, rows)


VACANT_COLUMNS = (
    "property_code",
    "unit_code",
    "area_sqft",
    "last_end",
    "last_rent_cents",
    "days_vacant",
)


def vacant_since_csv(rows: list[VacantRow]) -> str:
    """Every unit with no running lease and the days it has stood empty."""
    return sheet_export(VACANT_COLUMNS, rows)


NO_CONTACT_COLUMNS = ("party_code", "legal_name", "lease_code", "property_code", "rent_cents")


def tenant_no_contact_csv(rows: list[NoContactRow]) -> str:
    """Every running lease whose tenant carries no email and no phone."""
    return sheet_export(NO_CONTACT_COLUMNS, rows)


PER_AREA_COLUMNS = (
    "lease_code",
    "property_code",
    "unit_code",
    "area_milli_sqm",
    "rent_cents",
    "per_sqm_cents",
    "property_per_sqm_cents",
    "ratio_milli",
)


def rent_per_area_csv(rows: list[PerAreaRow]) -> str:
    """Every running lease whose rent per square metre sits far from its property."""
    return sheet_export(PER_AREA_COLUMNS, rows)


UNBILLED_COLUMNS = (
    "lease_code",
    "property_code",
    "effective_date",
    "kind",
    "percent_bp",
    "amount_cents",
    "rent_cents",
    "last_invoice",
    "days_overdue",
)


def escalation_unbilled_csv(rows: list[UnbilledRow]) -> str:
    """Every past rent step with no invoice on or after it."""
    return sheet_export(UNBILLED_COLUMNS, rows)


DRIFT_COLUMNS = ("property_code", "unit_code", "unit_status", "running_lease")


def unit_status_drift_csv(rows: list[DriftRow]) -> str:
    """Every unit whose status and its leases disagree."""
    return sheet_export(DRIFT_COLUMNS, rows)
