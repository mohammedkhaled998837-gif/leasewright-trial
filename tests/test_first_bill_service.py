from __future__ import annotations

from datetime import date

from leasewright.service.first_bill import FirstBillRow


def test_the_lag_is_measured_from_the_start_to_the_first_period() -> None:
    row = FirstBillRow(
        lease_code="L-1",
        tenant="Acme",
        property_code="P1",
        started_on=date(2026, 1, 1),
        first_period=date(2026, 3, 1),
        rent_cents=300000,
    )
    assert row.days == 59
    assert not row.is_unbilled


def test_a_lease_with_no_invoice_has_no_lag_and_is_unbilled() -> None:
    row = FirstBillRow(
        lease_code="L-1",
        tenant="Acme",
        property_code="P1",
        started_on=date(2026, 1, 1),
        first_period=None,
        rent_cents=300000,
    )
    assert row.days == 0
    assert row.is_unbilled
