"""What the owner was paid for a period, and what the fee and the reserve were.

A distribution is derived, never typed: it reads the property's own statement for the
period, takes the management fee off the collected cash, holds back the reserve, and pays
the rest. One per property per period, reversible with a reason, and never more than the
period collected - the arithmetic a manager has to defend to an owner who asks where the
money went.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from leasewright.calendar_math import Period
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.money import Cents, apply_rate
from leasewright.service.distribution_rules import (
    _check_fee_and_reserve,
    _distributable,
    _refusal,
)
from leasewright.service.owner_statement import OwnerStatement, OwnerStatementService
from leasewright.store.periods import PeriodStore
from leasewright.wiring import AuditedComponent

BASE_POINTS = 10_000


@dataclass(frozen=True)
class OwnerDistribution:
    id: int
    property_code: str
    period_start: date
    period_end: date
    collected_cents: Cents
    management_fee_cents: Cents
    reserve_cents: Cents
    distributed_cents: Cents
    reversed_on: str | None
    reversal_reason: str | None
    created_at: str

    @property
    def is_reversed(self) -> bool:
        return self.reversed_on is not None

    @classmethod
    def from_row(cls, row: object) -> OwnerDistribution:
        record = row  # sqlite3.Row, kept duck-typed so the store stays thin
        return cls(
            id=int(record["id"]),  # type: ignore[index]
            property_code=str(record["property_code"]),  # type: ignore[index]
            period_start=date.fromisoformat(record["period_start"]),  # type: ignore[index]
            period_end=date.fromisoformat(record["period_end"]),  # type: ignore[index]
            collected_cents=int(record["collected_cents"]),  # type: ignore[index]
            management_fee_cents=int(record["management_fee_cents"]),  # type: ignore[index]
            reserve_cents=int(record["reserve_cents"]),  # type: ignore[index]
            distributed_cents=int(record["distributed_cents"]),  # type: ignore[index]
            reversed_on=record["reversed_on"],  # type: ignore[index]
            reversal_reason=record["reversal_reason"],  # type: ignore[index]
            created_at=str(record["created_at"]),  # type: ignore[index]
        )


@dataclass(frozen=True)
class DistributionPreview:
    """One property's line in a preview: what it would pay, or why it would pay nothing."""

    property_code: str
    collected_cents: Cents
    management_fee_cents: Cents
    reserve_cents: Cents
    distributable_cents: Cents
    existing_id: int | None
    refusal: str | None

    @property
    def would_pay(self) -> bool:
        return self.refusal is None and self.existing_id is None


class OwnerDistributionService(AuditedComponent):
    """Computes, records and reverses what an owner is paid for a period."""

    def distribute(
        self,
        *,
        property_code: str,
        period: Period,
        management_fee_bp: int,
        reserve_cents: Cents | None = None,
        actor: str,
        occurred_at: str,
    ) -> OwnerDistribution:
        _check_fee_and_reserve(management_fee_bp, reserve_cents)
        statement = OwnerStatementService(self._database, self._audit).build(
            property_code=property_code,
            period_start=period.start,
            period_end=period.end,
        )
        fee = apply_rate(statement.collected_cents, Decimal(management_fee_bp) / BASE_POINTS)
        # The tenants' deposits are not the owner's money. Left unsaid, the reserve is the
        # deposit liability the property is carrying, so the first month with a deposit in it
        # cannot hand that money to the owner and leave the refund to come from elsewhere. A
        # manager whose deposits sit in a separate trust account says zero, and that is a
        # decision on the record rather than a default.
        reserve = statement.deposits_held_cents if reserve_cents is None else reserve_cents
        distributable = _distributable(statement, fee=fee, reserve=reserve, period=period)
        with self._database.transaction():
            existing = self._find_live(property_code, period)
            if existing is not None:
                raise Conflict(
                    f"{property_code} was already distributed for {period.start} to "
                    f"{period.end}; reverse that one first",
                    property_code=property_code,
                    distribution_id=existing.id,
                )
            distribution_id = self._record(
                property_code=property_code,
                period=period,
                statement=statement,
                fee=fee,
                reserve=reserve,
                distributable=distributable,
                actor=actor,
                occurred_at=occurred_at,
            )
        return self.get(distribution_id)

    def preview(
        self,
        *,
        period: Period,
        management_fee_bp: int,
        reserve_cents: Cents | None = None,
        property_code: str | None = None,
    ) -> list[DistributionPreview]:
        """What a distribution would pay each property, without paying any of it.

        The statement, the fee and the reserve are computed by the same arithmetic the posting
        path uses, so a preview cannot disagree with the distribution it is previewing; the only
        extra question is whether the period is already distributed, which the posting would
        refuse as a clash.
        """
        _check_fee_and_reserve(management_fee_bp, reserve_cents)
        properties = self._database.query(
            "SELECT code FROM properties WHERE (? IS NULL OR code = ?) ORDER BY code",
            (property_code, property_code),
        )
        statements = OwnerStatementService(self._database, self._audit)
        previews: list[DistributionPreview] = []
        for row in properties:
            code = row["code"]
            statement = statements.build(
                property_code=code, period_start=period.start, period_end=period.end
            )
            fee = apply_rate(statement.collected_cents, Decimal(management_fee_bp) / BASE_POINTS)
            reserve = statement.deposits_held_cents if reserve_cents is None else reserve_cents
            existing = self._find_live(code, period)
            distributable = statement.collected_cents - fee - reserve
            previews.append(
                DistributionPreview(
                    property_code=code,
                    collected_cents=statement.collected_cents,
                    management_fee_cents=fee,
                    reserve_cents=reserve,
                    distributable_cents=max(distributable, 0),
                    existing_id=None if existing is None else existing.id,
                    refusal=_refusal(statement, distributable, period),
                )
            )
        return previews

    def _record(
        self,
        *,
        property_code: str,
        period: Period,
        statement: OwnerStatement,
        fee: Cents,
        reserve: Cents,
        distributable: Cents,
        actor: str,
        occurred_at: str,
    ) -> int:
        """Write the distribution row and its audit record, and return the new id."""
        distribution_id = self._database.insert(
            "INSERT INTO owner_distributions (property_code, period_start, period_end, "
            "collected_cents, management_fee_cents, reserve_cents, distributed_cents, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                property_code,
                period.start.isoformat(),
                period.end.isoformat(),
                statement.collected_cents,
                fee,
                reserve,
                distributable,
                occurred_at,
            ),
        )
        self._audit.record(
            actor=actor,
            action="owner.distribute",
            entity="owner_distribution",
            entity_id=distribution_id,
            occurred_at=occurred_at,
            details={
                "property_code": property_code,
                "period": [period.start.isoformat(), period.end.isoformat()],
                "collected_cents": statement.collected_cents,
                "management_fee_cents": fee,
                "reserve_cents": reserve,
                "distributed_cents": distributable,
            },
        )
        return distribution_id

    def reverse(
        self, distribution_id: int, *, reason: str, actor: str, occurred_at: str
    ) -> OwnerDistribution:
        cleaned = (reason or "").strip()
        if not cleaned:
            raise UnusableInput("reversing a distribution needs a reason", field="reason")
        with self._database.transaction():
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]), what="reversing an owner distribution"
            )
            distribution = self.get(distribution_id)
            if distribution.is_reversed:
                raise RuleViolation(
                    f"distribution {distribution.id} is already reversed",
                    distribution_id=distribution.id,
                )
            self._database.execute(
                "UPDATE owner_distributions SET reversed_on = ?, reversal_reason = ? WHERE id = ?",
                (occurred_at, cleaned, distribution_id),
            )
            self._audit.record(
                actor=actor,
                action="owner.distribute.reverse",
                entity="owner_distribution",
                entity_id=distribution_id,
                occurred_at=occurred_at,
                details={"reason": cleaned, "distributed_cents": distribution.distributed_cents},
            )
        return self.get(distribution_id)

    def get(self, distribution_id: int) -> OwnerDistribution:
        row = self._database.query_one(
            "SELECT * FROM owner_distributions WHERE id = ?", (distribution_id,)
        )
        if row is None:
            raise RuleViolation(
                f"no distribution with id {distribution_id}", distribution_id=distribution_id
            )
        return OwnerDistribution.from_row(row)

    def all(self, *, property_code: str | None = None) -> list[OwnerDistribution]:
        rows = self._database.query(
            "SELECT * FROM owner_distributions WHERE (? IS NULL OR property_code = ?) "
            "ORDER BY period_start DESC, id DESC",
            (property_code, property_code),
        )
        return [OwnerDistribution.from_row(row) for row in rows]

    def paid_total(self, *, property_code: str) -> Cents:
        value = self._database.scalar(
            "SELECT COALESCE(sum(distributed_cents), 0) FROM owner_distributions "
            "WHERE property_code = ? AND reversed_on IS NULL",
            (property_code,),
        )
        return int(value or 0)

    def _find_live(self, property_code: str, period: Period) -> OwnerDistribution | None:
        row = self._database.query_one(
            "SELECT * FROM owner_distributions WHERE property_code = ? AND period_start = ? "
            "AND period_end = ? AND reversed_on IS NULL",
            (property_code, period.start.isoformat(), period.end.isoformat()),
        )
        return None if row is None else OwnerDistribution.from_row(row)
