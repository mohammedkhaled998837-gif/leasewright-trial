"""Lease option storage: create, exercise, lapse and the expiring-option report."""

from __future__ import annotations

from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.options import Option, check_exercise, is_expiring
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.models.enums import OptionKind, OptionStatus
from leasewright.models.options import OptionRecord
from leasewright.store.base import require_row
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent


class OptionStore(AuditedComponent):
    def add(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        kind: OptionKind | str,
        window: Period,
        notice_days: int = 0,
    ) -> OptionRecord:
        """Attach an option window to a lease."""
        if notice_days < 0:
            raise UnusableInput("notice days must not be negative", field="notice_days")
        chosen = OptionKind.coerce(kind, field="kind")
        if notice_days > window.days:
            raise UnusableInput(
                "the notice period cannot be longer than the option window",
                field="notice_days",
            )
        with self._database.transaction():
            lease = LeaseStore(self._database, self._audit).get(lease_id)
            if lease.end_date is not None and window.start > lease.end_date:
                # A window that only opens after the term is over cannot be exercised on a lease
                # that has ended, so it belongs to a different agreement or a mistyped year.
                raise RuleViolation(
                    f"option window opens {window.start.isoformat()}, after lease {lease.code} "
                    f"ends on {lease.end_date.isoformat()}",
                    lease_code=lease.code,
                    window_start=window.start.isoformat(),
                )
            overlapping = self._database.query_one(
                "SELECT id, window_start, window_end FROM lease_options WHERE lease_id = ? "
                "AND kind = ? AND status = ? AND window_start <= ? AND window_end >= ?",
                (
                    lease_id,
                    chosen.value,
                    OptionStatus.OPEN.value,
                    window.end.isoformat(),
                    window.start.isoformat(),
                ),
            )
            if overlapping is not None:
                # Two windows of one kind on the same days are one right written twice, and the
                # second exercise would read as a renewal the lease never granted.
                raise Conflict(
                    f"lease {lease.code} already has a {chosen.value} option covering "
                    f"{overlapping['window_start']} to {overlapping['window_end']}",
                    lease_code=lease.code,
                    option_id=overlapping["id"],
                )
            option_id = self._database.insert(
                "INSERT INTO lease_options (lease_id, kind, window_start, window_end, "
                "notice_days, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    lease_id,
                    chosen.value,
                    window.start.isoformat(),
                    window.end.isoformat(),
                    notice_days,
                    OptionStatus.OPEN.value,
                    occurred_at,
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                action="lease.option.add",
                entity="lease",
                entity_id=lease_id,
                occurred_at=occurred_at,
                details={
                    "option_id": option_id,
                    "kind": chosen.value,
                    "window_start": window.start.isoformat(),
                    "window_end": window.end.isoformat(),
                    "notice_days": notice_days,
                },
            )
        return self.get(option_id)

    def get(self, option_id: int) -> OptionRecord:
        row = self._database.query_one("SELECT * FROM lease_options WHERE id = ?", (option_id,))
        return OptionRecord.from_row(require_row(row, "option", option_id))

    def for_lease(self, lease_id: int) -> list[OptionRecord]:
        rows = self._database.query(
            "SELECT * FROM lease_options WHERE lease_id = ? ORDER BY window_end, id", (lease_id,)
        )
        return [OptionRecord.from_row(row) for row in rows]

    def all(self, *, status: OptionStatus | None = None) -> list[OptionRecord]:
        value = status.value if status else None
        rows = self._database.query(
            "SELECT * FROM lease_options WHERE (? IS NULL OR status = ?) ORDER BY window_end, id",
            (value, value),
        )
        return [OptionRecord.from_row(row) for row in rows]

    def reopen(self, option_id: int, *, actor: str, occurred_at: str) -> OptionRecord:
        """Put an exercised option back to open, for a renewal that was cancelled."""
        with self._database.transaction():
            record = self.get(option_id)
            if record.status is not OptionStatus.EXERCISED:
                raise UnusableInput(
                    f"option {option_id} is {record.status.value}; "
                    "only an exercised option reopens",
                    field="option_id",
                )
            self._database.execute(
                "UPDATE lease_options SET status = ?, exercised_on = NULL, updated_at = ? "
                "WHERE id = ?",
                (OptionStatus.OPEN.value, occurred_at, option_id),
            )
            self._audit.record(
                actor=actor,
                action="lease.option.reopen",
                entity="lease",
                entity_id=record.lease_id,
                occurred_at=occurred_at,
                details={"option_id": option_id},
            )
        return self.get(option_id)

    def exercise(self, option_id: int, *, on: date, actor: str, occurred_at: str) -> OptionRecord:
        """Record that the tenant exercised the option on ``on``."""
        with self._database.transaction():
            record = self.get(option_id)
            check_exercise(record.as_option(), on=on)
            self._database.execute(
                "UPDATE lease_options SET status = ?, exercised_on = ?, updated_at = ? "
                "WHERE id = ?",
                (OptionStatus.EXERCISED.value, on.isoformat(), occurred_at, option_id),
            )
            self._audit.record(
                actor=actor,
                action="lease.option.exercise",
                entity="lease",
                entity_id=record.lease_id,
                occurred_at=occurred_at,
                details={"option_id": option_id, "exercised_on": on.isoformat()},
            )
        return self.get(option_id)

    def lapse(self, option_id: int, *, today: date, actor: str, occurred_at: str) -> OptionRecord:
        """Mark an option lapsed once its notice deadline has passed."""
        with self._database.transaction():
            record = self.get(option_id)
            option = record.as_option()
            if option.state_on(today) is not OptionStatus.LAPSED:
                raise RuleViolation(
                    f"option {option_id} is still open until {option.notice_deadline}",
                    option_id=option_id,
                    notice_deadline=option.notice_deadline.isoformat(),
                )
            if record.status is OptionStatus.LAPSED:
                raise Conflict(f"option {option_id} is already lapsed", option_id=option_id)
            self._database.execute(
                "UPDATE lease_options SET status = ?, updated_at = ? WHERE id = ?",
                (OptionStatus.LAPSED.value, occurred_at, option_id),
            )
            self._audit.record(
                actor=actor,
                action="lease.option.lapse",
                entity="lease",
                entity_id=record.lease_id,
                occurred_at=occurred_at,
                details={"option_id": option_id},
            )
        return self.get(option_id)

    def expiring(self, *, today: date, within_days: int) -> list[tuple[OptionRecord, int]]:
        """Open options whose notice deadline falls inside the horizon, soonest first.

        One query returns the open options and their leases; the deadline is
        derived per row in Python because it depends on the notice days stored
        with each option, and doing it in SQL would duplicate that rule.
        """
        rows = self._database.query(
            "SELECT o.*, l.code AS lease_code, pt.legal_name AS tenant "
            "FROM lease_options o JOIN tenancies l ON l.id = o.lease_id "
            "JOIN parties pt ON pt.id = l.party_id "
            "WHERE o.status = ? AND ? <= l.through_date "
            "ORDER BY o.window_end, o.id",
            (OptionStatus.OPEN.value, today.isoformat()),
        )
        found: list[tuple[OptionRecord, int]] = []
        for row in rows:
            record = OptionRecord.from_row(row)
            option: Option = record.as_option()
            if is_expiring(option, today=today, within_days=within_days):
                found.append((record, (option.notice_deadline - today).days))
        return found
