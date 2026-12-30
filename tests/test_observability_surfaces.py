"""The counters, the error journal and the Sentry hook: each one has a reader."""

from __future__ import annotations

from datetime import date

import pytest
import sentry_sdk
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.error_journal import ErrorJournal
from leasewright.metrics import INVOICES_GENERATED, Counters
from leasewright.observability import capture_exception, init_error_tracking
from leasewright.service.health import HealthService

STAMP = "2026-01-01T09:00:00+02:00"


def test_a_counter_moves_once_per_action_and_reads_back(
    database: Database, audit: AuditTrail
) -> None:
    counters = Counters(database, audit)
    with database.transaction():
        counters.bump(INVOICES_GENERATED, occurred_at=STAMP)
        counters.bump(INVOICES_GENERATED, occurred_at=STAMP)
    values = counters.all()
    assert [(item.name, item.value) for item in values] == [(INVOICES_GENERATED, 2)]
    assert "leasewright_invoices_generated_total 2" in counters.exposition()


def test_the_metrics_command_reads_the_counters(database: Database, audit: AuditTrail) -> None:
    with database.transaction():
        Counters(database, audit).bump(INVOICES_GENERATED, occurred_at=STAMP)
    result = CliRunner().invoke(main, ["--db", database.path, "admin", "metrics"])
    assert result.exit_code == 0, result.output
    assert "leasewright_invoices_generated_total" in result.output
    prometheus = CliRunner().invoke(
        main, ["--db", database.path, "admin", "metrics", "--format", "prometheus"]
    )
    assert prometheus.exit_code == 0
    assert "# TYPE leasewright_invoices_generated_total counter" in prometheus.output


def test_a_recorded_error_fails_the_nightly_check(database: Database, audit: AuditTrail) -> None:
    journal = ErrorJournal(database, audit)
    journal.record(
        occurred_at=f"{date.today().isoformat()}T09:00:00+00:00",
        command="invoice generate-all",
        error_code="KeyError",
        message="boom",
    )
    report = HealthService(database, audit).check(today=date.today())
    assert [check.name for check in report.failures] == ["errors"]
    listed = CliRunner().invoke(main, ["--db", database.path, "admin", "errors"])
    assert listed.exit_code == 0
    assert "boom" in listed.output


def test_error_tracking_stays_off_without_a_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LEASEWRIGHT_SENTRY_DSN", raising=False)
    assert init_error_tracking() is False


def test_error_tracking_uses_the_dsn_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fake transport keeps the SDK's own delivery out of the test."""
    sent: list[object] = []

    class FakeTransport(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope: object) -> None:
            sent.append(envelope)

    monkeypatch.setenv("LEASEWRIGHT_SENTRY_DSN", "https://key@example.invalid/1")
    assert init_error_tracking(transport=FakeTransport()) is True
    capture_exception(RuntimeError("reported"))
    sentry_sdk.flush(timeout=2)
    assert sent, "the transport should have received the error envelope"
