"""Undoing a renewal the tenant never took up.

A renewal is exercised when the tenant says yes, and the successor is created in draft
so it can be reviewed before it bills. Sometimes the deal falls apart after that: the
tenant never takes possession, or the exercise was recorded against the wrong option.
Nothing in the product could put that back, so the option stayed exercised, the old
lease stayed shortened and a draft lease nobody wanted sat in the portfolio.

Cancelling is not deleting. The successor is closed with a reason, the option returns
to open, and the predecessor's end date is restored from the record of what it was.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import LeaseStatus
from leasewright.models.lease import Lease
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore
from leasewright.wiring import AuditedComponent

SUCCESSOR_SQL = (
    "SELECT s.id AS successor_id, l.id AS lease_id, o.id AS option_id, "
    "s.start_date AS start_date "
    "FROM leases s "
    "JOIN leases l ON l.unit_id = s.unit_id AND date(l.end_date, '+1 day') = s.start_date "
    "JOIN lease_options o ON o.lease_id = l.id AND o.kind = 'renewal' "
    "AND o.status = 'exercised' "
    "WHERE s.code = ? "
    "ORDER BY o.id DESC LIMIT 1"
)

MONEY_SQL = (
    "SELECT (SELECT count(*) FROM invoices WHERE lease_id = ?) "
    "+ (SELECT count(*) FROM payments WHERE lease_id = ?) AS total"
)
EXERCISED_DETAILS = (
    "SELECT details FROM audit_log WHERE action = 'lease.renewal.exercised' "
    "AND entity = 'lease' AND entity_id = ? ORDER BY id DESC LIMIT 1"
)


@dataclass(frozen=True)
class Cancellation:
    successor: Lease
    predecessor_code: str
    option_id: int
    restored_end: date | None


class RenewalCancelService(AuditedComponent):
    """Puts an exercised renewal back the way it was, with the reason on the record."""

    def cancel(
        self, *, successor_code: str, reason: str, actor: str, occurred_at: str
    ) -> Cancellation:
        text = reason.strip()
        if not text:
            raise UnusableInput("a cancellation needs a reason", field="reason")
        leases = LeaseStore(self._database, self._audit)
        successor = leases.by_code(successor_code)
        if successor.status is not LeaseStatus.DRAFT:
            raise RuleViolation(
                f"lease {successor.code} is {successor.status.value}; only a draft renewal "
                "can be cancelled",
                lease_code=successor.code,
            )
        row = self._database.query_one(SUCCESSOR_SQL, (successor_code,))
        if row is None:
            raise RuleViolation(
                f"lease {successor.code} is not a renewal successor", lease_code=successor.code
            )
        if self._has_money(successor.id):
            raise RuleViolation(
                f"lease {successor.code} has invoices or payments; cancel it before it bills",
                lease_code=successor.code,
            )
        predecessor = leases.get(row["lease_id"])
        restored = self._previous_end(predecessor.id)
        with self._database.transaction():
            cancelled = leases.cancel_draft(
                successor.id, reason=text, actor=actor, occurred_at=occurred_at
            )
            OptionStore(self._database, self._audit).reopen(
                row["option_id"], actor=actor, occurred_at=occurred_at
            )
            if restored is not None:
                leases.update(
                    predecessor.id,
                    {"end_date": restored},
                    actor=actor,
                    occurred_at=occurred_at,
                )
            self._audit.record(
                actor=actor,
                action="lease.renewal.cancelled",
                entity="lease",
                entity_id=predecessor.id,
                occurred_at=occurred_at,
                details={
                    "successor": successor.code,
                    "option_id": row["option_id"],
                    "reason": text,
                    "restored_end": None if restored is None else restored.isoformat(),
                },
            )
        return Cancellation(
            successor=cancelled,
            predecessor_code=predecessor.code,
            option_id=row["option_id"],
            restored_end=restored,
        )

    def _has_money(self, lease_id: int) -> bool:
        """Whether anything has been billed or paid against a lease.

        One statement rather than a table name spliced into SQL: the two tables are
        written out, so nothing about the query is assembled at run time.
        """
        row = self._database.query_one(MONEY_SQL, (lease_id, lease_id))
        return row is not None and int(row["total"]) > 0

    def _previous_end(self, lease_id: int) -> date | None:
        """The end date the lease had before the renewal shortened it, when recorded."""
        row = self._database.query_one(EXERCISED_DETAILS, (str(lease_id),))
        if row is None:
            return None
        try:
            details = json.loads(str(row["details"]))
        except ValueError:
            return None
        recorded = details.get("previous_end")
        if not isinstance(recorded, str):
            return None
        try:
            return date.fromisoformat(recorded)
        except ValueError:
            return None
