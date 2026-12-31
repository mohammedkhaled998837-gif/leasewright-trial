"""Deposit storage: record a movement against a lease and read its balance."""

from __future__ import annotations

from datetime import date

from leasewright.domain.deposits import (
    DEDUCTION,
    HELD,
    REFUND,
    Ledger,
    Movement,
    check_movement,
    check_refund_window,
)
from leasewright.errors import RuleViolation
from leasewright.models.enums import LeaseStatus
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent


class DepositStore(AuditedComponent):
    def ledger(self, lease_id: int, *, as_of: date = date.max) -> Ledger:
        rows = self._database.query(
            "SELECT kind, amount_cents, occurred_on, reason FROM deposit_movements "
            "WHERE lease_id = ? AND occurred_on <= ? ORDER BY occurred_on, id",
            (lease_id, as_of.isoformat()),
        )
        return Ledger(
            lease_id=lease_id,
            movements=tuple(
                Movement(
                    kind=row["kind"],
                    amount_cents=row["amount_cents"],
                    occurred_on=date.fromisoformat(row["occurred_on"]),
                    reason=row["reason"],
                )
                for row in rows
            ),
        )

    def record(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        kind: str,
        amount_cents: int,
        occurred_on: date,
        reason: str | None = None,
    ) -> Ledger:
        """Apply one movement and return the ledger it leaves behind."""
        with self._database.transaction():
            lease = LeaseStore(self._database, self._audit).get(lease_id)
            if occurred_on < lease.start_date:
                raise RuleViolation(
                    f"a deposit movement on {occurred_on.isoformat()} is before lease "
                    f"{lease.code} starts on {lease.start_date.isoformat()}",
                    lease_code=lease.code,
                )
            terminated_on = lease.terminated_on
            if (
                kind not in {REFUND, DEDUCTION}
                and terminated_on is not None
                and occurred_on > terminated_on
            ):
                raise RuleViolation(
                    f"lease {lease.code} ended on {terminated_on.isoformat()}; a refund or "
                    f"a deduction settles it, not a {kind}",
                    lease_code=lease.code,
                )
            current = self.ledger(lease_id)
            movement = Movement(
                kind=kind, amount_cents=amount_cents, occurred_on=occurred_on, reason=reason
            )
            check_movement(current, movement)
            if kind == REFUND:
                if lease.status is not LeaseStatus.TERMINATED:
                    raise RuleViolation(
                        f"lease {lease.code} is {lease.status.value}; refunds follow a termination",
                        lease_code=lease.code,
                    )
                check_refund_window(terminated_on=lease.terminated_on, refund_on=occurred_on)
            self.insert_audited(
                table="deposit_movements",
                values={
                    "lease_id": lease_id,
                    "kind": kind,
                    "amount_cents": amount_cents,
                    "occurred_on": occurred_on.isoformat(),
                    "reason": reason,
                    "created_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action=f"deposit.{kind}",
                details={
                    "amount_cents": amount_cents,
                    "occurred_on": occurred_on.isoformat(),
                    "reason": reason,
                },
            )
        return self.ledger(lease_id)

    def balances(
        self, *, as_of: date = date.max, property_code: str | None = None
    ) -> list[tuple[int, str, int]]:
        """Every lease holding a deposit, with its balance, in one query."""
        rows = self._database.query(
            "SELECT d.lease_id, l.code, "
            "COALESCE(sum(CASE WHEN d.kind = ? THEN d.amount_cents END), 0) "
            "- COALESCE(sum(CASE WHEN d.kind IN (?, ?) THEN d.amount_cents END), 0) AS balance "
            "FROM deposit_movements d JOIN leases l ON l.id = d.lease_id "
            "JOIN units u ON u.id=l.unit_id JOIN properties p ON p.id=u.property_id "
            "WHERE d.occurred_on <= ? AND (? IS NULL OR p.code=?) "
            "GROUP BY d.lease_id, l.code ORDER BY l.code",
            (HELD, DEDUCTION, REFUND, as_of.isoformat(), property_code, property_code),
        )
        return [(row["lease_id"], row["code"], int(row["balance"])) for row in rows]
