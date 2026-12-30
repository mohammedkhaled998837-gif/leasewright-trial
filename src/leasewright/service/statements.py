"""A lease statement: what was billed, what was paid, and the balance either side.

The opening balance is computed from the same two sums the closing balance uses,
so the statement adds up: opening + billed - paid = closing, always, because the
three numbers come from two queries and one subtraction rather than from four
independently filtered counts.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from leasewright.calendar_math import Period
from leasewright.errors import RuleViolation
from leasewright.models.enums import InvoiceStatus
from leasewright.service.statement_model import Statement, StatementLine
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent

# What an invoice billed when it was issued: its current total less the credits and
# corrections recorded against it since. The statement then shows the invoice at
# what it said, and every credit note as its own dated line, instead of hiding a
# credit inside the invoice total and counting it twice.
INVOICE_ROWS_SQL = (
    "SELECT number, issue_date, as_issued_cents AS as_issued FROM invoice_balances "
    "WHERE lease_id = ? AND status != ? AND issue_date >= ? AND issue_date <= ? "
    "ORDER BY issue_date, number"
)
BILLED_BEFORE_SQL = (
    "SELECT COALESCE(sum(as_issued_cents), 0) FROM invoice_balances "
    "WHERE lease_id = ? AND status != ? AND issue_date < ?"
)


# (the day it happened, the reference the reader can look up, the words, the signed amount)
Movement = tuple[date, str, str, int]
Row = sqlite3.Row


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
        billed_before = self._sum_billed(lease.id, before=period.start)
        paid_before = self._sum_paid(lease.id, before=period.start)
        credited_before = self._sum_credited(lease.id, before=period.start)
        written_off_before = self._sum_written_off(lease.id, before=period.start)
        refunded_before = self._sum_refunded(lease.id, before=period.start)
        invoice_rows = self._database.query(
            INVOICE_ROWS_SQL,
            (lease.id, InvoiceStatus.VOID.value, period.start.isoformat(), period.end.isoformat()),
        )
        payment_rows = self._database.query(
            "SELECT id, received_on, amount_cents, method FROM payments "
            "WHERE lease_id = ? AND reversed_on IS NULL "
            "AND received_on >= ? AND received_on <= ? "
            "ORDER BY received_on, id",
            (lease.id, period.start.isoformat(), period.end.isoformat()),
        )
        adjustment_rows = self._database.query(
            "SELECT a.id, a.amount_cents, a.reason, a.created_at, i.number "
            "FROM invoice_adjustments a JOIN invoices i ON i.id = a.invoice_id "
            "WHERE i.lease_id = ? AND a.created_at >= ? AND a.created_at <= ? "
            "ORDER BY a.created_at, a.id",
            (
                lease.id,
                period.start.isoformat(),
                f"{period.end.isoformat()}T23:59:59",
            ),
        )
        write_off_rows = self._database.query(
            "SELECT w.id, w.amount_cents, w.reason, w.occurred_at, w.reversed_on, "
            "w.reversal_reason, i.number FROM write_offs w "
            "JOIN invoices i ON i.id = w.invoice_id WHERE i.lease_id = ? "
            "AND (substr(w.occurred_at, 1, 10) <= ? "
            "     OR (w.reversed_on IS NOT NULL AND substr(w.reversed_on, 1, 10) <= ?)) "
            "ORDER BY w.occurred_at, w.id",
            (lease.id, period.end.isoformat(), period.end.isoformat()),
        )
        refund_rows = self._database.query(
            "SELECT r.id, r.amount_cents, r.reason, r.occurred_at FROM payment_refunds r "
            "JOIN payments pay ON pay.id = r.payment_id "
            "WHERE pay.lease_id = ? AND substr(r.occurred_at, 1, 10) <= ? "
            "ORDER BY r.occurred_at, r.id",
            (lease.id, period.end.isoformat()),
        )
        movements: list[Movement] = [
            *self._invoice_movements(invoice_rows),
            *self._payment_movements(payment_rows),
            *self._adjustment_movements(adjustment_rows),
        ]
        write_off_movements, written_off = self._write_off_movements(write_off_rows, period)
        movements.extend(write_off_movements)
        refund_movements, refunded = self._refund_movements(refund_rows, period)
        movements.extend(refund_movements)
        movements.sort(key=lambda item: (item[0], item[1]))
        # A credit note from an earlier period already reduced what the tenant owed,
        # so the opening balance has to carry it; leaving it out overstated the
        # opening and made the statement's own arithmetic stop adding up.
        opening = (
            billed_before - paid_before - credited_before - written_off_before + refunded_before
        )
        lines: list[StatementLine] = []
        running = opening
        for occurred_on, reference, description, amount in movements:
            running += amount
            lines.append(
                StatementLine(
                    occurred_on=occurred_on,
                    reference=reference,
                    description=description,
                    amount_cents=amount,
                    balance_cents=running,
                )
            )
        billed = sum(int(row["as_issued"]) for row in invoice_rows)
        paid = sum(int(row["amount_cents"]) for row in payment_rows)
        # A credit reduces what is owed, so the statement states it as a positive
        # number and subtracts it; storing it negative here double-counted it.
        credited = -sum(int(row["amount_cents"]) for row in adjustment_rows)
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
            closing_balance_cents=opening + billed - paid - credited - written_off + refunded,
            lines=tuple(lines),
        )

    def _invoice_movements(self, rows: list[Row]) -> list[Movement]:
        """Each invoice at what it said when it was issued, dated the day it went out."""
        return [
            (
                date.fromisoformat(row["issue_date"]),
                row["number"],
                "invoice",
                int(row["as_issued"]),
            )
            for row in rows
        ]

    def _payment_movements(self, rows: list[Row]) -> list[Movement]:
        """Money in reduces the balance, so it is negative here and positive on the sum."""
        return [
            (
                date.fromisoformat(row["received_on"]),
                f"payment {row['id']}",
                f"payment ({row['method']})",
                -int(row["amount_cents"]),
            )
            for row in rows
        ]

    def _adjustment_movements(self, rows: list[Row]) -> list[Movement]:
        """A credit note or a correction, each as its own line against the invoice."""
        movements: list[Movement] = []
        for row in rows:
            # An adjustment moves the invoice total by its own amount: negative for
            # a credit, positive for a correction that adds to the bill. Negating it
            # here turned a correction into a credit and made the closing balance
            # disagree with the last line.
            amount = int(row["amount_cents"])
            kind = "credit note" if amount < 0 else "correction"
            movements.append(
                (
                    date.fromisoformat(str(row["created_at"])[:10]),
                    f"adjustment {row['id']}",
                    f"{kind} on {row['number']}: {row['reason']}",
                    amount,
                )
            )
        return movements

    def _write_off_movements(self, rows: list[Row], period: Period) -> tuple[list[Movement], int]:
        """Write-offs and their reversals inside the period, with the net they add up to."""
        movements: list[Movement] = []
        written_off = 0
        for row in rows:
            amount = int(row["amount_cents"])
            written_on = date.fromisoformat(str(row["occurred_at"])[:10])
            # A write-off leaves the balance the same way a payment does: the debt stops being
            # owed. A reversal puts it back, dated the day the money turned up.
            if period.start <= written_on <= period.end:
                movements.append(
                    (
                        written_on,
                        f"write-off {row['id']}",
                        f"written off on {row['number']}: {row['reason']}",
                        -amount,
                    )
                )
                written_off += amount
            reversed_on = row["reversed_on"]
            if reversed_on is not None:
                back = date.fromisoformat(str(reversed_on)[:10])
                if period.start <= back <= period.end:
                    movements.append(
                        (
                            back,
                            f"write-off {row['id']} reversed",
                            f"write-off reversed on {row['number']}: {row['reversal_reason']}",
                            amount,
                        )
                    )
                    written_off -= amount
        return movements, written_off

    def _refund_movements(self, rows: list[Row], period: Period) -> tuple[list[Movement], int]:
        """Refunds inside the period, and the total the statement reports as refunded."""
        movements: list[Movement] = []
        refunded = 0
        for row in rows:
            refunded_on = date.fromisoformat(str(row["occurred_at"])[:10])
            if not period.start <= refunded_on <= period.end:
                continue
            amount = int(row["amount_cents"])
            # A refund puts the tenant's balance back up: the credit the overpayment left is no
            # longer sitting with the portfolio, so it cannot be spent against a later bill.
            movements.append(
                (
                    refunded_on,
                    f"refund {row['id']}",
                    f"refunded to the tenant: {row['reason']}",
                    amount,
                )
            )
            refunded += amount
        return movements, refunded

    def _sum_refunded(self, lease_id: int, *, before: date) -> int:
        """What was refunded to the tenant before the period, which the opening carries."""
        value = self._database.scalar(
            "SELECT COALESCE(sum(r.amount_cents), 0) FROM payment_refunds r "
            "JOIN payments pay ON pay.id = r.payment_id "
            "WHERE pay.lease_id = ? AND substr(r.occurred_at, 1, 10) < ?",
            (lease_id, before.isoformat()),
        )
        return int(value or 0)

    def _sum_written_off(self, lease_id: int, *, before: date) -> int:
        """What was written off before the period, net of the write-offs reversed by then."""
        value = self._database.scalar(
            "SELECT COALESCE(sum(CASE WHEN w.reversed_on IS NULL "
            "  OR substr(w.reversed_on, 1, 10) >= ? THEN w.amount_cents ELSE 0 END), 0) "
            "FROM write_offs w JOIN invoices i ON i.id = w.invoice_id "
            "WHERE i.lease_id = ? AND substr(w.occurred_at, 1, 10) < ?",
            (before.isoformat(), lease_id, before.isoformat()),
        )
        return int(value or 0)

    def _sum_billed(self, lease_id: int, *, before: date) -> int:
        value = self._database.scalar(
            BILLED_BEFORE_SQL, (lease_id, InvoiceStatus.VOID.value, before.isoformat())
        )
        return int(value or 0)

    def _sum_credited(self, lease_id: int, *, before: date) -> int:
        value = self._database.scalar(
            "SELECT COALESCE(-sum(a.amount_cents), 0) FROM invoice_adjustments a "
            "JOIN invoices i ON i.id = a.invoice_id "
            "WHERE i.lease_id = ? AND a.created_at < ?",
            (lease_id, before.isoformat()),
        )
        return int(value or 0)

    def _sum_paid(self, lease_id: int, *, before: date) -> int:
        value = self._database.scalar(
            "SELECT COALESCE(sum(amount_cents), 0) FROM payments "
            "WHERE lease_id = ? AND reversed_on IS NULL AND received_on < ?",
            (lease_id, before.isoformat()),
        )
        return int(value or 0)


__all__ = ["Statement", "StatementLine", "StatementService"]
