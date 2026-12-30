"""Leases ending soon: the window, the notice deadline, and the open option."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.models.lease import Lease
from leasewright.service.expiring import ExpiringService
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def test_a_lease_ending_inside_the_window_is_listed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    rows = ExpiringService(database, audit).expiring(as_of=date(2026, 1, 1), within_days=365)
    assert [row.lease_code for row in rows] == [active_lease.code]
    assert rows[0].end_date == date(2026, 12, 31)
    assert rows[0].days_left == 364


def test_the_notice_deadline_is_the_end_date_less_the_notice(
    make_lease: Callable[..., Lease], database: Database, audit: AuditTrail
) -> None:
    created = make_lease(code="L-9", notice_days=30)
    LeaseStore(database, audit).set_status(created.id, "active", actor=ACTOR, occurred_at=STAMP)
    rows = ExpiringService(database, audit).expiring(as_of=date(2026, 1, 1), within_days=365)
    row = next(item for item in rows if item.lease_code == "L-9")
    assert row.notice_deadline == date(2026, 12, 1)


def test_a_lease_outside_the_window_is_left_out(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    rows = ExpiringService(database, audit).expiring(as_of=date(2026, 1, 1), within_days=30)
    assert rows == []


def test_a_lease_without_an_end_date_is_never_expiring(
    make_lease: Callable[..., Lease], database: Database, audit: AuditTrail
) -> None:
    created = make_lease(code="L-OPEN", end_date=None)
    LeaseStore(database, audit).set_status(created.id, "active", actor=ACTOR, occurred_at=STAMP)
    rows = ExpiringService(database, audit).expiring(as_of=date(2026, 1, 1), within_days=3650)
    assert all(row.lease_code != "L-OPEN" for row in rows)


def test_an_open_option_is_reported_and_a_lease_without_one_needs_action(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    rows = ExpiringService(database, audit).expiring(as_of=date(2026, 1, 1), within_days=365)
    assert rows[0].open_options == 0
    assert rows[0].needs_action


def test_the_window_must_be_at_least_a_day(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(UnusableInput):
        ExpiringService(database, audit).expiring(as_of=date(2026, 1, 1), within_days=0)


def test_the_cli_lists_the_lease_and_says_when_nothing_ends(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    listed = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "report",
            "expiring",
            "--as-of",
            "2026-01-01",
            "--within-days",
            "365",
        ],
    )
    assert listed.exit_code == 0, listed.output
    assert active_lease.code in listed.output
    assert "notice by" in listed.output

    empty = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "report",
            "expiring",
            "--as-of",
            "2026-01-01",
            "--within-days",
            "5",
        ],
    )
    assert empty.exit_code == 0, empty.output
    assert "nothing ending" in empty.output
