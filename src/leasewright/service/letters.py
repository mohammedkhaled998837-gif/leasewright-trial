"""Reminder letters: the words that go with a dunning level.

A dunning ladder says which reminder an invoice has earned. This turns that into
the letter a manager can print or paste into an email: the amount still owed, the
invoice it belongs to, the day it was due, and what happens next on the ladder.
The letter is deliberately plain text, because it has to survive being copied
into whatever the office actually uses.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.dunning import Ladder
from leasewright.errors import RuleViolation
from leasewright.metrics import LETTERS_SENT, Counters
from leasewright.money import Cents, format_cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class Notice:
    invoice_number: str
    lease_code: str
    tenant: str
    level: int
    label: str
    days_past_due: int
    due_date: date
    outstanding_cents: Cents
    next_step_on: date | None
    body: str


class LetterService(AuditedComponent):
    def build(self, *, invoice_number: str, level: int, as_of: date, ladder: Ladder) -> Notice:
        """Render the reminder for one invoice at one level of the ladder."""
        step = next((item for item in ladder.steps if item.level == level), None)
        if step is None:
            raise RuleViolation(
                f"the ladder has no level {level}", level=level, top_level=ladder.top_level
            )
        rows = movements(
            self._database,
            "SELECT b.number, b.due_date, b.total_cents, l.code AS lease_code, "
            "pt.legal_name AS tenant, b.outstanding_cents AS outstanding "
            "FROM balances b JOIN leases l ON l.id = b.lease_id "
            "JOIN parties pt ON pt.id = l.party_id WHERE b.number = ?",
            (invoice_number,),
            through=as_of,
        )
        if not rows:
            raise RuleViolation(f"no invoice numbered {invoice_number}", number=invoice_number)
        row = rows[0]
        outstanding = int(row["outstanding"])
        if outstanding <= 0:
            raise RuleViolation(
                f"invoice {invoice_number} is settled; there is nothing to chase",
                number=invoice_number,
            )
        due = date.fromisoformat(row["due_date"])
        days_late = (as_of - due).days
        following = ladder.next_after(level)
        next_step_on = (
            None
            if following is None
            else date.fromordinal(due.toordinal() + following.days_past_due)
        )
        body = _render(
            tenant=str(row["tenant"]),
            lease_code=str(row["lease_code"]),
            invoice_number=str(row["number"]),
            due=due,
            days_late=days_late,
            outstanding=outstanding,
            label=step.label,
            level=level,
            next_step_on=next_step_on,
            following=following.label if following else None,
            top_level=ladder.top_level,
        )
        with self._database.transaction():
            Counters(self._database, self._audit).bump(
                LETTERS_SENT, occurred_at=f"{as_of.isoformat()}T00:00:00"
            )
        return Notice(
            invoice_number=str(row["number"]),
            lease_code=str(row["lease_code"]),
            tenant=str(row["tenant"]),
            level=level,
            label=step.label,
            days_past_due=days_late,
            due_date=due,
            outstanding_cents=outstanding,
            next_step_on=next_step_on,
            body=body,
        )


def _render(
    *,
    tenant: str,
    lease_code: str,
    invoice_number: str,
    due: date,
    days_late: int,
    outstanding: int,
    label: str,
    level: int,
    next_step_on: date | None,
    following: str | None,
    top_level: int,
) -> str:
    lines = [
        f"To: {tenant}",
        f"Lease: {lease_code}",
        "",
        f"{label}",
        "",
        f"Our records show invoice {invoice_number}, due {due.isoformat()}, is still "
        f"unpaid {days_late} day(s) after it fell due.",
        "",
        f"Amount outstanding: {format_cents(outstanding)}",
        "",
        "If payment has already been made, please ignore this letter and let us know "
        "so the account can be corrected.",
    ]
    if next_step_on is not None and following:
        lines.extend(
            [
                "",
                f"If the balance is still open on {next_step_on.isoformat()}, the next "
                f"step on our collection ladder is: {following}.",
            ]
        )
    lines.extend(["", f"This is level {level} of {top_level} on our collection ladder.", ""])
    return "\n".join(lines)
