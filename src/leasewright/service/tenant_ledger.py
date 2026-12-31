"""One tenant's open invoices: how late each one is and what has been sent.

The arrears report totals a lease; the statement shows the movements. This is the
page a credit controller keeps open: every open invoice on its own line, its bucket,
and the last reminder that went out for it, so the next call starts from the record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.service.reports import bucket_for
from leasewright.wiring import AuditedComponent

LEDGER_SQL = """
SELECT a.number,a.period_start,a.period_end,a.due_date,a.status,
       a.outstanding_cents + CASE WHEN a.due_date=first_due
           THEN b.total_cents-b.outstanding_cents ELSE 0 END AS total_cents,
       CASE WHEN a.due_date=first_due THEN b.applied_cents ELSE 0 END AS applied,
       a.outstanding_cents AS outstanding,
       (SELECT max(e.sent_on) FROM dunning_events e WHERE e.invoice_id=a.invoice_id
          AND e.sent_on<=(SELECT day FROM cutoff)) AS last_reminder,
       (SELECT max(e.level) FROM dunning_events e WHERE e.invoice_id=a.invoice_id
          AND e.sent_on<=(SELECT day FROM cutoff)) AS last_level
FROM (SELECT *,min(due_date) OVER (PARTITION BY invoice_id) AS first_due FROM aged) a
JOIN balances b USING(invoice_id)
WHERE a.lease_id=? AND a.status IN ('issued','part_paid')
ORDER BY a.due_date,a.number
"""


@dataclass(frozen=True)
class LedgerRow:
    number: str
    period_start: date
    period_end: date
    due_date: date
    status: str
    total_cents: Cents
    paid_cents: Cents
    outstanding_cents: Cents
    days_late: int
    bucket: str
    last_reminder: date | None
    last_level: int | None


@dataclass(frozen=True)
class LedgerBucketTotal:
    """One age bucket of a lease's open invoices: how many and what they come to."""

    bucket: str
    invoices: int
    outstanding_cents: Cents
    worst_days: int


class TenantLedgerService(AuditedComponent):
    """One query for the lease's open invoices; the bucket comes from the lateness."""

    def ledger(self, *, lease_id: int, as_of: date, min_days_late: int = 0) -> list[LedgerRow]:
        rows = movements(self._database, LEDGER_SQL, (lease_id,), through=as_of)
        result: list[LedgerRow] = []
        for row in rows:
            total = int(row["total_cents"])
            paid = int(row["applied"])
            outstanding = int(row["outstanding"])
            if outstanding <= 0:
                continue
            days_late = max((as_of - date.fromisoformat(row["due_date"])).days, 0)
            result.append(
                LedgerRow(
                    number=row["number"],
                    period_start=date.fromisoformat(row["period_start"]),
                    period_end=date.fromisoformat(row["period_end"]),
                    due_date=date.fromisoformat(row["due_date"]),
                    status=row["status"],
                    total_cents=total,
                    paid_cents=paid,
                    outstanding_cents=outstanding,
                    days_late=days_late,
                    bucket=bucket_for(days_late),
                    last_reminder=(
                        None
                        if row["last_reminder"] is None
                        else date.fromisoformat(row["last_reminder"])
                    ),
                    last_level=None if row["last_level"] is None else int(row["last_level"]),
                )
            )
        return [row for row in result if row.days_late >= min_days_late]

    def by_bucket(self, rows: list[LedgerRow]) -> list[LedgerBucketTotal]:
        """The open invoices added up by age bucket, which is how a chase list is worked."""
        grouped: dict[str, list[LedgerRow]] = {}
        for row in rows:
            grouped.setdefault(row.bucket, []).append(row)
        return sorted(
            (
                LedgerBucketTotal(
                    bucket=bucket,
                    invoices=len(items),
                    outstanding_cents=sum(item.outstanding_cents for item in items),
                    worst_days=max(item.days_late for item in items),
                )
                for bucket, items in grouped.items()
            ),
            key=lambda item: -item.worst_days,
        )


@dataclass(frozen=True)
class LedgerMonth:
    """One month of a lease's invoices: how many are open and what they still owe."""

    month: str
    invoices: int
    outstanding_cents: Cents


def by_month(rows: list[LedgerRow]) -> list[LedgerMonth]:
    """The open invoices added up by the month they billed, earliest month first."""
    grouped: dict[str, list[LedgerRow]] = {}
    for row in rows:
        grouped.setdefault(row.period_start.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            LedgerMonth(
                month=month,
                invoices=len(items),
                outstanding_cents=sum(item.outstanding_cents for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )
