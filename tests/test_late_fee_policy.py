"""Late-fee policy edges: the grace boundary, the cap, and what the fee may not exceed.

The policy is a manager's setting, so a policy that contradicts itself has to be
refused when it is built, not discovered later on an invoice.
"""

from __future__ import annotations

from datetime import date
from typing import cast

import pytest

from leasewright.config import AppConfig
from leasewright.domain.late_fees import LateFeePolicy, assess_late_fee, due_date_with_grace
from leasewright.errors import UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.models.money_docs import Invoice


class _Invoice:
    """The two fields the policy reads, so the boundary can be tested alone."""

    def __init__(self, due: date, status: InvoiceStatus = InvoiceStatus.ISSUED) -> None:
        self.due_date = due
        self.status = status


def _invoice(due: date, status: InvoiceStatus = InvoiceStatus.ISSUED) -> Invoice:
    """A stand-in carrying exactly what the policy reads, stated as an invoice."""
    return cast(Invoice, _Invoice(due, status))


def test_the_last_grace_day_is_free_and_the_next_day_is_not() -> None:
    invoice = _invoice(date(2026, 3, 1))
    policy = LateFeePolicy(grace_days=5, flat_cents=1_000)
    assert due_date_with_grace(invoice, policy) == date(2026, 3, 6)
    assert assess_late_fee(invoice, 100_000, date(2026, 3, 6), policy) == 0
    assert assess_late_fee(invoice, 100_000, date(2026, 3, 7), policy) == 1_000


def test_zero_grace_means_the_day_after_the_due_date() -> None:
    invoice = _invoice(date(2026, 3, 1))
    policy = LateFeePolicy(grace_days=0, flat_cents=500)
    assert assess_late_fee(invoice, 10_000, date(2026, 3, 1), policy) == 0
    assert assess_late_fee(invoice, 10_000, date(2026, 3, 2), policy) == 500


def test_flat_and_percent_are_charged_together() -> None:
    invoice = _invoice(date(2026, 3, 1))
    policy = LateFeePolicy(grace_days=0, flat_cents=1_000, percent_bp=250)
    # 2.5% of 200,000 cents is 5,000, plus the 1,000 flat fee.
    assert assess_late_fee(invoice, 200_000, date(2026, 3, 2), policy) == 6_000


def test_the_cap_limits_the_flat_fee_and_the_percentage_together() -> None:
    invoice = _invoice(date(2026, 3, 1))
    policy = LateFeePolicy(grace_days=0, flat_cents=1_000, percent_bp=1_000, cap_cents=4_000)
    assert assess_late_fee(invoice, 1_000_000, date(2026, 3, 2), policy) == 4_000


def test_a_cap_below_the_flat_fee_is_refused() -> None:
    with pytest.raises(UnusableInput) as caught:
        LateFeePolicy(flat_cents=5_000, cap_cents=1_000)
    assert "below the flat fee" in str(caught.value)


def test_the_fee_never_exceeds_the_balance_it_is_charged_on() -> None:
    invoice = _invoice(date(2026, 3, 1))
    policy = LateFeePolicy(grace_days=0, flat_cents=5_000)
    assert assess_late_fee(invoice, 100, date(2026, 3, 2), policy) == 100


def test_a_void_or_paid_invoice_is_never_assessed() -> None:
    policy = LateFeePolicy(grace_days=0, flat_cents=1_000)
    late = date(2026, 3, 20)
    for status in (InvoiceStatus.PAID, InvoiceStatus.VOID, InvoiceStatus.DRAFT):
        assert assess_late_fee(_invoice(date(2026, 3, 1), status), 50_000, late, policy) == 0


def test_the_environment_refuses_a_cap_below_the_flat_fee() -> None:
    """A bad pair of variables is named at startup, not on the first invoice."""
    with pytest.raises(UnusableInput):
        AppConfig(
            database_path=":memory:",
            actor="trial",
            late_fee_flat_cents=5_000,
            late_fee_cap_cents=1_000,
        )
    with pytest.raises(UnusableInput):
        AppConfig(database_path=":memory:", actor="trial", late_fee_bp=20_000)
