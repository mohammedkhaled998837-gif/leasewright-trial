"""Escalations whose effective date has passed without an invoice behind them.

An escalation is a step the lease says is owed. Once its date is behind us and no invoice was
raised on or after it, the step was never billed and the rent is quietly running at the old figure
for as long as nobody looks. The report pairs each past escalation with the last invoice the lease
has and the days since the step came due.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

UNBILLED_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, e.effective_date, e.kind, "
    "e.percent_bp, e.amount_cents, l.base_rent_cents, "
    "(SELECT max(i.issue_date) FROM documents i WHERE i.lease_id = l.id "
    " AND i.status != 'void' "
    " AND NOT i.is_percentage AND i.cam_pool_id IS NULL) AS last_invoice "
    "FROM lease_escalations e JOIN tenancies l ON l.id = e.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE e.effective_date BETWEEN l.start_date AND min(?,l.through_date) "
    "AND NOT EXISTS (SELECT 1 FROM documents i WHERE i.lease_id = l.id "
    " AND i.status != 'void' "
    " AND NOT i.is_percentage AND i.cam_pool_id IS NULL AND i.period_end >= e.effective_date) "
    "ORDER BY e.effective_date, p.code, l.code"
)


@dataclass(frozen=True)
class UnbilledRow:
    """One escalation that came due and has no invoice on or after it."""

    lease_code: str
    property_code: str
    effective_date: date
    kind: str
    percent_bp: int | None
    amount_cents: Cents | None
    rent_cents: Cents
    last_invoice: date | None
    days_overdue: int


@dataclass(frozen=True)
class UnbilledTotal:
    """How many past escalations there are, how many were never billed, and the days behind."""

    past_steps: int
    unbilled: int
    oldest_days: int


class EscalationUnbilledService(AuditedComponent):
    """One query over the past escalations, with no invoice on or after them."""

    def rows(self, *, as_of: date) -> tuple[list[UnbilledRow], UnbilledTotal]:
        found = movements(self._database, UNBILLED_SQL, (as_of.isoformat(),), through=as_of)
        rows = []
        for row in found:
            effective = date.fromisoformat(str(row["effective_date"]))
            rows.append(
                UnbilledRow(
                    lease_code=str(row["lease_code"]),
                    property_code=str(row["property_code"]),
                    effective_date=effective,
                    kind=str(row["kind"]),
                    percent_bp=int(row["percent_bp"]) if row["percent_bp"] is not None else None,
                    amount_cents=(
                        int(row["amount_cents"]) if row["amount_cents"] is not None else None
                    ),
                    rent_cents=int(row["base_rent_cents"]),
                    last_invoice=(
                        date.fromisoformat(str(row["last_invoice"]))
                        if row["last_invoice"]
                        else None
                    ),
                    days_overdue=(as_of - effective).days,
                )
            )
        past = int(
            self._database.scalar(
                "SELECT count(*) FROM lease_escalations e JOIN tenancies l ON l.id=e.lease_id "
                "WHERE e.effective_date BETWEEN l.start_date AND min(?,l.through_date)",
                (as_of.isoformat(),),
            )
            or 0
        )
        total = UnbilledTotal(
            past_steps=past,
            unbilled=len(rows),
            oldest_days=max((row.days_overdue for row in rows), default=0),
        )
        return rows, total
