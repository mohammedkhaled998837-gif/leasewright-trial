"""Closed months: nothing dated inside one may be posted after it is shut.

The rule is installed once on the database insert path, so these tests exercise it
through the ordinary commands rather than through a private hook.
"""

from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.lease import Lease
from leasewright.service.health import HealthService
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore
from leasewright.store.periods import PeriodStore

STAMP = "2026-01-01T09:00:00+02:00"
ACTOR = "trial"


def test_a_month_can_be_closed_and_read_back(periods: PeriodStore) -> None:
    event = periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01", note="signed off")
    assert event.month == "2026-01"
    assert periods.is_closed("2026-01")
    assert periods.closed_months() == ["2026-01"]


def test_closing_the_same_month_twice_is_refused(periods: PeriodStore) -> None:
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    with pytest.raises(RuleViolation) as caught:
        periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    assert "already closed" in str(caught.value)


def test_a_month_that_is_not_written_as_a_month_is_refused(periods: PeriodStore) -> None:
    for bad in ("2026-13", "2026-1", "January", ""):
        with pytest.raises(UnusableInput):
            periods.close(actor=ACTOR, occurred_at=STAMP, month=bad)


def test_reopening_needs_a_reason(periods: PeriodStore) -> None:
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    with pytest.raises(UnusableInput) as caught:
        periods.reopen(actor=ACTOR, occurred_at=STAMP, month="2026-01", reason="   ")
    assert "reason" in str(caught.value)


def test_reopening_twice_is_refused(periods: PeriodStore) -> None:
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    periods.reopen(actor=ACTOR, occurred_at=STAMP, month="2026-01", reason="credit note")
    with pytest.raises(RuleViolation) as caught:
        periods.reopen(actor=ACTOR, occurred_at=STAMP, month="2026-01", reason="again")
    assert "not closed" in str(caught.value)


def test_a_closed_month_is_open_again_after_a_reopen(periods: PeriodStore) -> None:
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    assert periods.is_closed("2026-01")
    periods.reopen(actor=ACTOR, occurred_at=STAMP, month="2026-01", reason="credit note")
    assert not periods.is_closed("2026-01")
    periods.assert_open(date(2026, 1, 15), what="a payment")


def test_a_payment_into_a_closed_month_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail, periods: PeriodStore
) -> None:
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    with pytest.raises(RuleViolation) as caught:
        PaymentStore(database, audit).record(
            actor=ACTOR,
            occurred_at="2026-02-02T09:00:00+02:00",
            lease_id=active_lease.id,
            received_on=date(2026, 1, 20),
            amount_cents=100_000,
        )
    assert "2026-01" in str(caught.value)
    assert "closed" in str(caught.value)


def test_a_payment_after_the_closed_month_still_lands(
    active_lease: Lease, database: Database, audit: AuditTrail, periods: PeriodStore
) -> None:
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    payment = PaymentStore(database, audit).record(
        actor=ACTOR,
        occurred_at="2026-02-02T09:00:00+02:00",
        lease_id=active_lease.id,
        received_on=date(2026, 2, 2),
        amount_cents=100_000,
    )
    assert payment.received_on == date(2026, 2, 2)


def test_an_adjustment_to_a_closed_invoice_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail, periods: PeriodStore
) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    store = InvoiceStore(database, audit)
    with pytest.raises(RuleViolation) as caught:
        store.adjust(
            record.id, amount_cents=-1000, reason="goodwill", actor=ACTOR, occurred_at=STAMP
        )
    assert "2026-01" in str(caught.value)
    corrected = store.adjust(
        record.id,
        amount_cents=-1000,
        reason="goodwill",
        actor=ACTOR,
        occurred_at="2026-02-02T09:00:00+02:00",
    )
    assert corrected.total_cents == 299_000


def test_reopening_lets_the_correction_through(
    active_lease: Lease, database: Database, audit: AuditTrail, periods: PeriodStore
) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    periods.reopen(
        actor=ACTOR,
        occurred_at="2026-02-02T09:00:00+02:00",
        month="2026-01",
        reason="missed credit",
    )
    corrected = InvoiceStore(database, audit).adjust(
        record.id,
        amount_cents=-1000,
        reason="goodwill",
        actor=ACTOR,
        occurred_at="2026-02-02T09:00:00+02:00",
    )
    assert corrected.total_cents == record.total_cents - 1000


def test_the_cli_closes_and_reopens_with_a_reason(database: Database) -> None:
    runner = CliRunner()
    closed = runner.invoke(
        main,
        ["--db", database.path, "--actor", ACTOR, "period", "close", "--month", "2026-01"],
    )
    assert closed.exit_code == 0, closed.output
    assert "2026-01" in closed.output

    reopened = runner.invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "period",
            "reopen",
            "--month",
            "2026-01",
            "--reason",
            "missed credit",
        ],
    )
    assert reopened.exit_code == 0, reopened.output

    listing = runner.invoke(main, ["--db", database.path, "--actor", ACTOR, "period", "list"])
    assert listing.exit_code == 0, listing.output
    assert "reopen" in listing.output


def test_the_cli_refuses_a_reopen_without_a_reason(database: Database) -> None:
    runner = CliRunner()
    runner.invoke(
        main, ["--db", database.path, "--actor", ACTOR, "period", "close", "--month", "2026-01"]
    )
    result = runner.invoke(
        main, ["--db", database.path, "--actor", ACTOR, "period", "reopen", "--month", "2026-01"]
    )
    assert result.exit_code != 0


def test_the_health_check_reports_a_posting_that_slipped_past_the_close(
    active_lease: Lease, database: Database, audit: AuditTrail, periods: PeriodStore
) -> None:
    """A row written after the close, dated inside it, is what the check exists for."""
    PaymentStore(database, audit).record(
        actor=ACTOR,
        occurred_at="2026-01-10T09:00:00+02:00",
        lease_id=active_lease.id,
        received_on=date(2026, 1, 5),
        amount_cents=50_000,
    )
    # Closing now stamps a time after that row, so the row predates the close and
    # is history; a row written afterwards is the one that must be reported.
    periods.close(actor=ACTOR, occurred_at="2026-01-11T09:00:00+02:00", month="2026-01")
    report = HealthService(database, audit).check()
    assert report.healthy

    database.execute(
        "INSERT INTO payments (lease_id, received_on, amount_cents, unapplied_cents, method, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (active_lease.id, "2026-01-20", 1000, 1000, "cash", "2026-01-12T09:00:00+02:00"),
    )
    slipped = HealthService(database, audit).check()
    assert not slipped.healthy
    assert any(check.name == "closed_periods" for check in slipped.failures)
