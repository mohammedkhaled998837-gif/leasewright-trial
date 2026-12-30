"""Renewals: turning an exercised option into the next lease.

A renewal is two facts that must land together: the option is exercised, and a
successor lease exists. Doing one without the other is how a portfolio ends up
with a tenant holding an exercised right and nowhere to live, so the whole thing
runs in one transaction and the successor is created through the lease store,
which means it inherits every validation a hand-made lease gets — including the
overlap check against the lease it replaces.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from leasewright.calendar_math import ProrationBasis
from leasewright.constants import BASIS_POINTS
from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.domain.options import Option
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.metrics import RENEWALS_EXERCISED, Counters
from leasewright.models.enums import LeaseStatus, OptionKind
from leasewright.models.lease import Lease
from leasewright.models.options import OptionRecord
from leasewright.money import apply_rate
from leasewright.service.renewal_carry import RenewalCarry
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class Renewal:
    exercised_option: Option
    successor: Lease
    rent_cents: int
    carried_charges: int = 0
    carried_escalations: int = 0
    carried_abatements: int = 0


class RenewalService(AuditedComponent):
    def renew(
        self,
        *,
        lease_code: str,
        on: date,
        end_date: date,
        actor: str,
        occurred_at: str,
        rent_bump_bp: int = 0,
        option_id: int | None = None,
        carry_charges: bool = False,
        carry_escalations: bool = False,
        carry_abatements: bool = False,
    ) -> Renewal:
        """Exercise a renewal option and create the successor lease in one commit."""
        if rent_bump_bp < 0:
            raise UnusableInput("a renewal bump must not be negative", field="rent_bump_bp")
        leases = LeaseStore(self._database, self._audit)
        options = OptionStore(self._database, self._audit)
        with self._database.transaction():
            lease = leases.by_code(lease_code)
            self._require_running(lease)
            option = self._option_to_exercise(options, lease, option_id)
            start = self._successor_start(lease, option, end_date)
            rent = self._successor_rent(lease, start, rent_bump_bp)
            successor = self._create_successor(
                leases,
                lease,
                start=start,
                end_date=end_date,
                rent=rent,
                actor=actor,
                occurred_at=occurred_at,
            )
            self._close_predecessor(
                leases, lease, start=start, actor=actor, occurred_at=occurred_at
            )
            exercised = self._exercise(
                options, option_id, on=on, actor=actor, occurred_at=occurred_at
            )
            carried = RenewalCarry(self._database, self._audit).carry(
                lease=lease,
                successor=successor,
                start=start,
                actor=actor,
                occurred_at=occurred_at,
                charges=carry_charges,
                escalations=carry_escalations,
                abatements=carry_abatements,
            )
        return Renewal(
            exercised_option=Option(
                id=exercised.id if exercised else 0,
                lease_id=lease.id,
                kind=OptionKind.RENEWAL,
                window=option.window,
                notice_days=option.notice_days,
                status=exercised.status if exercised else option.status,
                exercised_on=exercised.exercised_on if exercised else None,
            ),
            successor=successor,
            rent_cents=rent,
            carried_charges=carried.charges,
            carried_escalations=carried.escalations,
            carried_abatements=carried.abatements,
        )

    def _require_running(self, lease: Lease) -> None:
        """Only a lease that is running can be renewed, and the refusal names its state."""
        if lease.status not in {LeaseStatus.ACTIVE, LeaseStatus.HOLDOVER}:
            raise RuleViolation(
                f"lease {lease.code} is {lease.status.value}; only a running lease renews",
                lease_code=lease.code,
            )

    def _create_successor(
        self,
        leases: LeaseStore,
        lease: Lease,
        *,
        start: date,
        end_date: date,
        rent: int,
        actor: str,
        occurred_at: str,
    ) -> Lease:
        """The next lease, created through the store so it gets every hand-made check."""
        successor_code = f"{lease.code}-R{start.year}"
        if self._successor_exists(successor_code):
            raise Conflict(
                f"lease {lease.code} already renewed into {successor_code}; "
                "that renewal is on the books",
                lease_code=lease.code,
                successor_code=successor_code,
            )
        return leases.create(
            actor=actor,
            occurred_at=occurred_at,
            code=successor_code,
            unit_id=lease.unit_id,
            party_id=lease.party_id,
            start_date=start,
            end_date=end_date,
            base_rent_cents=rent,
            proration_basis=ProrationBasis.coerce(lease.proration_basis, field="proration_basis"),
            billing_day=lease.billing_day,
            deposit_cents=lease.deposit_cents,
            notice_days=lease.notice_days,
        )

    def _close_predecessor(
        self, leases: LeaseStore, lease: Lease, *, start: date, actor: str, occurred_at: str
    ) -> None:
        """End the old lease the day before the new one starts, and record what it was.

        The end date the renewal shortened is not stored anywhere else, and cancelling the
        renewal has to put it back, so it goes into the audit record of the exercise.
        """
        previous_end = lease.end_date
        leases.update(
            lease.id,
            {"end_date": start - timedelta(days=1)},
            actor=actor,
            occurred_at=occurred_at,
        )
        Counters(self._database, self._audit).bump(RENEWALS_EXERCISED, occurred_at=occurred_at)
        self._audit.record(
            actor=actor,
            action="lease.renewal.exercised",
            entity="lease",
            entity_id=lease.id,
            occurred_at=occurred_at,
            details={
                "successor": f"{lease.code}-R{start.year}",
                "previous_end": None if previous_end is None else previous_end.isoformat(),
            },
        )

    def _exercise(
        self, options: OptionStore, option_id: int | None, *, on: date, actor: str, occurred_at: str
    ) -> OptionRecord | None:
        """Mark the option exercised; a renewal named without one has nothing to mark."""
        if option_id is None:
            return None
        return options.exercise(option_id, on=on, actor=actor, occurred_at=occurred_at)

    def _successor_exists(self, code: str) -> bool:
        row = self._database.query_one("SELECT id FROM leases WHERE code = ?", (code,))
        return row is not None

    def _option_to_exercise(
        self, options: OptionStore, lease: Lease, option_id: int | None
    ) -> Option:
        if option_id is not None:
            record = options.get(option_id)
            if record.lease_id != lease.id:
                raise RuleViolation(
                    f"option {option_id} belongs to lease {record.lease_id}, not {lease.id}",
                    option_id=option_id,
                )
            return record.as_option()
        renewals = [
            record.as_option()
            for record in options.for_lease(lease.id)
            if record.kind is OptionKind.RENEWAL
        ]
        if not renewals:
            raise RuleViolation(f"lease {lease.code} has no renewal option", lease_code=lease.code)
        if len(renewals) > 1:
            raise RuleViolation(
                f"lease {lease.code} has {len(renewals)} renewal options; name the one to exercise",
                lease_code=lease.code,
            )
        return renewals[0]

    def _successor_start(self, lease: Lease, option: Option, end_date: date) -> date:
        """The successor starts the day after the current term, or after its option window."""
        if lease.end_date is None:
            raise RuleViolation(
                f"lease {lease.code} is open ended, so there is nothing to renew",
                lease_code=lease.code,
            )
        start = lease.end_date + timedelta(days=1)
        if start > end_date:
            raise RuleViolation(
                f"the new term would start on {start}, after its own end date {end_date}",
                start_date=start.isoformat(),
                end_date=end_date.isoformat(),
            )
        return start

    def _successor_rent(self, lease: Lease, start: date, rent_bump_bp: int) -> int:
        """The rent in force on the last day of the term, grown by the agreed bump."""
        schedule = build_schedule(
            lease_code=lease.code,
            start_date=lease.start_date,
            base_rent_cents=lease.base_rent_cents,
            escalations=EscalationStore(self._database, self._audit).all(lease.id),
            term_end=lease.end_date,
            cpi_readings=CpiStore(self._database, self._audit).readings(),
        )
        last_day = lease.end_date or start
        current = rent_on(schedule, last_day)
        if rent_bump_bp == 0:
            return current
        return apply_rate(current, Decimal(BASIS_POINTS + rent_bump_bp) / Decimal(BASIS_POINTS))
