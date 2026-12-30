from __future__ import annotations

from leasewright.service.income_density import DensityRow


def test_the_density_is_the_billing_over_the_area() -> None:
    """The rate is the billing divided by the area, in thousandths of a square metre."""
    row = DensityRow(property_code="P1", billed_cents=1_000_000, area_milli_sqm=200_000)
    assert row.per_sqm_cents == 5_000


def test_a_property_with_no_area_bills_nothing_a_square_metre() -> None:
    """An area of zero is a data fault, and it must not divide by it."""
    row = DensityRow(property_code="P1", billed_cents=1_000_000, area_milli_sqm=0)
    assert row.per_sqm_cents == 0
