"""Spreadsheet exports: portfolio.

Split out of the one module these exports had grown into; the public names are
re-exported from the package, so callers keep a single import path.
"""

from __future__ import annotations

from typing import Any

from leasewright.io.exports._shared import _record
from leasewright.io.sheet import write_sheet
from leasewright.models.money_docs import CamPool
from leasewright.models.portfolio import Party, Property, Unit
from leasewright.service.expiry_ladder import (
    ExpiryBucket,
    ExpiryProperty,
    ExpiryRow,
    MonthExpiry,
    TenantExpiry,
)
from leasewright.service.exposure import ExposureRow
from leasewright.service.invoicing import InvoicePreview
from leasewright.service.portfolio_reports import ConcessionRow
from leasewright.service.rent_gap import RentGapBand, RentGapRow
from leasewright.store.cpi import CpiReading
from leasewright.store.periods import PeriodEvent

CONCESSION_COLUMNS = (
    "lease_code",
    "tenant",
    "start_date",
    "end_date",
    "days",
    "percent_bp",
    "reason",
    "value_cents",
)


def concessions_csv(rows: list[ConcessionRow]) -> str:
    """Free rent still running, as a sheet: who has it, for how long, and why."""
    return write_sheet(
        CONCESSION_COLUMNS,
        (
            {
                **_record(row, dates=("start_date", "end_date")),
                "value_cents": row.value_cents,
            }
            for row in rows
        ),
    )


PENDING_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "exercised_on",
    "current_end",
    "successor_code",
    "successor_start",
    "successor_status",
    "days_until_start",
)

MONTH_COLUMNS = ("outcome", "lease_code", "tenant", "property_code", "when", "detail")

TOTAL_COLUMNS = ("key", "rows", "total")

PAYMENT_COLUMNS = ("id", "lease_code", "received_on", "amount_cents", "unapplied_cents", "method")


def payments_csv(rows: list[dict[str, Any]]) -> str:
    """Recorded payments as a sheet, with what is still unapplied on each."""
    return write_sheet(
        PAYMENT_COLUMNS,
        (
            {
                "id": int(row["id"]),
                "lease_code": str(row["lease_code"]),
                "received_on": str(row["received_on"]),
                "amount_cents": int(row["amount_cents"]),
                "unapplied_cents": int(row["unapplied_cents"]),
                "method": str(row["method"]),
            }
            for row in rows
        ),
    )


INVOICE_COLUMNS = ("number", "period_start", "status", "total_cents", "outstanding_cents")


def invoices_csv(rows: list[dict[str, Any]]) -> str:
    """Invoices as a sheet: the period, the status, the total and what is still owed."""
    return write_sheet(
        INVOICE_COLUMNS,
        (
            {
                "number": str(row["number"]),
                "period_start": str(row["period_start"]),
                "status": str(row["status"]),
                "total_cents": int(row["total_cents"]),
                "outstanding_cents": int(row["outstanding_cents"]),
            }
            for row in rows
        ),
    )


UNIT_COLUMNS = ("code", "area_sqm", "status", "market_rent_cents")


def units_csv(rows: list[Unit]) -> str:
    """The unit list as a sheet: the area, the status and the rent the market asks."""
    return write_sheet(
        UNIT_COLUMNS,
        (
            {
                "code": row.code,
                "area_sqm": f"{row.area_sqm:.3f}",
                "status": row.status.value,
                "market_rent_cents": row.market_rent_cents,
            }
            for row in rows
        ),
    )


PARTY_COLUMNS = ("code", "legal_name", "contact_name", "email", "phone", "tax_id")


def parties_csv(rows: list[Party]) -> str:
    """The tenant list as a sheet: who they are and how to reach them."""
    return write_sheet(
        PARTY_COLUMNS,
        (
            {
                "code": row.code,
                "legal_name": row.legal_name,
                "contact_name": row.contact_name or "",
                "email": row.email or "",
                "phone": row.phone or "",
                "tax_id": row.tax_id or "",
            }
            for row in rows
        ),
    )


PROPERTY_COLUMNS = (
    "code",
    "name",
    "street",
    "city",
    "region",
    "postal_code",
    "country_code",
    "currency",
    "timezone",
)


def properties_csv(rows: list[Property]) -> str:
    """The property list as a sheet: where each building is and what it bills in."""
    return write_sheet(
        PROPERTY_COLUMNS,
        (
            {
                "code": row.code,
                "name": row.name,
                "street": row.street,
                "city": row.city,
                "region": row.region or "",
                "postal_code": row.postal_code or "",
                "country_code": row.country_code,
                "currency": row.currency,
                "timezone": row.timezone,
            }
            for row in rows
        ),
    )


CAM_POOL_COLUMNS = ("id", "fiscal_year", "name", "total_cents", "status")


def cam_pools_csv(rows: list[CamPool]) -> str:
    """The CAM pool list as a sheet: one line per pool, in the money the pool holds."""
    return write_sheet(
        CAM_POOL_COLUMNS,
        (
            {
                "id": row.id,
                "fiscal_year": row.fiscal_year,
                "name": row.name,
                "total_cents": row.total_cents,
                "status": row.status.value,
            }
            for row in rows
        ),
    )


CPI_COLUMNS = ("effective", "change_bp", "source")


def cpi_readings_csv(rows: list[CpiReading]) -> str:
    """The CPI readings as a sheet, in basis points so the arithmetic stays exact."""
    return write_sheet(
        CPI_COLUMNS,
        (
            {
                "effective": row.effective.isoformat(),
                "change_bp": row.change_bp,
                "source": row.source or "",
            }
            for row in rows
        ),
    )


PERIOD_EVENT_COLUMNS = ("month", "action", "actor", "occurred_at", "reason")


def period_events_csv(events: list[PeriodEvent]) -> str:
    """The closed months and who closed them, as a sheet an auditor can read."""
    return write_sheet(
        PERIOD_EVENT_COLUMNS,
        (
            {
                "month": event.month,
                "action": event.action,
                "actor": event.actor,
                "occurred_at": event.occurred_at,
                "reason": event.reason or "",
            }
            for event in events
        ),
    )


INVOICE_PREVIEW_COLUMNS = (
    "lease_code",
    "period_start",
    "period_end",
    "lines",
    "subtotal_cents",
    "tax_cents",
    "total_cents",
    "state",
)


def invoice_preview_csv(rows: list[InvoicePreview]) -> str:
    """A billing preview as a sheet: what would be issued, and what stops each refusal."""
    return write_sheet(
        INVOICE_PREVIEW_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "period_start": row.period_start.isoformat(),
                "period_end": row.period_end.isoformat(),
                "lines": row.lines,
                "subtotal_cents": row.subtotal_cents,
                "tax_cents": row.tax_cents,
                "total_cents": row.total_cents,
                "state": (
                    "refused"
                    if row.refusal is not None
                    else ("already billed" if row.existing_number is not None else "would issue")
                ),
            }
            for row in rows
        ),
    )


EXPOSURE_COLUMNS = (
    "tenant",
    "property_code",
    "leases",
    "outstanding_cents",
    "deposit_held_cents",
    "guarantee_cents",
    "uncovered_cents",
    "uncapped_guarantee",
)


def exposure_csv(rows: list[ExposureRow]) -> str:
    """What each tenant owes and what covers it, as a sheet a credit file can hold."""
    return write_sheet(
        EXPOSURE_COLUMNS,
        (
            {
                "tenant": row.tenant,
                "property_code": row.property_code,
                "leases": row.leases,
                "outstanding_cents": row.outstanding_cents,
                "deposit_held_cents": row.deposit_held_cents,
                "guarantee_cents": row.guarantee_cents,
                "uncovered_cents": row.uncovered_cents,
                "uncapped_guarantee": "yes" if row.uncapped_guarantee else "no",
            }
            for row in rows
        ),
    )


EXPOSURE_TOTAL_COLUMNS = ("property_code", "tenants", "outstanding_cents", "uncovered_cents")

EXPIRY_BUCKET_COLUMNS = ("year", "leases", "rent_cents", "share_bp")
EXPIRY_PROPERTY_COLUMNS = ("property_code", "leases", "rent_cents", "share_bp")


def expiry_ladder_csv(buckets: list[ExpiryBucket]) -> str:
    """The roll-off per year as a sheet, with each year's share of the roll in basis points."""
    return write_sheet(
        EXPIRY_BUCKET_COLUMNS,
        (
            {
                "year": bucket.year,
                "leases": bucket.leases,
                "rent_cents": bucket.rent_cents,
                "share_bp": bucket.share_bp,
            }
            for bucket in buckets
        ),
    )


EXPIRY_ROW_COLUMNS = ("lease_code", "tenant", "property_code", "ends_on", "year", "rent_cents")


def expiry_rows_csv(rows: list[ExpiryRow]) -> str:
    """The leases under the ladder as a sheet, one line per lease and the year it stops."""
    return write_sheet(
        EXPIRY_ROW_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "ends_on": "" if row.ends_on is None else row.ends_on.isoformat(),
                "year": row.year,
                "rent_cents": row.rent_cents,
            }
            for row in rows
        ),
    )


def expiry_by_property_csv(rows: list[ExpiryProperty]) -> str:
    """The roll-off per property as a sheet, with each property's share of the roll."""
    return write_sheet(
        EXPIRY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
                "leases": row.leases,
                "rent_cents": row.rent_cents,
                "share_bp": row.share_bp,
            }
            for row in rows
        ),
    )


RENT_GAP_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "unit_code",
    "rent_cents",
    "market_rent_cents",
    "gap_cents",
    "gap_bp",
)


def rent_gap_csv(rows: list[RentGapRow]) -> str:
    """Where each lease sits against its unit's asking rent, as a sheet a review works from."""
    return write_sheet(
        RENT_GAP_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "unit_code": row.unit_code,
                "rent_cents": row.rent_cents,
                "market_rent_cents": row.market_rent_cents,
                "gap_cents": row.gap_cents,
                "gap_bp": row.gap_bp,
            }
            for row in rows
        ),
    )


__all__ = [
    "CAM_POOL_COLUMNS",
    "CONCESSION_COLUMNS",
    "CPI_COLUMNS",
    "EXPIRY_BUCKET_COLUMNS",
    "EXPIRY_ROW_COLUMNS",
    "EXPOSURE_COLUMNS",
    "EXPOSURE_TOTAL_COLUMNS",
    "INVOICE_COLUMNS",
    "INVOICE_PREVIEW_COLUMNS",
    "MONTH_COLUMNS",
    "PARTY_COLUMNS",
    "PAYMENT_COLUMNS",
    "PENDING_COLUMNS",
    "PERIOD_EVENT_COLUMNS",
    "PROPERTY_COLUMNS",
    "RENT_GAP_COLUMNS",
    "TOTAL_COLUMNS",
    "UNIT_COLUMNS",
    "cam_pools_csv",
    "concessions_csv",
    "cpi_readings_csv",
    "expiry_by_property_csv",
    "expiry_ladder_csv",
    "expiry_month_csv",
    "expiry_rows_csv",
    "expiry_tenant_csv",
    "exposure_csv",
    "invoice_preview_csv",
    "invoices_csv",
    "parties_csv",
    "payments_csv",
    "period_events_csv",
    "properties_csv",
    "rent_gap_by_band_csv",
    "rent_gap_csv",
    "units_csv",
]


RENT_GAP_BAND_COLUMNS = ("band", "leases", "gap_cents")


def rent_gap_by_band_csv(rows: list[RentGapBand]) -> str:
    """The shortfall against the asking rent per band as a sheet, the ones at market first."""
    return write_sheet(
        RENT_GAP_BAND_COLUMNS,
        ({"band": row.band, "leases": row.leases, "gap_cents": row.gap_cents} for row in rows),
    )


EXPIRY_TENANT_COLUMNS = ("tenant", "leases", "rent_cents")


def expiry_tenant_csv(rows: list[TenantExpiry]) -> str:
    """The roll-off per tenant as a sheet, the most rent stopping first."""
    return write_sheet(
        EXPIRY_TENANT_COLUMNS,
        (
            {"tenant": row.tenant, "leases": row.leases, "rent_cents": row.rent_cents}
            for row in rows
        ),
    )


EXPIRY_MONTH_COLUMNS = ("period", "leases", "rent_cents")


def expiry_month_csv(rows: list[MonthExpiry]) -> str:
    """The roll-off per month as a sheet, the soonest month first."""
    return write_sheet(
        EXPIRY_MONTH_COLUMNS,
        (
            {"period": row.period, "leases": row.leases, "rent_cents": row.rent_cents}
            for row in rows
        ),
    )
