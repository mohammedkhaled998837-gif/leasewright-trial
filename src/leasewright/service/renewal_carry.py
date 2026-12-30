"""What a renewal has to bring across from the lease it replaces.

The successor lease is created from the old rent and terms. Everything else that hangs
off the lease rather than the tenant - recurring charges, escalation steps still to
come, a concession window that runs past the term end - is a separate row, so a renewal
drops it silently unless someone copies it. This is that copying, kept apart from the
renewal itself so the rules for each kind of term sit together and can be read.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import TypeVar

from leasewright.models.lease import Abatement, Lease
from leasewright.store.lease_terms import AbatementStore, EscalationStore, LeaseChargeStore
from leasewright.wiring import AuditedComponent

T = TypeVar("T")


@dataclass(frozen=True)
class Carried:
    charges: int = 0
    escalations: int = 0
    abatements: int = 0


class RenewalCarry(AuditedComponent):
    """Copies the lease-level terms a renewal would otherwise leave behind."""

    def carry(
        self,
        *,
        lease: Lease,
        successor: Lease,
        start: date,
        actor: str,
        occurred_at: str,
        charges: bool = False,
        escalations: bool = False,
        abatements: bool = False,
    ) -> Carried:
        carried = Carried(
            charges=(
                self._charges(lease, successor, start, actor=actor, occurred_at=occurred_at)
                if charges
                else 0
            ),
            escalations=(
                self._escalations(lease, successor, start, actor=actor, occurred_at=occurred_at)
                if escalations
                else 0
            ),
            abatements=(
                self._abatements(lease, successor, start, actor=actor, occurred_at=occurred_at)
                if abatements
                else 0
            ),
        )
        if carried.charges or carried.escalations or carried.abatements:
            # The stores each write their own add entry; this one says why the rows
            # appeared, so a reader of the successor's history is not left guessing.
            self._audit.record(
                actor=actor,
                action="lease.renewal.carried",
                entity="lease",
                entity_id=successor.id,
                occurred_at=occurred_at,
                details={
                    "from_lease": lease.code,
                    "to_lease": successor.code,
                    "charges": carried.charges,
                    "escalations": carried.escalations,
                    "abatements": carried.abatements,
                },
            )
        return carried

    def _each(
        self,
        items: Sequence[T],
        *,
        keep: Callable[[T], bool],
        copy: Callable[[T], object],
    ) -> int:
        """Run ``copy`` over the items ``keep`` accepts and report how many moved."""
        carried = 0
        for item in items:
            if not keep(item):
                continue
            copy(item)
            carried += 1
        return carried

    def _charges(
        self, lease: Lease, successor: Lease, start: date, *, actor: str, occurred_at: str
    ) -> int:
        """A charge that ends before the new term is not carried; an earlier one starts with it."""
        store = LeaseChargeStore(self._database, self._audit)
        return self._each(
            store.all(lease.id),
            keep=lambda charge: charge.end_date is None or charge.end_date >= start,
            copy=lambda charge: store.add(
                actor=actor,
                occurred_at=occurred_at,
                lease_id=successor.id,
                charge_code_id=charge.charge_code_id,
                amount_cents=charge.amount_cents,
                frequency=charge.frequency,
                start_date=max(charge.start_date, start),
                end_date=charge.end_date,
            ),
        )

    def _escalations(
        self, lease: Lease, successor: Lease, start: date, *, actor: str, occurred_at: str
    ) -> int:
        """A step dated before the new term is already in the rent the successor starts from."""
        store = EscalationStore(self._database, self._audit)
        return self._each(
            store.all(lease.id),
            keep=lambda step: step.effective_date >= start,
            copy=lambda step: store.add(
                actor=actor,
                occurred_at=occurred_at,
                lease_id=successor.id,
                effective_date=step.effective_date,
                kind=step.kind,
                percent_bp=step.percent_bp,
                amount_cents=step.amount_cents,
                floor_bp=step.floor_bp,
                cap_bp=step.cap_bp,
                note=step.note,
            ),
        )

    def _abatements(
        self, lease: Lease, successor: Lease, start: date, *, actor: str, occurred_at: str
    ) -> int:
        """A window that straddles the term end is carried, clipped to the new term."""
        store = AbatementStore(self._database, self._audit)
        term_end = successor.end_date

        def clip(window: Abatement) -> tuple[date, date]:
            first = max(window.start_date, start)
            last = window.end_date if term_end is None else min(window.end_date, term_end)
            return first, last

        def copy(window: Abatement) -> None:
            first, last = clip(window)
            store.create(
                actor=actor,
                occurred_at=occurred_at,
                lease_id=successor.id,
                start_date=first,
                end_date=last,
                percent_bp=window.percent_bp,
                reason=window.reason,
            )

        return self._each(
            store.all(lease.id),
            keep=lambda window: clip(window)[1] >= clip(window)[0],
            copy=copy,
        )
