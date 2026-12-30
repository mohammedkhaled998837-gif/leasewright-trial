"""Backup, restore and the reports, including the paths that refuse."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.db.migrations import apply_migrations, current_version
from leasewright.errors import EnvironmentProblem, RuleViolation, UnusableInput
from leasewright.models.enums import EscalationKind, InvoiceStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.service.backup import backup, restore, schema_version_of, verify
from leasewright.service.invoicing import InvoiceService
from leasewright.service.reports import ReportService
from leasewright.store.billing import InvoiceStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"


def test_backup_writes_a_private_file(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "copy.db"
    written = backup(database, target)
    assert written == target
    if os.name != "nt":  # Windows has no owner-only mode bits
        assert target.stat().st_mode & 0o777 == 0o600
    assert verify(target) == current_version(database)


def test_backup_refuses_to_overwrite(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "copy.db"
    backup(database, target)
    with pytest.raises(UnusableInput):
        backup(database, target)


def test_backup_needs_a_real_directory(database: Database, tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem):
        backup(database, tmp_path / "absent" / "copy.db")


def test_verify_refuses_a_file_that_is_not_a_database(tmp_path: Path) -> None:
    path = tmp_path / "not-a.db"
    path.write_text("this is not sqlite", encoding="utf-8")
    with pytest.raises(EnvironmentProblem):
        verify(path)


def test_verify_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentProblem):
        verify(tmp_path / "absent.db")


def test_restore_replaces_the_database_and_keeps_the_old_one(
    database: Database, tmp_path: Path
) -> None:
    target = tmp_path / "copy.db"
    backup(database, target)
    live = tmp_path / "live.db"
    live.write_bytes(Path(database.path).read_bytes())
    written, version = restore(target, live)
    assert written == live
    with Database.open(live) as restored:
        assert version == current_version(restored)
    assert (live.parent / (live.name + ".pre-restore")).exists()


def test_restore_refuses_to_clobber_the_pre_restore_copy(
    database: Database, tmp_path: Path
) -> None:
    target = tmp_path / "copy.db"
    backup(database, target)
    live = tmp_path / "live.db"
    live.write_bytes(Path(database.path).read_bytes())
    restore(target, live)
    with pytest.raises(UnusableInput):
        restore(target, live)


def test_schema_version_is_reported(database: Database) -> None:
    assert schema_version_of(database) == current_version(database)


def test_occupancy_counts_only_running_leases(active_lease: Lease, database: Database) -> None:
    rows = ReportService(database, AuditTrail(database)).occupancy(as_of=date(2026, 2, 1))
    assert len(rows) == 1
    assert rows[0].units == 2
    assert rows[0].occupied_units == 1
    assert rows[0].occupied_area_milli_sqm == 100_000
    assert rows[0].contracted_rent_cents == 300_000


def test_occupancy_is_empty_without_a_running_lease(database: Database) -> None:
    rows = ReportService(database, AuditTrail(database)).occupancy(as_of=date(2026, 2, 1))
    assert rows == []


def test_rent_roll_skips_a_lease_outside_the_report_date(
    make_lease: Callable[..., Lease], database: Database
) -> None:
    lease = make_lease()
    LeaseStore(database, AuditTrail(database)).set_status(
        lease.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP
    )
    rows = ReportService(database, AuditTrail(database)).rent_roll(as_of=date(2030, 1, 1))
    assert rows == []


def test_aging_reports_nothing_when_all_invoices_are_paid(
    active_lease: Lease, database: Database, portfolio: dict[str, int]
) -> None:
    audit = AuditTrail(database)
    service = InvoiceService(database, audit)
    invoice = service.generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).set_status(
        invoice.id, InvoiceStatus.PAID, actor="trial", occurred_at=STAMP
    )
    assert ReportService(database, audit).aging(as_of=date(2026, 6, 1)) == []


def test_forecast_lists_the_escalation_with_both_rents(
    active_lease: Lease, database: Database, escalations: EscalationStore
) -> None:
    escalations.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        effective_date=date(2026, 7, 1),
        kind=EscalationKind.FIXED_PERCENT,
        percent_bp=300,
    )
    rows = ReportService(database, AuditTrail(database)).escalation_forecast(
        as_of=date(2026, 1, 1), months=12
    )
    assert [(row.current_rent_cents, row.new_rent_cents) for row in rows] == [(300_000, 309_000)]


def test_forecast_is_empty_when_nothing_is_due(database: Database) -> None:
    assert (
        ReportService(database, AuditTrail(database)).escalation_forecast(as_of=date(2026, 1, 1))
        == []
    )


def test_generate_all_skips_a_lease_that_is_not_running(
    make_lease: Callable[..., Lease], database: Database
) -> None:
    make_lease()
    result = InvoiceService(database, AuditTrail(database)).generate_portfolio(
        day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    assert result.invoices == ()
    assert result.failures == ()


def test_generate_for_a_draft_lease_is_refused(
    make_lease: Callable[..., Lease], database: Database
) -> None:

    lease = make_lease()
    with pytest.raises(RuleViolation):
        InvoiceService(database, AuditTrail(database)).generate_for_lease(
            lease_code=lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
        )


def test_expire_sweep_moves_only_ended_leases(
    make_lease: Callable[..., Lease], database: Database
) -> None:
    audit = AuditTrail(database)
    store = LeaseStore(database, audit)
    ended = make_lease(code="L-OLD", end_date=date(2026, 3, 31))
    running = make_lease(code="L-NEW", unit_id=2, end_date=date(2026, 12, 31))
    store.set_status(ended.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    store.set_status(running.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    expired = store.expire_due(today=date(2026, 4, 1), actor="trial", occurred_at=STAMP)
    assert [lease.code for lease in expired] == ["L-OLD"]
    assert store.by_code("L-NEW").status is LeaseStatus.ACTIVE


def test_terminate_records_the_reason(active_lease: Lease, database: Database) -> None:
    audit = AuditTrail(database)
    store = LeaseStore(database, audit)
    terminated = store.terminate(
        active_lease.id,
        terminated_on=active_lease.start_date + timedelta(days=30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )
    assert terminated.status is LeaseStatus.TERMINATED
    assert terminated.termination_reason == "tenant relocated"
    assert [entry.action for entry in audit.history("lease", active_lease.id)][
        -1
    ] == "lease.terminate"


def test_migrations_apply_to_a_fresh_file(tmp_path: Path) -> None:
    database = Database.open(tmp_path / "fresh.db")
    try:
        assert apply_migrations(database) == current_version(database)
    finally:
        database.close()


def test_failed_install_preserves_live_database_and_allows_retry(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = backup(database, tmp_path / "backup.db")
    live = tmp_path / "data" / "live.db"
    live.parent.mkdir()
    with Database.open(live) as old:
        old.execute("CREATE TABLE original (id INTEGER)")
    before = live.read_bytes()
    files = set(live.parent.iterdir())
    replace = os.replace

    def fail_install(src: Path, dst: Path) -> None:
        if dst == live and src != live.parent / "live.db.pre-restore":
            raise PermissionError("installation failed")
        replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_install)
        with pytest.raises(PermissionError, match="installation failed"):
            restore(source, live)
    assert live.read_bytes() == before
    assert set(live.parent.iterdir()) == files
    restore(source, live)
    assert (live.parent / "live.db.pre-restore").read_bytes() == before
    assert verify(live) == verify(source)
