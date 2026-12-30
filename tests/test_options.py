"""Lease options: windows, notice deadlines, exercise, lapse and the horizon report."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.domain.options import (
    Option,
    check_exercise,
    days_to_decide,
    is_expiring,
)
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.enums import LeaseStatus, OptionKind, OptionStatus
from leasewright.models.lease import Lease
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore

STAMP = "2026-01-01T09:00:00+02:00"
WINDOW = Period(date(2026, 7, 1), date(2026, 9, 30))


def option(**overrides: object) -> Option:
    payload = {
        "id": 1,
        "lease_id": 1,
        "kind": OptionKind.RENEWAL,
        "window": WINDOW,
        "notice_days": 90,
        "status": OptionStatus.OPEN,
        "exercised_on": None,
    }
    payload.update(overrides)
    return Option(**payload)  # type: ignore[arg-type]


@pytest.fixture
def options(database: Database, audit: AuditTrail) -> OptionStore:
    return OptionStore(database, audit)


def test_the_notice_deadline_is_the_window_end_minus_the_notice() -> None:
    assert option().notice_deadline == date(2026, 7, 2)


def test_an_option_is_open_until_its_deadline() -> None:
    assert option().state_on(date(2026, 7, 2)) is OptionStatus.OPEN
    assert option().state_on(date(2026, 7, 3)) is OptionStatus.LAPSED


def test_an_exercised_option_stays_exercised() -> None:
    exercised = option(status=OptionStatus.EXERCISED, exercised_on=date(2026, 7, 1))
    assert exercised.state_on(date(2030, 1, 1)) is OptionStatus.EXERCISED


def test_exercising_before_the_window_opens_is_refused() -> None:
    with pytest.raises(RuleViolation):
        check_exercise(option(), on=date(2026, 6, 30))


def test_exercising_after_the_deadline_is_refused() -> None:
    with pytest.raises(RuleViolation) as caught:
        check_exercise(option(), on=date(2026, 7, 3))
    assert caught.value.details["notice_deadline"] == "2026-07-02"


def test_exercising_twice_is_refused() -> None:
    exercised = option(status=OptionStatus.EXERCISED, exercised_on=date(2026, 7, 1))
    with pytest.raises(RuleViolation):
        check_exercise(exercised, on=date(2026, 7, 2))


def test_days_to_decide_counts_down_and_goes_negative() -> None:
    assert days_to_decide(option(), today=date(2026, 7, 1)) == 1
    assert days_to_decide(option(), today=date(2026, 7, 5)) == -3


def test_the_horizon_includes_only_open_options_inside_it() -> None:
    assert is_expiring(option(), today=date(2026, 7, 1), within_days=10)
    assert not is_expiring(option(), today=date(2026, 7, 1), within_days=0)
    assert not is_expiring(option(), today=date(2026, 8, 1), within_days=10)


def test_a_negative_horizon_is_refused() -> None:
    with pytest.raises(UnusableInput):
        is_expiring(option(), today=date(2026, 7, 1), within_days=-1)


def test_an_option_is_stored_and_read_back(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    record = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    assert record.status is OptionStatus.OPEN
    assert options.for_lease(lease.id)[0].id == record.id
    assert options.get(record.id).as_option().notice_deadline == date(2026, 7, 2)


def test_an_option_needs_a_real_lease(options: OptionStore) -> None:
    with pytest.raises(NotFound):
        options.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=999,
            kind=OptionKind.RENEWAL,
            window=WINDOW,
        )


def test_a_notice_period_longer_than_the_window_is_refused(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    with pytest.raises(UnusableInput):
        options.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=lease.id,
            kind=OptionKind.RENEWAL,
            window=Period(date(2026, 7, 1), date(2026, 7, 10)),
            notice_days=90,
        )


def test_exercising_is_audited(
    options: OptionStore, make_lease: Callable[..., Lease], audit: AuditTrail
) -> None:
    lease = make_lease()
    record = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    exercised = options.exercise(record.id, on=date(2026, 7, 1), actor="trial", occurred_at=STAMP)
    assert exercised.status is OptionStatus.EXERCISED
    assert exercised.exercised_on == date(2026, 7, 1)
    assert [entry.action for entry in audit.history("lease", lease.id)] == [
        "lease.create",
        "lease.option.add",
        "lease.option.exercise",
    ]


def test_an_option_cannot_be_exercised_after_it_lapsed(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    record = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    with pytest.raises(RuleViolation):
        options.exercise(record.id, on=date(2026, 8, 1), actor="trial", occurred_at=STAMP)


def test_lapsing_requires_a_passed_deadline(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    record = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    with pytest.raises(RuleViolation):
        options.lapse(record.id, today=date(2026, 7, 1), actor="trial", occurred_at=STAMP)
    lapsed = options.lapse(record.id, today=date(2026, 7, 10), actor="trial", occurred_at=STAMP)
    assert lapsed.status is OptionStatus.LAPSED
    with pytest.raises(Conflict):
        options.lapse(record.id, today=date(2026, 7, 10), actor="trial", occurred_at=STAMP)


def test_expiring_lists_open_options_on_running_leases(
    options: OptionStore,
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
) -> None:
    lease = make_lease()
    leases.set_status(lease.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    found = options.expiring(today=date(2026, 7, 1), within_days=5)
    assert len(found) == 1
    assert found[0][1] == 1


def test_expiring_ignores_a_lease_that_is_not_running(
    options: OptionStore, make_lease: Callable[..., Lease]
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
    assert options.expiring(today=date(2026, 7, 1), within_days=5) == []


def test_a_window_that_closed_before_the_term_is_still_recorded(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    """A successor lease carries the window its predecessor was decided on, so it is kept."""
    lease = make_lease()
    record = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=Period(date(2025, 7, 1), date(2025, 9, 30)),
    )
    assert record.window_end == date(2025, 9, 30)


def test_an_option_window_that_opens_after_the_lease_ends_is_refused(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    """A window that opens after the term is over belongs to a different agreement."""
    lease = make_lease()
    with pytest.raises(RuleViolation):
        options.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=lease.id,
            kind=OptionKind.RENEWAL,
            window=Period(date(2027, 1, 1), date(2027, 3, 31)),
        )


def test_a_second_window_of_the_same_kind_on_the_same_days_is_refused(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    """One right written twice would read as a second renewal the lease never granted."""
    lease = make_lease()
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
    )
    with pytest.raises(Conflict):
        options.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=lease.id,
            kind=OptionKind.RENEWAL,
            window=Period(date(2026, 8, 1), date(2026, 12, 31)),
        )


def test_a_second_window_of_another_kind_is_allowed(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    """A purchase option beside a renewal option is two rights, not one written twice."""
    lease = make_lease()
    options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
    )
    record = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.PURCHASE,
        window=WINDOW,
    )
    assert record.kind is OptionKind.PURCHASE


def test_an_exercised_option_leaves_the_days_free_for_the_next_window(
    options: OptionStore, make_lease: Callable[..., Lease]
) -> None:
    """An exercised option is history; the next term may be granted the same days again."""
    lease = make_lease()
    first = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
    )
    options.exercise(first.id, on=date(2026, 7, 1), actor="trial", occurred_at=STAMP)
    second = options.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
    )
    assert second.id != first.id
