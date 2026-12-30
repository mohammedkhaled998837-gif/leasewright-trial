"""Renewals: exercising an option and creating the successor lease together."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation
from leasewright.models.enums import LeaseStatus, OptionKind
from leasewright.models.lease import Lease
from leasewright.service.renewals import RenewalService
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore

STAMP = "2026-01-01T09:00:00+02:00"
WINDOW = Period(date(2026, 7, 1), date(2026, 9, 30))


@pytest.fixture
def renewals(database: Database, audit: AuditTrail) -> RenewalService:
    return RenewalService(database, audit)


@pytest.fixture
def options(database: Database, audit: AuditTrail) -> OptionStore:
    return OptionStore(database, audit)


@pytest.fixture
def running(active_lease: Lease) -> Lease:
    return active_lease


def test_a_renewal_creates_the_successor_and_shortens_the_current_term(
    renewals: RenewalService,
    running: Lease,
    options: OptionStore,
    leases: LeaseStore,
) -> None:
    option = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=running.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    result = renewals.renew(
        lease_code=running.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
    )
    assert result.successor.start_date == date(2027, 1, 1)
    assert result.successor.base_rent_cents == 300_000
    assert result.successor.code == "L-1-R2027"
    assert leases.get(running.id).end_date == date(2026, 12, 31)
    assert options.get(option.id).status.value == "exercised"


def test_a_renewal_applies_the_agreed_bump(
    renewals: RenewalService, running: Lease, options: OptionStore
) -> None:
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=running.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    result = renewals.renew(
        lease_code=running.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        rent_bump_bp=500,
    )
    assert result.rent_cents == 315_000


def test_a_lease_without_a_renewal_option_cannot_be_renewed(
    renewals: RenewalService, running: Lease
) -> None:
    with pytest.raises(RuleViolation):
        renewals.renew(
            lease_code=running.code,
            on=date(2026, 7, 1),
            end_date=date(2027, 12, 31),
            actor="trial",
            occurred_at=STAMP,
        )


def test_an_ambiguous_option_set_must_be_named(
    renewals: RenewalService, running: Lease, options: OptionStore
) -> None:
    for window in (WINDOW, Period(date(2026, 10, 1), date(2026, 11, 30))):
        options.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=running.id,
            kind=OptionKind.RENEWAL,
            window=window,
            notice_days=10,
        )
    with pytest.raises(RuleViolation):
        renewals.renew(
            lease_code=running.code,
            on=date(2026, 7, 1),
            end_date=date(2027, 12, 31),
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_draft_lease_cannot_be_renewed(
    renewals: RenewalService, make_lease: Callable[..., Lease], options: OptionStore
) -> None:
    lease = make_lease()
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    with pytest.raises(RuleViolation):
        renewals.renew(
            lease_code=lease.code,
            on=date(2026, 7, 1),
            end_date=date(2027, 12, 31),
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_new_term_that_ends_before_it_starts_is_refused(
    renewals: RenewalService, running: Lease, options: OptionStore
) -> None:
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=running.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    with pytest.raises(RuleViolation):
        renewals.renew(
            lease_code=running.code,
            on=date(2026, 7, 1),
            end_date=date(2026, 12, 31),
            actor="trial",
            occurred_at=STAMP,
        )


def test_renewing_an_open_ended_lease_is_refused(
    renewals: RenewalService,
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    options: OptionStore,
) -> None:
    lease = make_lease(end_date=None)
    leases.set_status(lease.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    with pytest.raises(RuleViolation):
        renewals.renew(
            lease_code=lease.code,
            on=date(2026, 7, 1),
            end_date=date(2027, 12, 31),
            actor="trial",
            occurred_at=STAMP,
        )


def test_the_overlap_check_still_applies_to_the_successor(
    renewals: RenewalService,
    running: Lease,
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    options: OptionStore,
    portfolio: dict[str, int],
) -> None:
    blocked = make_lease(
        code="L-2",
        unit_id=portfolio["unit_a"],
        start_date=date(2027, 1, 1),
        end_date=date(2027, 12, 31),
    )
    leases.set_status(blocked.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=running.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    with pytest.raises(Conflict):
        renewals.renew(
            lease_code=running.code,
            on=date(2026, 7, 1),
            end_date=date(2027, 12, 31),
            actor="trial",
            occurred_at=STAMP,
        )
