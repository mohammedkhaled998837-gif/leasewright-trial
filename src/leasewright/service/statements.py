"""Tenant statements and carried balances from the same signed movements."""

from __future__ import annotations

import sqlite3
from datetime import date

from leasewright.calendar_math import Period
from leasewright.errors import RuleViolation
from leasewright.service.movements import movements
from leasewright.service.statement_model import Statement, StatementLine
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent

# What an invoice billed when it was issued: its current total less the credits and
# corrections recorded against it since. The statement then shows the invoice at
# what it said, and every credit note as its own dated line, instead of hiding a
# credit inside the invoice total and counting it twice.


def _label(row: sqlite3.Row) -> tuple[str, str]:
    kind, ref, number, reason = row["kind"], row["ref"], row["number"], row["reason"]
    if kind in {"invoice", "void"}:
        return number, "invoice" if kind == "invoice" else "invoice voided"
    if kind == "payment":
        return f"payment {ref}", f"payment ({reason})"
    if kind == "reversal":
        return f"payment {ref} reversed", f"payment reversed: {reason}"
    if kind == "refund":
        return f"refund {ref}", f"refunded to the tenant: {reason}"
    if row["account"] == "loss":
        reversed_suffix = "" if kind == "write-off" else " reversed"
        description = "written off" if kind == "write-off" else kind
        return f"write-off {ref}{reversed_suffix}", f"{description} on {number}: {reason}"
    return f"adjustment {ref}", f"{kind} on {number}: {reason}"


class StatementService(AuditedComponent):
    def build(self, *, lease_code: str, period: Period) -> Statement:
        """Build the statement for one lease over a closed date range."""
        lease = LeaseStore(self._database, self._audit).by_code(lease_code)
        tenant = self._database.scalar(
            "SELECT legal_name FROM parties WHERE id = ?", (lease.party_id,)
        )
        if tenant is None:
            raise RuleViolation(
                f"lease {lease_code} references a missing tenant", lease_code=lease_code
            )
        rows = movements(
            self._database,
            "SELECT * FROM through_day WHERE lease_id=? AND account!='application' "
            "ORDER BY day, CASE kind WHEN 'invoice' THEN 0 WHEN 'void' THEN 2 ELSE 1 END,ref",
            (lease.id,),
            through=period.end,
        )
        opening = 0
        running = 0
        lines: list[StatementLine] = []
        billed = paid = credited = written_off = refunded = 0
        for row in rows:
            day = date.fromisoformat(row["day"])
            amount = int(row["amount_cents"])
            change = amount if row["account"] == "bill" else -amount
            running += change
            if day < period.start:
                opening = running
                continue
            reference, description = _label(row)
            lines.append(StatementLine(day, reference, description, change, running))
            if row["kind"] in {"invoice", "void"}:
                billed += amount
            elif row["account"] == "bill":
                credited -= amount
            elif row["account"] == "loss":
                written_off += amount
            elif row["kind"] == "refund":
                refunded -= amount
            else:
                paid += amount
        return Statement(
            lease_code=lease.code,
            tenant=str(tenant),
            period=period,
            opening_balance_cents=opening,
            billed_cents=billed,
            paid_cents=paid,
            credited_cents=credited,
            written_off_cents=written_off,
            refunded_cents=refunded,
            closing_balance_cents=running,
            lines=tuple(lines),
        )


__all__ = ["Statement", "StatementLine", "StatementService"]
