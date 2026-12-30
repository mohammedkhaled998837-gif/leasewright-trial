"""Deposit arithmetic: held, deducted, refunded and the disposition."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.domain.deposits import (
    DEDUCTION,
    HELD,
    REFUND,
    Ledger,
    Movement,
    check_movement,
    check_refund_window,
    disposition,
)
from leasewright.errors import RuleViolation, UnusableInput


def ledger(*movements: Movement) -> Ledger:
    return Ledger(lease_id=1, movements=movements)


def test_a_fresh_deposit_holds_its_full_amount() -> None:
    book = ledger(Movement(HELD, 600_000, date(2026, 1, 1), None))
    assert book.held_cents == 600_000
    assert book.balance_cents == 600_000
    assert disposition(book) == 600_000


def test_deductions_reduce_the_disposition() -> None:
    book = ledger(
        Movement(HELD, 600_000, date(2026, 1, 1), None),
        Movement(DEDUCTION, 120_000, date(2026, 12, 20), "damaged door"),
    )
    assert book.balance_cents == 480_000
    assert disposition(book) == 480_000


def test_refunds_reduce_the_balance() -> None:
    book = ledger(
        Movement(HELD, 600_000, date(2026, 1, 1), None),
        Movement(REFUND, 600_000, date(2027, 1, 5), None),
    )
    assert book.balance_cents == 0


def test_a_deduction_must_name_its_reason() -> None:
    book = ledger(Movement(HELD, 100_000, date(2026, 1, 1), None))
    with pytest.raises(UnusableInput):
        check_movement(book, Movement(DEDUCTION, 1_000, date(2026, 2, 1), "   "))


def test_a_movement_cannot_exceed_the_balance() -> None:
    book = ledger(Movement(HELD, 100_000, date(2026, 1, 1), None))
    with pytest.raises(RuleViolation):
        check_movement(book, Movement(REFUND, 100_001, date(2026, 2, 1), None))


def test_a_zero_movement_is_refused() -> None:
    book = ledger(Movement(HELD, 100_000, date(2026, 1, 1), None))
    with pytest.raises(UnusableInput):
        check_movement(book, Movement(HELD, 0, date(2026, 2, 1), None))


def test_an_unknown_kind_is_refused() -> None:
    book = ledger(Movement(HELD, 100_000, date(2026, 1, 1), None))
    with pytest.raises(UnusableInput):
        check_movement(book, Movement("gift", 1_000, date(2026, 2, 1), None))


def test_a_refund_needs_a_terminated_lease() -> None:
    with pytest.raises(RuleViolation):
        check_refund_window(terminated_on=None, refund_on=date(2026, 6, 1))


def test_a_refund_cannot_predate_the_termination() -> None:
    with pytest.raises(RuleViolation):
        check_refund_window(terminated_on=date(2026, 6, 30), refund_on=date(2026, 6, 1))
    check_refund_window(terminated_on=date(2026, 6, 30), refund_on=date(2026, 7, 1))
