"""Lease store: the agreement, its escalation steps and its recurring charges.

Overlap is checked here rather than left to the database, because two active
leases on one unit is a business conflict with a useful message ("unit A-1 is
already let to L-2 from 2026-01-01"), not a constraint violation.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from leasewright.calendar_math import ProrationBasis, month_period
from leasewright.constants import MAX_BILLING_DAY, MAX_TAX_RATE_BP, MIN_BILLING_DAY
from leasewright.domain.leases import check_termination, next_status_for_expiry
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.enums import InvoiceStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.store.base import (
    apply_updates,
    as_int,
    as_optional_text,
    as_text,
    paginate,
    require_row,
)
from leasewright.store.sql_safety import checked_column
from leasewright.wiring import AuditedComponent

LEASE_ORDER_COLUMNS = ("code", "start_date", "base_rent_cents")
OPEN_STATUSES = (LeaseStatus.ACTIVE.value, LeaseStatus.HOLDOVER.value)


def _tax_rate(value: object) -> int:
    rate = as_int(value)
    if not 0 <= rate <= MAX_TAX_RATE_BP:
        raise UnusableInput(
            "tax rate must be between 0 and 10000 basis points", field="tax_rate_bp"
        )
    return rate


class LeaseStore(AuditedComponent):
    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        code: str,
        unit_id: int,
        party_id: int,
        start_date: date,
        base_rent_cents: int,
        proration_basis: ProrationBasis | str,
        end_date: date | None = None,
        billing_day: int = 1,
        deposit_cents: int = 0,
        notice_days: int = 0,
        tax_rate_bp: int | None = None,
    ) -> Lease:
        if base_rent_cents < 0:
            raise UnusableInput("base rent must not be negative", field="base_rent_cents")
        if deposit_cents < 0:
            raise UnusableInput("deposit must not be negative", field="deposit_cents")
        if notice_days < 0:
            raise UnusableInput("notice days must not be negative", field="notice_days")
        if not MIN_BILLING_DAY <= billing_day <= MAX_BILLING_DAY:
            raise UnusableInput("billing day must be between 1 and 31", field="billing_day")
        if end_date is not None and end_date < start_date:
            raise UnusableInput(
                f"lease ends before it starts: {start_date} to {end_date}", field="end_date"
            )
        if end_date is not None and notice_days > (end_date - start_date).days:
            # Notice longer than the term means the tenant would have had to give it before the
            # lease began, so the clause can never be satisfied and the file reads as a term.
            raise UnusableInput(
                f"notice of {notice_days} days is longer than the term of "
                f"{(end_date - start_date).days} days",
                field="notice_days",
            )
        with self._database.transaction():
            self._require_unit_and_party(unit_id, party_id)
            self._refuse_overlap(unit_id, start_date, end_date, exclude_lease_id=None)
            lease_id = self._database.insert(
                "INSERT INTO leases (code, unit_id, party_id, status, start_date, end_date, "
                "billing_day, proration_basis, base_rent_cents, deposit_cents, notice_days, "
                "tax_rate_bp, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    as_text(code),
                    unit_id,
                    party_id,
                    LeaseStatus.DRAFT.value,
                    start_date.isoformat(),
                    None if end_date is None else end_date.isoformat(),
                    billing_day,
                    ProrationBasis.coerce(proration_basis, field="proration_basis").value,
                    base_rent_cents,
                    deposit_cents,
                    notice_days,
                    None if tax_rate_bp is None else _tax_rate(tax_rate_bp),
                    occurred_at,
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                action="lease.create",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={"code": code, "unit_id": unit_id, "party_id": party_id},
            )
        return self.get(lease_id)

    def _require_unit_and_party(self, unit_id: int, party_id: int) -> None:
        if self._database.query_one("SELECT 1 FROM units WHERE id = ?", (unit_id,)) is None:
            raise NotFound("unit", unit_id)
        if self._database.query_one("SELECT 1 FROM parties WHERE id = ?", (party_id,)) is None:
            raise NotFound("party", party_id)

    def _refuse_overlap(
        self,
        unit_id: int,
        start_date: date,
        end_date: date | None,
        *,
        exclude_lease_id: int | None,
    ) -> None:
        """Refuse a term that collides with an active lease on the same unit.

        An open-ended lease (no end date) overlaps everything from its start, so
        it is compared with an effectively infinite end. A terminated lease held
        the unit through its last day and is billed for it, so that day counts too.
        """
        rows = self._database.query(
            "SELECT code, start_date, end_date FROM leases "
            "WHERE unit_id = ? AND id IS NOT ? "
            "AND ((status IN (?, ?) AND (end_date IS NULL OR end_date >= ?)) "
            "OR (status = ? AND terminated_on >= ?)) AND (start_date <= ? OR ? IS NULL)",
            (
                unit_id,
                exclude_lease_id,
                OPEN_STATUSES[0],
                OPEN_STATUSES[1],
                start_date.isoformat(),
                LeaseStatus.TERMINATED.value,
                start_date.isoformat(),
                "9999-12-31" if end_date is None else end_date.isoformat(),
                None if end_date is None else end_date.isoformat(),
            ),
        )
        if rows:
            clash = rows[0]
            raise Conflict(
                f"unit is already let from {clash['start_date']} under lease {clash['code']}",
                unit_id=unit_id,
                lease_code=clash["code"],
            )

    def get(self, lease_id: int) -> Lease:
        row = self._database.query_one("SELECT * FROM leases WHERE id = ?", (lease_id,))
        return Lease.from_row(require_row(row, "lease", lease_id))

    def by_code(self, code: str) -> Lease:
        row = self._database.query_one("SELECT * FROM leases WHERE code = ?", (code,))
        return Lease.from_row(require_row(row, "lease", code))

    def update(
        self, lease_id: int, changes: Mapping[str, Any], *, actor: str, occurred_at: str
    ) -> Lease:
        coercers = {
            "code": as_text,
            "end_date": lambda value: None if value is None else date.fromisoformat(str(value)),
            "billing_day": as_int,
            "base_rent_cents": as_int,
            "deposit_cents": as_int,
            "notice_days": as_int,
            "tax_rate_bp": _tax_rate,
            "proration_basis": lambda value: ProrationBasis(str(value)).value,
            "termination_reason": as_optional_text,
        }
        with self._database.transaction():
            lease = self.get(lease_id)
            self._refuse_impossible_update(lease, changes)
            if "end_date" in changes and changes["end_date"] is not None:
                raw_end = changes["end_date"]
                new_end = None if raw_end is None else date.fromisoformat(str(raw_end))
                if new_end is not None and new_end < lease.start_date:
                    raise RuleViolation(
                        f"lease {lease.code} cannot end on {new_end.isoformat()}, before it "
                        f"starts on {lease.start_date.isoformat()}",
                        lease_code=lease.code,
                    )
                if new_end is not None:
                    billed_beyond = self._database.query_one(
                        "SELECT number, period_end FROM dated_invoices WHERE lease_id = ? "
                        "AND NOT is_percentage AND status != ? AND period_end > ? "
                        "ORDER BY period_end DESC LIMIT 1",
                        (lease_id, InvoiceStatus.VOID.value, new_end.isoformat()),
                    )
                    if billed_beyond is not None:
                        # The tenant already holds a bill for a period the lease no longer covers,
                        # and shortening the file leaves that bill standing with nothing behind it.
                        raise RuleViolation(
                            f"invoice {billed_beyond['number']} bills this lease to "
                            f"{billed_beyond['period_end']}, past the new end "
                            f"{new_end.isoformat()}; terminate the lease instead",
                            lease_code=lease.code,
                            invoice_number=str(billed_beyond["number"]),
                        )
            apply_updates(
                self._database,
                table="leases",
                entity="lease",
                entity_id=lease_id,
                changes=changes,
                coercers=coercers,
                stamp=occurred_at,
            )
            self._audit.record(
                actor=actor,
                action="lease.update",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={"fields": sorted(changes)},
            )
        return self.get(lease_id)

    def _refuse_impossible_update(self, lease: Lease, changes: Mapping[str, Any]) -> None:
        """Refuse an update that creation would have refused, in words the caller can read.

        The columns carry the same limits as check constraints, so an update that skipped them
        reached SQLite and came back as a database error naming a column instead of a term.
        """
        if "base_rent_cents" in changes and as_int(changes["base_rent_cents"]) < 0:
            raise RuleViolation(
                f"base rent must not be negative, so lease {lease.code} cannot take "
                f"{changes['base_rent_cents']} cents",
                lease_code=lease.code,
                field="base_rent_cents",
            )
        if "deposit_cents" in changes and as_int(changes["deposit_cents"]) < 0:
            raise RuleViolation(
                f"a deposit must not be negative, so lease {lease.code} cannot take "
                f"{changes['deposit_cents']} cents",
                lease_code=lease.code,
                field="deposit_cents",
            )
        if "billing_day" in changes:
            day = as_int(changes["billing_day"])
            if not MIN_BILLING_DAY <= day <= MAX_BILLING_DAY:
                raise RuleViolation(
                    f"billing day must be between {MIN_BILLING_DAY} and {MAX_BILLING_DAY}, "
                    f"not {day}",
                    lease_code=lease.code,
                    field="billing_day",
                )

    def set_status(
        self, lease_id: int, status: LeaseStatus | str, *, actor: str, occurred_at: str
    ) -> Lease:
        target = LeaseStatus.coerce(status, field="status")
        with self._database.transaction():
            lease = self.get(lease_id)
            if target is LeaseStatus.ACTIVE and lease.status is not LeaseStatus.ACTIVE:
                # A unit is let to one tenant at a time, and activation is the moment it is
                # let. Checking only at creation let two drafts on one unit both go live, so
                # the rent roll, the CAM allocation and occupancy all counted the space twice.
                # A holdover is exempt on purpose: a tenant staying past the end while the
                # successor lease is on the books is exactly what holdover means.
                self._refuse_overlap(
                    lease.unit_id,
                    lease.start_date,
                    lease.end_date,
                    exclude_lease_id=lease.id,
                )
                self._database.execute(
                    "UPDATE units SET status = 'occupied', updated_at = ? "
                    "WHERE id = ? AND status = 'vacant'",
                    (occurred_at, lease.unit_id),
                )
            self._database.execute(
                "UPDATE leases SET status = ?, updated_at = ? WHERE id = ?",
                (target.value, occurred_at, lease_id),
            )
            self._audit.record(
                actor=actor,
                action=f"lease.{target.value}",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={"status": target.value},
            )
        return self.get(lease_id)

    def cancel_draft(self, lease_id: int, *, reason: str, actor: str, occurred_at: str) -> Lease:
        """Close a draft lease that never started, keeping the row and the reason.

        A renewal successor that the tenant never took up is not deleted: the audit
        trail and any later question about it depend on the row still being there.
        """
        with self._database.transaction():
            lease = self.get(lease_id)
            if lease.status is not LeaseStatus.DRAFT:
                raise RuleViolation(
                    f"lease {lease.code} is {lease.status.value}; only a draft lease "
                    "can be cancelled",
                    lease_code=lease.code,
                )
            self._database.execute(
                "UPDATE leases SET status = ?, terminated_on = ?, termination_reason = ?, "
                "updated_at = ? WHERE id = ?",
                (
                    LeaseStatus.TERMINATED.value,
                    lease.start_date.isoformat(),
                    as_text(reason),
                    occurred_at,
                    lease_id,
                ),
            )
            self._audit.record(
                actor=actor,
                action="lease.cancel",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={"reason": as_text(reason)},
            )
        return self.get(lease_id)

    def terminate(
        self,
        lease_id: int,
        *,
        terminated_on: date,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Lease:
        """End the lease and correct any overbilled periods in one commit."""
        # InvoiceService composes this store, so import it at the operation boundary.
        from leasewright.service.invoicing import InvoiceService  # noqa: PLC0415

        with self._database.transaction():
            lease = self.get(lease_id)
            check_termination(lease, terminated_on)
            self._database.execute(
                "UPDATE leases SET status = ?, terminated_on = ?, termination_reason = ?, "
                "updated_at = ? WHERE id = ?",
                (
                    LeaseStatus.TERMINATED.value,
                    terminated_on.isoformat(),
                    as_text(reason),
                    occurred_at,
                    lease_id,
                ),
            )
            InvoiceService(self._database, self._audit).correct_termination(
                lease, terminated_on, actor=actor, occurred_at=occurred_at
            )
            self._audit.record(
                actor=actor,
                action="lease.terminate",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={"terminated_on": terminated_on.isoformat(), "reason": reason},
            )
        return self.get(lease_id)

    def expire_due(self, *, today: date, actor: str, occurred_at: str) -> list[Lease]:
        """Move every lease whose term has run out to expired, one audit row each."""
        expired: list[Lease] = []
        with self._database.transaction():
            candidates = self.all(status=LeaseStatus.ACTIVE, limit=1000) + self.all(
                status=LeaseStatus.HOLDOVER, limit=1000
            )
            for lease in candidates:
                if next_status_for_expiry(lease, today) is None:
                    continue
                self._database.execute(
                    "UPDATE leases SET status = ?, updated_at = ? WHERE id = ?",
                    (LeaseStatus.EXPIRED.value, occurred_at, lease.id),
                )
                self._audit.record(
                    actor=actor,
                    action="lease.expired",
                    entity="lease",
                    entity_id=lease.id,
                    occurred_at=occurred_at,
                    details={"end_date": lease.end_date.isoformat() if lease.end_date else None},
                )
                expired.append(self.get(lease.id))
        return expired

    def all(
        self,
        *,
        status: LeaseStatus | None = None,
        unit_id: int | None = None,
        party_id: int | None = None,
        property_code: str | None = None,
        order_by: str = "code",
        limit: int = 100,
        offset: int = 0,
    ) -> list[Lease]:
        limit, offset = paginate(limit, offset)
        column = checked_column(order_by, LEASE_ORDER_COLUMNS, field="order_by")
        status_value = status.value if status else None
        rows = self._database.query(  # the column is checked against a fixed list
            "SELECT * FROM leases l WHERE (? IS NULL OR l.status = ?) "  # noqa: S608
            "AND (? IS NULL OR l.unit_id = ?) AND (? IS NULL OR l.party_id = ?) "
            "AND (? IS NULL OR EXISTS (SELECT 1 FROM units u JOIN properties p "
            "ON p.id = u.property_id WHERE u.id = l.unit_id AND p.code = ?)) "
            f"ORDER BY {column} LIMIT ? OFFSET ?",
            (
                status_value,
                status_value,
                unit_id,
                unit_id,
                party_id,
                party_id,
                property_code,
                property_code,
                limit,
                offset,
            ),
        )
        return [Lease.from_row(row) for row in rows]

    def final_month(
        self, day: date, *, property_code: str | None = None, lease_id: int | None = None
    ) -> list[Lease]:
        """Only a lease that actually ran earns final rent. Cancelled drafts also
        have a termination date, but no activation in the lease history.
        """
        month = month_period(day.year, day.month)
        rows = self._database.query(
            "SELECT l.* FROM leases l JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE l.status = 'terminated' AND l.terminated_on BETWEEN ? AND ? "
            "AND (? IS NULL OR p.code = ?) AND (? IS NULL OR l.id = ?) "
            "AND EXISTS (SELECT 1 FROM audit_log a WHERE a.entity = 'lease' "
            "AND a.entity_id = CAST(l.id AS TEXT) AND a.action = 'lease.active') "
            "ORDER BY l.code",
            (
                month.start.isoformat(),
                month.end.isoformat(),
                property_code,
                property_code,
                lease_id,
                lease_id,
            ),
        )
        return [Lease.from_row(row) for row in rows]

    def active_on(self, day: date, property_code: str | None = None) -> list[Lease]:
        """Leases whose term covers ``day`` and whose status says they are running.

        ``property_code`` narrows the run to one property, which is how a month is billed when one
        property's roll is not ready yet: billing the whole portfolio to get the others out would
        mean voiding and reissuing, so the run has to be able to stop at a property boundary.
        """
        if property_code is None:
            rows = self._database.query(
                "SELECT * FROM leases WHERE status IN (?, ?) AND start_date <= ? "
                "AND (end_date IS NULL OR end_date >= ?) ORDER BY code",
                (OPEN_STATUSES[0], OPEN_STATUSES[1], day.isoformat(), day.isoformat()),
            )
            return [Lease.from_row(row) for row in rows]
        rows = self._database.query(
            "SELECT l.* FROM leases l JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE l.status IN (?, ?) AND l.start_date <= ? "
            "AND (l.end_date IS NULL OR l.end_date >= ?) AND p.code = ? ORDER BY l.code",
            (
                OPEN_STATUSES[0],
                OPEN_STATUSES[1],
                day.isoformat(),
                day.isoformat(),
                property_code,
            ),
        )
        return [Lease.from_row(row) for row in rows]
