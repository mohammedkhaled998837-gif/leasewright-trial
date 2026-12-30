"""Spreadsheet exports: what each lease costs a year, and what a property's leases cost.

A cost schedule is priced lease by lease and then added up per property, so the two
sheets that state it live together rather than beside the per-property cuts.
"""

from __future__ import annotations

from leasewright.io.sheet import write_sheet
from leasewright.service.lease_costs import LeaseCostRow, PropertyCosts

__all__ = [
    "lease_costs_by_property_csv",
    "lease_costs_csv",
]


LEASE_COSTS_COLUMNS = (
    "lease_code",
    "tenant",
    "property_code",
    "lines",
    "billed_cents",
    "rent_cents",
    "recovered_cents",
    "tax_cents",
    "rent_bp",
)


def lease_costs_csv(rows: list[LeaseCostRow]) -> str:
    """What each lease was billed as a sheet, the largest bill first."""
    return write_sheet(
        LEASE_COSTS_COLUMNS,
        (
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "lines": row.lines,
                "billed_cents": row.billed_cents,
                "rent_cents": row.rent_cents,
                "recovered_cents": row.recovered_cents,
                "tax_cents": row.tax_cents,
                "rent_bp": row.rent_bp,
            }
            for row in rows
        ),
    )


LEASE_COSTS_BY_PROPERTY_COLUMNS = (
    "property_code",
    "leases",
    "billed_cents",
    "rent_cents",
    "recovered_cents",
    "tax_cents",
    "rent_bp",
)


def lease_costs_by_property_csv(rows: list[PropertyCosts]) -> str:
    """What each property's leases were billed as a sheet, largest bill first."""
    return write_sheet(
        LEASE_COSTS_BY_PROPERTY_COLUMNS,
        (
            {
                "property_code": row.property_code,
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
