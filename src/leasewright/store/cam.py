"""CAM pool store: the pool, its allocations and the reconciliation view."""

from __future__ import annotations

from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.cam import AllocationResult, Participant, compute_allocation
from leasewright.domain.percentage_rent import lease_year_for
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.enums import AllocationBasis, CamPoolStatus
from leasewright.models.money_docs import CamAllocation, CamPool
from leasewright.store.base import as_optional_text, require_row
from leasewright.store.portfolio import PropertyStore
from leasewright.wiring import AuditedComponent


class CamPoolStore(AuditedComponent):
    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        property_id: int,
        fiscal_year: int,
        name: str,
        total_cents: int,
        budget_cents: int | None = None,
    ) -> CamPool:
        if total_cents < 0:
            raise UnusableInput("a CAM pool cannot be negative", field="total_cents")
        if total_cents == 0:
            # A pool of zero allocates zero to every tenant, so the year reads as recovered when
            # the cost was never entered.
            raise UnusableInput(
                "a CAM pool of zero has nothing to allocate; enter the cost", field="total_cents"
            )
        if budget_cents is not None and budget_cents < 0:
            raise UnusableInput("a CAM budget cannot be negative", field="budget_cents")
        if (
            self._database.query_one("SELECT 1 FROM properties WHERE id = ?", (property_id,))
            is None
        ):
            raise NotFound("property", property_id)
        cleaned = name.strip()
        with self._database.transaction():
            same = self._database.query_one(
                "SELECT id FROM cam_pools WHERE property_id = ? AND fiscal_year = ? AND name = ?",
                (property_id, fiscal_year, cleaned),
            )
            if same is not None:
                # Two pools of one name in one year on one property are the same pool entered
                # twice, and the tenants are then allocated the same cost from both.
                raise Conflict(
                    f"property already has a pool named {cleaned!r} for {fiscal_year}",
                    property_id=property_id,
                    pool_id=same["id"],
                )
            pool_id = self.insert_audited(
                table="cam_pools",
                values={
                    "property_id": property_id,
                    "fiscal_year": fiscal_year,
                    "name": cleaned,
                    "total_cents": total_cents,
                    "budget_cents": budget_cents,
                    "status": CamPoolStatus.DRAFT.value,
                    "created_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="cam_pool",
                action="cam_pool.create",
                details={
                    "property_id": property_id,
                    "fiscal_year": fiscal_year,
                    "total_cents": total_cents,
                },
            )
        return self.get(pool_id)

    def set_budget(
        self,
        pool_id: int,
        *,
        budget_cents: int,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> CamPool:
        """Revise what the year is expected to cost, and say why.

        A budget that can only be set at creation is a number from January, not a plan: the
        figure moves when scope changes, and the change is part of the year's history.
        """
        if budget_cents < 0:
            raise UnusableInput("a CAM budget cannot be negative", field="budget_cents")
        pool = self.get(pool_id)
        if pool.status is CamPoolStatus.CLOSED:
            raise RuleViolation(
                f"pool {pool.name} is closed; the budget it was measured against stands",
                pool=pool.name,
            )
        with self._database.transaction():
            self._database.execute(
                "UPDATE cam_pools SET budget_cents = ? WHERE id = ?", (budget_cents, pool_id)
            )
            self._audit.record(
                actor=actor,
                action="cam_pool.budget",
                entity="cam_pool",
                entity_id=pool_id,
                occurred_at=occurred_at,
                details={
                    "name": pool.name,
                    "budget_cents": budget_cents,
                    "previous_cents": pool.budget_cents,
                    "reason": reason.strip(),
                },
            )
        return self.get(pool_id)

    def get(self, pool_id: int) -> CamPool:
        row = self._database.query_one("SELECT * FROM cam_pools WHERE id = ?", (pool_id,))
        return CamPool.from_row(require_row(row, "cam_pool", pool_id))

    def by_name(self, property_id: int, fiscal_year: int, name: str) -> CamPool:
        row = self._database.query_one(
            "SELECT * FROM cam_pools WHERE property_id = ? AND fiscal_year = ? AND name = ?",
            (property_id, fiscal_year, name.strip()),
        )
        return CamPool.from_row(require_row(row, "cam_pool", name))

    def all(self, *, property_id: int | None = None) -> list[CamPool]:
        rows = self._database.query(
            "SELECT * FROM cam_pools WHERE (? IS NULL OR property_id = ?) "
            "ORDER BY fiscal_year DESC, name",
            (property_id, property_id),
        )
        return [CamPool.from_row(row) for row in rows]

    def allocations(self, pool_id: int) -> list[CamAllocation]:
        rows = self._database.query(
            "SELECT * FROM cam_allocations WHERE pool_id = ? ORDER BY lease_id", (pool_id,)
        )
        return [CamAllocation.from_row(row) for row in rows]

    def participants_for(self, pool_id: int, *, as_of: date) -> list[Participant]:
        """The leases that occupied the property on ``as_of``, with their areas.

        One query: the pool's property, the units in it, and the leases in force
        on the date. A lease that ended before the reconciliation date does not
        pay into the pool for that year.
        """
        rows = self._database.query(
            "SELECT l.id AS lease_id, u.area_milli_sqm FROM cam_pools p "
            "JOIN units u ON u.property_id = p.property_id "
            "JOIN tenancies l ON l.unit_id = u.id "
            "WHERE p.id = ? AND ? BETWEEN l.start_date AND l.through_date "
            "ORDER BY l.id",
            (pool_id, as_of.isoformat()),
        )
        return [
            Participant(lease_id=row["lease_id"], area_milli_sqm=row["area_milli_sqm"])
            for row in rows
        ]

    def fiscal_period(self, pool: CamPool) -> Period:
        """The pool year begins in the property's start month of the named year."""
        owner = PropertyStore(self._database, self._audit).get(pool.property_id)
        first = date(pool.fiscal_year, owner.fiscal_year_start_month, 1)
        return lease_year_for(first, first.month)

    def default_basis(self) -> AllocationBasis:
        """An explicit pool choice wins. Without a CAM code, keep the area default."""
        rows = self._database.query(
            "SELECT DISTINCT allocation_basis FROM charge_codes WHERE kind='cam'"
        )
        if len(rows) > 1:
            raise RuleViolation("CAM codes use different bases; specify --basis")
        return AllocationBasis(rows[0]["allocation_basis"]) if rows else AllocationBasis.AREA

    def allocate(
        self,
        pool_id: int,
        *,
        actor: str,
        occurred_at: str,
        as_of: date,
        basis: AllocationBasis | str | None = None,
        caps: dict[int, int] | None = None,
    ) -> AllocationResult:
        """Compute and store the pool's allocations, replacing any previous run."""

        caps_by_lease = caps or {}
        with self._database.transaction():
            pool = self.get(pool_id)
            chosen = (
                self.default_basis()
                if basis is None
                else AllocationBasis.coerce(basis, field="basis")
            )
            if pool.status is CamPoolStatus.CLOSED:
                raise RuleViolation(
                    f"pool {pool.name} is closed and cannot be re-allocated", pool_id=pool.id
                )
            if pool.status is CamPoolStatus.POSTED:
                raise RuleViolation(
                    f"pool {pool.name} is posted and cannot be re-allocated", pool_id=pool.id
                )
            participants = self.participants_for(pool_id, as_of=as_of)
            if not participants:
                raise RuleViolation(f"no lease occupied the property on {as_of}", pool_id=pool.id)
            with_caps = [
                Participant(
                    lease_id=participant.lease_id,
                    area_milli_sqm=participant.area_milli_sqm,
                    fixed_share_bp=participant.fixed_share_bp,
                    cap_cents=caps_by_lease.get(participant.lease_id),
                )
                for participant in participants
            ]
            result = compute_allocation(pool.total_cents, with_caps, basis=chosen)
            self._database.execute("DELETE FROM cam_allocations WHERE pool_id = ?", (pool_id,))
            self._database.executemany(
                "INSERT INTO cam_allocations (pool_id, lease_id, share_bp, amount_cents) "
                "VALUES (?, ?, ?, ?)",
                [
                    (pool_id, item.lease_id, item.share_bp, item.amount_cents)
                    for item in result.allocations
                ],
            )
            self._database.execute(
                "UPDATE cam_pools SET status = ? WHERE id = ?",
                (CamPoolStatus.ALLOCATED.value, pool_id),
            )
            self._audit.record(
                actor=actor,
                action="cam_pool.allocate",
                entity="cam_pool",
                entity_id=pool_id,
                occurred_at=occurred_at,
                details={
                    "basis": chosen.value,
                    "allocated_cents": result.allocated_cents,
                    "unallocated_cents": result.unallocated_cents,
                    "leases": len(result.allocations),
                },
            )
        return result

    def close(self, pool_id: int, *, note: str | None, actor: str, occurred_at: str) -> CamPool:
        """Finish a pool's year: no more allocation, posting or true-up.

        Closing is the statement that the year is done, so it is refused while a lease
        still carries a difference nobody has billed or credited.
        """
        with self._database.transaction():
            pool = self.get(pool_id)
            if pool.status is CamPoolStatus.DRAFT:
                raise RuleViolation(f"pool {pool.name} has not been allocated yet", pool_id=pool.id)
            if pool.status is CamPoolStatus.CLOSED:
                raise Conflict(f"pool {pool.name} is already closed", pool_id=pool.id)
            self._database.execute(
                "UPDATE cam_pools SET status = ? WHERE id = ?",
                (CamPoolStatus.CLOSED.value, pool_id),
            )
            self._audit.record(
                actor=actor,
                action="cam.close",
                entity="cam_pool",
                entity_id=pool_id,
                occurred_at=occurred_at,
                details={"note": as_optional_text(note)},
            )
        return self.get(pool_id)

    def post(self, pool_id: int, *, actor: str, occurred_at: str) -> CamPool:
        """Freeze a pool so its allocations can be billed and cannot be recomputed."""
        with self._database.transaction():
            pool = self.get(pool_id)
            if pool.status is CamPoolStatus.DRAFT:
                raise RuleViolation(f"pool {pool.name} has not been allocated yet", pool_id=pool.id)
            if pool.status is CamPoolStatus.CLOSED:
                raise Conflict(f"pool {pool.name} is closed", pool_id=pool.id)
            if pool.status is CamPoolStatus.POSTED:
                raise Conflict(f"pool {pool.name} is already posted", pool_id=pool.id)
            self._database.execute(
                "UPDATE cam_pools SET status = ? WHERE id = ?",
                (CamPoolStatus.POSTED.value, pool_id),
            )
            self._audit.record(
                actor=actor,
                action="cam_pool.post",
                entity="cam_pool",
                entity_id=pool_id,
                occurred_at=occurred_at,
                details={"status": CamPoolStatus.POSTED.value},
            )
        return self.get(pool_id)
