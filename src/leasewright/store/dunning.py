"""Dunning storage: record the reminder sent, and read what each invoice has had."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.domain.dunning import DEFAULT_LADDER, Ladder, assess
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.service.movements import movements
from leasewright.store.base import require_row
from leasewright.store.billing import InvoiceStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class DunningEvent:
    id: int
    lease_id: int
    invoice_id: int
    level: int
    label: str
    sent_on: date
    note: str | None


@dataclass(frozen=True)
class InvoiceDunning:
    invoice_id: int
    number: str
    lease_id: int
    days_past_due: int
    recorded_level: int
    earned_level: int
    label: str
    needs_action: bool


class DunningStore(AuditedComponent):
    def __init__(
        self, database: Database, audit: AuditTrail, ladder: Ladder = DEFAULT_LADDER
    ) -> None:
        super().__init__(database, audit)
        self._ladder = ladder

    @property
    def ladder(self) -> Ladder:
        return self._ladder

    def record(
        self,
        *,
        actor: str,
        occurred_at: str,
        invoice_id: int,
        level: int,
        sent_on: date,
        note: str | None = None,
    ) -> DunningEvent:
        """Record that a reminder at ``level`` went out for an invoice."""
        step = self._ladder.steps[level - 1] if 1 <= level <= self._ladder.top_level else None
        if step is None:
            raise UnusableInput(
                f"level {level} is outside the ladder (1 to {self._ladder.top_level})",
                field="level",
            )
        invoices = InvoiceStore(self._database, self._audit)
        with self._database.transaction():
            invoice = invoices.get(invoice_id)
            if invoice.status not in {InvoiceStatus.ISSUED, InvoiceStatus.PART_PAID}:
                raise RuleViolation(
                    f"invoice {invoice.number} is {invoice.status.value} and needs no reminder",
                    invoice_id=invoice_id,
                )
            existing = self._database.query_one(
                "SELECT id FROM dunning_events WHERE invoice_id = ? AND level = ?",
                (invoice_id, level),
            )
            if existing is not None:
                raise Conflict(
                    f"invoice {invoice.number} already had level {level}", invoice_id=invoice_id
                )
            event_id = self.insert_audited(
                table="dunning_events",
                values={
                    "lease_id": invoice.lease_id,
                    "invoice_id": invoice_id,
                    "level": level,
                    "label": step.label,
                    "sent_on": sent_on.isoformat(),
                    "note": note,
                    "created_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="invoice",
                entity_id=invoice_id,
                action="dunning.record",
                details={"level": level, "label": step.label, "sent_on": sent_on.isoformat()},
            )
        return self.get(event_id)

    def get(self, event_id: int) -> DunningEvent:
        row = self._database.query_one("SELECT * FROM dunning_events WHERE id = ?", (event_id,))
        found = require_row(row, "dunning_event", event_id)
        return DunningEvent(
            id=found["id"],
            lease_id=found["lease_id"],
            invoice_id=found["invoice_id"],
            level=found["level"],
            label=found["label"],
            sent_on=date.fromisoformat(found["sent_on"]),
            note=found["note"],
        )

    def for_invoice(self, invoice_id: int) -> list[DunningEvent]:
        rows = self._database.query(
            "SELECT * FROM dunning_events WHERE invoice_id = ? ORDER BY level", (invoice_id,)
        )
        return [self.get(row["id"]) for row in rows]

    def assess_portfolio(self, *, today: date) -> list[InvoiceDunning]:
        """Every open invoice with the reminder it has earned and the one it has had.

        One query returns the open invoices with their last recorded level; the
        lateness and the earned step are derived per row.
        """
        rows = movements(
            self._database,
            "SELECT b.invoice_id AS id,b.number,b.lease_id,min(b.due_date) AS due_date, "
            "COALESCE((SELECT max(d.level) FROM dunning_events d "
            "WHERE d.invoice_id=b.invoice_id AND d.sent_on<=(SELECT day FROM cutoff)),0) "
            "AS recorded_level FROM aged b WHERE b.status IN (?,?) "
            "GROUP BY b.invoice_id ORDER BY min(b.due_date),b.number",
            (InvoiceStatus.ISSUED.value, InvoiceStatus.PART_PAID.value),
            through=today,
        )
        result: list[InvoiceDunning] = []
        for row in rows:
            days_past_due = (today - date.fromisoformat(row["due_date"])).days
            verdict = assess(
                invoice_id=row["id"],
                days_past_due=days_past_due,
                recorded_level=row["recorded_level"],
                ladder=self._ladder,
            )
            if verdict is None:
                continue
            result.append(
                InvoiceDunning(
                    invoice_id=row["id"],
                    number=row["number"],
                    lease_id=row["lease_id"],
                    days_past_due=days_past_due,
                    recorded_level=verdict.recorded_level,
                    earned_level=verdict.earned_level,
                    label=verdict.label,
                    needs_action=verdict.needs_action,
                )
            )
        return result
