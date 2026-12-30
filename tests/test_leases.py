"""Lease storage, the state machine and the derived rent schedule."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import ProrationBasis
from leasewright.db.connection import Database
from leasewright.domain.escalations import build_schedule, rent_on, steps_within
from leasewright.domain.leases import (
    ALLOWED_TRANSITIONS,
    TransitionRequest,
    check_termination,
    check_transition,
    next_status_for_expiry,
)
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.enums import EscalationKind, Frequency, LeaseStatus
from leasewright.models.lease import Escalation, Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.lease_terms import EscalationStore, LeaseChargeStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"


@pytest.fixture
def seeded(portfolio: dict[str, int]) -> dict[str, int]:
    """Alias kept so lease tests read naturally."""
    return portfolio


def make_lease(leases: LeaseStore, seeded: dict[str, int], **overrides: object) -> Lease:
    """Create a lease on the seeded portfolio, overriding whatever a test needs."""
    payload: dict[str, object] = {
        "actor": "trial",
        "occurred_at": STAMP,
        "code": "L-1",
        "unit_id": seeded["unit_a"],
        "party_id": seeded["party"],
        "start_date": date(2026, 1, 1),
        "end_date": date(2026, 12, 31),
        "base_rent_cents": 300_000,
        "proration_basis": ProrationBasis.ACTUAL_ACTUAL,
    }
    payload.update(overrides)
    return leases.create(**payload)  # type: ignore[arg-type]


def test_a_new_lease_is_a_draft(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    assert created.status is LeaseStatus.DRAFT
    assert created.code == "L-1"


def test_a_lease_needs_a_real_unit_and_party(leases: LeaseStore, seeded: dict[str, int]) -> None:
    with pytest.raises(NotFound):
        make_lease(leases, seeded, unit_id=999)
    with pytest.raises(NotFound):
        make_lease(leases, seeded, party_id=999)


def test_a_lease_refuses_an_impossible_term(leases: LeaseStore, seeded: dict[str, int]) -> None:
    with pytest.raises(UnusableInput):
        make_lease(leases, seeded, end_date=date(2025, 12, 31))


def test_a_lease_refuses_a_negative_rent(leases: LeaseStore, seeded: dict[str, int]) -> None:
    with pytest.raises(UnusableInput):
        make_lease(leases, seeded, base_rent_cents=-1)


def test_an_active_lease_blocks_a_second_one_on_the_same_unit(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    first = make_lease(leases, seeded)
    leases.set_status(first.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    with pytest.raises(Conflict) as caught:
        make_lease(leases, seeded, code="L-2")
    assert caught.value.details["lease_code"] == "L-1"


def test_a_second_draft_does_not_block(leases: LeaseStore, seeded: dict[str, int]) -> None:
    make_lease(leases, seeded)
    second = make_lease(leases, seeded, code="L-2")
    assert second.status is LeaseStatus.DRAFT


def test_non_overlapping_terms_are_allowed(leases: LeaseStore, seeded: dict[str, int]) -> None:
    first = make_lease(leases, seeded)
    leases.set_status(first.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    second = make_lease(
        leases,
        seeded,
        code="L-2",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 12, 31),
    )
    assert second.code == "L-2"


def test_an_open_ended_lease_blocks_everything_after_it(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    first = make_lease(leases, seeded, end_date=None)
    leases.set_status(first.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    with pytest.raises(Conflict):
        make_lease(
            leases,
            seeded,
            code="L-2",
            start_date=date(2028, 1, 1),
            end_date=date(2028, 12, 31),
        )


def test_draft_activates_once(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    active = leases.set_status(created.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    assert active.status is LeaseStatus.ACTIVE
    with pytest.raises(RuleViolation):
        check_transition(TransitionRequest(active, LeaseStatus.ACTIVE, date(2026, 1, 1)))


def test_state_machine_refuses_a_skipped_state(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    with pytest.raises(RuleViolation) as caught:
        check_transition(TransitionRequest(created, LeaseStatus.TERMINATED, date(2026, 1, 1)))
    assert caught.value.details["current"] == "draft"
    assert caught.value.details["attempted"] == "terminated"


def test_a_lease_that_already_ended_cannot_be_activated(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded, start_date=date(2026, 1, 1), end_date=date(2026, 6, 30))
    with pytest.raises(RuleViolation):
        check_transition(TransitionRequest(created, LeaseStatus.ACTIVE, date(2026, 7, 1)))


def test_holdover_needs_an_ended_term(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    active = leases.set_status(created.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    with pytest.raises(RuleViolation):
        check_transition(TransitionRequest(active, LeaseStatus.HOLDOVER, date(2026, 6, 1)))
    check_transition(TransitionRequest(active, LeaseStatus.HOLDOVER, date(2027, 1, 5)))


def test_an_open_ended_lease_never_holds_over_or_expires(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded, end_date=None)
    active = leases.set_status(created.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    with pytest.raises(RuleViolation):
        check_transition(TransitionRequest(active, LeaseStatus.HOLDOVER, date(2030, 1, 1)))
    with pytest.raises(RuleViolation):
        check_transition(TransitionRequest(active, LeaseStatus.EXPIRED, date(2030, 1, 1)))
    assert next_status_for_expiry(active, date(2030, 1, 1)) is None


def test_termination_must_land_inside_the_term(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    with pytest.raises(RuleViolation):
        check_termination(created, date(2025, 12, 31))
    with pytest.raises(RuleViolation):
        check_termination(created, date(2027, 1, 1))
    check_termination(created, date(2026, 5, 31))


def test_terminated_lease_cannot_be_terminated_again(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    terminated = leases.set_status(
        created.id, LeaseStatus.TERMINATED, actor="trial", occurred_at=STAMP
    )
    with pytest.raises(RuleViolation):
        check_termination(terminated, date(2026, 5, 31))


def test_expiry_sweep_only_touches_ended_leases(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded, end_date=date(2026, 3, 31))
    active = leases.set_status(created.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    assert next_status_for_expiry(active, date(2026, 3, 31)) is None
    assert next_status_for_expiry(active, date(2026, 4, 1)) is LeaseStatus.EXPIRED


def test_every_state_has_a_transition_entry() -> None:
    assert set(ALLOWED_TRANSITIONS) == set(LeaseStatus)


def test_list_filters_by_status_and_unit(leases: LeaseStore, seeded: dict[str, int]) -> None:
    first = make_lease(leases, seeded)
    leases.set_status(first.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    make_lease(leases, seeded, code="L-2", unit_id=seeded["unit_b"])
    assert [lease.code for lease in leases.all(status=LeaseStatus.ACTIVE)] == ["L-1"]
    assert [lease.code for lease in leases.all(unit_id=seeded["unit_b"])] == ["L-2"]


def test_lease_update_refuses_an_unknown_field(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    with pytest.raises(UnusableInput):
        leases.update(created.id, {"status": "active"}, actor="trial", occurred_at=STAMP)


def test_lease_update_can_move_the_end_date(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    updated = leases.update(
        created.id, {"end_date": date(2027, 6, 30)}, actor="trial", occurred_at=STAMP
    )
    assert updated.end_date == date(2027, 6, 30)


def test_escalation_shape_is_validated(
    database: Database, audit: AuditTrail, leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    store = EscalationStore(database, audit)
    with pytest.raises(UnusableInput):
        store.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=created.id,
            effective_date=date(2027, 1, 1),
            kind=EscalationKind.FIXED_PERCENT,
        )
    with pytest.raises(UnusableInput):
        store.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=created.id,
            effective_date=date(2027, 1, 1),
            kind=EscalationKind.CPI,
            percent_bp=300,
        )


def test_escalation_needs_a_lease(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(NotFound):
        EscalationStore(database, audit).add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=999,
            effective_date=date(2027, 1, 1),
            kind=EscalationKind.FIXED_PERCENT,
            percent_bp=300,
        )


def test_schedule_applies_percent_steps(
    database: Database, audit: AuditTrail, leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    store = EscalationStore(database, audit)
    store.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=created.id,
        effective_date=date(2027, 1, 1),
        kind=EscalationKind.FIXED_PERCENT,
        percent_bp=300,
    )
    schedule = build_schedule(
        lease_code=created.code,
        start_date=created.start_date,
        base_rent_cents=created.base_rent_cents,
        escalations=store.all(created.id),
        term_end=date(2027, 12, 31),
    )
    assert [(step.start, step.amount_cents) for step in schedule] == [
        (date(2026, 1, 1), 300_000),
        (date(2027, 1, 1), 309_000),
    ]
    assert schedule[0].end == date(2026, 12, 31)
    assert rent_on(schedule, date(2027, 5, 1)) == 309_000


def test_schedule_applies_fixed_amount_steps(
    database: Database, audit: AuditTrail, leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    EscalationStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=created.id,
        effective_date=date(2026, 7, 1),
        kind=EscalationKind.FIXED_AMOUNT,
        amount_cents=25_000,
    )
    schedule = build_schedule(
        lease_code=created.code,
        start_date=created.start_date,
        base_rent_cents=created.base_rent_cents,
        escalations=EscalationStore(database, audit).all(created.id),
        term_end=None,
    )
    assert rent_on(schedule, date(2026, 8, 1)) == 325_000


def test_cpi_step_respects_floor_and_cap(
    database: Database, audit: AuditTrail, leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    store = EscalationStore(database, audit)
    store.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=created.id,
        effective_date=date(2027, 1, 1),
        kind=EscalationKind.CPI,
        floor_bp=200,
        cap_bp=500,
    )
    schedule = build_schedule(
        lease_code=created.code,
        start_date=created.start_date,
        base_rent_cents=created.base_rent_cents,
        escalations=store.all(created.id),
        term_end=None,
        cpi_readings={date(2027, 1, 1): 900},
    )
    assert rent_on(schedule, date(2027, 2, 1)) == 315_000


def test_a_cpi_step_without_a_reading_is_refused(
    database: Database, audit: AuditTrail, leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    store = EscalationStore(database, audit)
    store.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=created.id,
        effective_date=date(2027, 1, 1),
        kind=EscalationKind.CPI,
    )
    with pytest.raises(RuleViolation):
        build_schedule(
            lease_code=created.code,
            start_date=created.start_date,
            base_rent_cents=created.base_rent_cents,
            escalations=store.all(created.id),
            term_end=None,
        )


def test_an_escalation_before_the_start_is_refused() -> None:
    step = Escalation(
        id=1,
        lease_id=1,
        effective_date=date(2025, 1, 1),
        kind=EscalationKind.FIXED_PERCENT,
        percent_bp=100,
        amount_cents=None,
        floor_bp=None,
        cap_bp=None,
        note=None,
        created_at=STAMP,
    )
    with pytest.raises(RuleViolation):
        build_schedule(
            lease_code="L-1",
            start_date=date(2026, 1, 1),
            base_rent_cents=100_000,
            escalations=[step],
            term_end=None,
        )


def test_rent_lookup_outside_the_schedule_is_refused(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    schedule = build_schedule(
        lease_code=created.code,
        start_date=created.start_date,
        base_rent_cents=created.base_rent_cents,
        escalations=[],
        term_end=created.end_date,
    )
    with pytest.raises(RuleViolation):
        rent_on(schedule, created.start_date - timedelta(days=1))


def test_steps_within_clips_to_the_range(leases: LeaseStore, seeded: dict[str, int]) -> None:
    created = make_lease(leases, seeded)
    schedule = build_schedule(
        lease_code=created.code,
        start_date=created.start_date,
        base_rent_cents=created.base_rent_cents,
        escalations=[],
        term_end=None,
    )
    clipped = steps_within(schedule, date(2026, 3, 1), date(2026, 3, 31))
    assert [(step.start, step.end) for step in clipped] == [(date(2026, 3, 1), date(2026, 3, 31))]


def test_lease_charges_are_validated_and_listed(
    database: Database, audit: AuditTrail, leases: LeaseStore, seeded: dict[str, int]
) -> None:
    created = make_lease(leases, seeded)
    charges = LeaseChargeStore(database, audit)
    with pytest.raises(UnusableInput):
        charges.add(
            actor="trial",
            occurred_at=STAMP,
            lease_id=created.id,
            charge_code_id=seeded["cam"],
            amount_cents=-5,
            frequency=Frequency.MONTHLY,
            start_date=date(2026, 1, 1),
        )
    charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=created.id,
        charge_code_id=seeded["cam"],
        amount_cents=15_000,
        frequency=Frequency.MONTHLY,
        start_date=date(2026, 1, 1),
    )
    assert [charge.amount_cents for charge in charges.all(created.id)] == [15_000]


def test_an_update_refuses_a_negative_deposit(
    leases: LeaseStore, make_lease: Callable[..., Lease]
) -> None:
    """Creation refuses a negative deposit; the update path has to say the same thing."""
    lease = make_lease()
    with pytest.raises(RuleViolation):
        leases.update(lease.id, {"deposit_cents": -1}, actor="trial", occurred_at=STAMP)


def test_an_update_refuses_a_billing_day_outside_the_month(
    leases: LeaseStore, make_lease: Callable[..., Lease]
) -> None:
    """A billing day of 40 reached SQLite and came back as a column error, not a term."""
    lease = make_lease()
    with pytest.raises(RuleViolation):
        leases.update(lease.id, {"billing_day": 40}, actor="trial", occurred_at=STAMP)


def test_an_update_refuses_a_negative_rent(
    leases: LeaseStore, make_lease: Callable[..., Lease]
) -> None:
    """Rent below zero is refused where it is written, not by the column's own check."""
    lease = make_lease()
    with pytest.raises(RuleViolation):
        leases.update(lease.id, {"base_rent_cents": -300_000}, actor="trial", occurred_at=STAMP)


def test_a_notice_period_longer_than_the_term_is_refused(
    leases: LeaseStore, seeded: dict[str, int]
) -> None:
    """Notice the tenant could only have given before the term began can never be satisfied."""
    with pytest.raises(UnusableInput):
        make_lease(
            leases,
            seeded,
            code="L-9",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 6, 30),
            notice_days=400,
        )


def test_shortening_a_lease_below_an_issued_invoice_is_refused(
    leases: LeaseStore, make_lease: Callable[..., Lease], database: Database, audit: AuditTrail
) -> None:
    """The tenant holds a bill for a period the shortened file no longer covers."""
    lease = make_lease()
    active = leases.set_status(lease.id, "active", actor="trial", occurred_at=STAMP)
    InvoiceService(database, audit).generate_for_lease(
        lease_code=active.code, day=date(2026, 11, 15), actor="trial", occurred_at=STAMP
    )
    with pytest.raises(RuleViolation):
        leases.update(active.id, {"end_date": "2026-09-30"}, actor="trial", occurred_at=STAMP)
