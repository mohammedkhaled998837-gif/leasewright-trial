"""A unit is let to one tenant at a time, whichever door the lease came through.

Overlap was checked when a lease was created and only against running leases, so two
drafts on one unit were both accepted at creation and both activated afterwards: the unit
was let twice, and every rent roll, CAM allocation and occupancy figure after that counted
the same space for two tenants.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.errors import Conflict
from leasewright.models.lease import Lease
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"


def test_activation_refuses_one_shared_day_but_allows_the_next_day(
    make_lease: Callable[..., Lease], leases: LeaseStore
) -> None:
    first = make_lease(code="OUT", end_date=date(2026, 6, 14))
    clash = make_lease(code="CLASH", start_date=date(2026, 6, 14))
    next_day = make_lease(code="IN", start_date=date(2026, 6, 15))
    leases.set_status(first.id, "active", actor="office", occurred_at=STAMP)
    with pytest.raises(Conflict, match="OUT"):
        leases.set_status(clash.id, "active", actor="office", occurred_at=STAMP)
    assert leases.get(clash.id).status.value == "draft"
    activated = leases.set_status(next_day.id, "active", actor="office", occurred_at=STAMP)
    assert activated.status.value == "active"


def test_a_terminated_lease_keeps_the_unit_through_its_last_day(
    make_lease: Callable[..., Lease], leases: LeaseStore
) -> None:
    first = make_lease(code="OUT")
    clash = make_lease(code="CLASH", start_date=date(2026, 3, 10))
    next_day = make_lease(code="IN", start_date=date(2026, 3, 16))
    leases.set_status(first.id, "active", actor="office", occurred_at=STAMP)
    leases.terminate(
        first.id,
        terminated_on=date(2026, 3, 15),
        reason="moved",
        actor="office",
        occurred_at=STAMP,
    )
    with pytest.raises(Conflict, match="OUT"):
        leases.set_status(clash.id, "active", actor="office", occurred_at=STAMP)
    activated = leases.set_status(next_day.id, "active", actor="office", occurred_at=STAMP)
    assert activated.status.value == "active"


def test_two_drafts_on_one_unit_cannot_both_be_activated(
    make_lease: Callable[..., Lease], leases: LeaseStore
) -> None:
    first = make_lease(code="L-1")
    second = make_lease(code="L-2")
    leases.set_status(first.id, "active", actor="trial", occurred_at=STAMP)
    with pytest.raises(Conflict) as caught:
        leases.set_status(second.id, "active", actor="trial", occurred_at=STAMP)
    assert caught.value.details.get("lease_code") == "L-1"
    assert leases.by_code("L-2").status.value == "draft"


def test_a_draft_that_starts_after_the_running_term_activates(
    make_lease: Callable[..., Lease], leases: LeaseStore
) -> None:
    first = make_lease(code="L-1", end_date=date(2026, 6, 30))
    later = make_lease(code="L-2", start_date=date(2026, 7, 1), end_date=date(2026, 12, 31))
    leases.set_status(first.id, "active", actor="trial", occurred_at=STAMP)
    activated = leases.set_status(later.id, "active", actor="trial", occurred_at=STAMP)
    assert activated.status.value == "active"


def test_a_holdover_is_not_refused_for_overlapping_its_successor(
    make_lease: Callable[..., Lease], leases: LeaseStore
) -> None:
    """A tenant staying past the end while the successor lease is signed is the point."""
    running = make_lease(code="L-1", end_date=date(2026, 6, 30))
    leases.set_status(running.id, "active", actor="trial", occurred_at=STAMP)
    successor = make_lease(code="L-2", start_date=date(2026, 7, 1), end_date=date(2027, 6, 30))
    leases.set_status(successor.id, "active", actor="trial", occurred_at=STAMP)
    held = leases.set_status(running.id, "holdover", actor="trial", occurred_at=STAMP)
    assert held.status.value == "holdover"
