"""What the open invoices are expected to bring in, week by week, from the dates they fall due.

The cash position says what is in the bank today. A manager planning a payment run asks the other
question: what is coming, and when. Every open invoice already carries a due date, so this is a read
of the balances the ageing report uses, bucketed by the week the money is due, with anything already
past due sitting in the first week because that is the money being chased now.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.errors import UnusableInput
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

OPEN_SQL = (
    "SELECT b.due_date, b.outstanding_cents "
    "FROM aged b "
    "JOIN leases l ON l.id = b.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE b.status IN ('issued', 'part_paid') AND b.outstanding_cents > 0 "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY b.due_date"
)

DAYS_IN_WEEK = 7
DEFAULT_WEEKS = 13


@dataclass(frozen=True)
class WeekBucket:
    """One week of expected receipts, with the money already overdue named separately."""

    week_start: date
    week_end: date
    invoices: int
    due_cents: Cents
    overdue_cents: Cents

    @property
    def total_cents(self) -> Cents:
        return self.due_cents + self.overdue_cents


@dataclass(frozen=True)
class ForecastTotals:
    """The window added up, and what falls outside it."""

    expected_cents: Cents
    overdue_cents: Cents
    beyond_cents: Cents


class CashForecastService(AuditedComponent):
    """Open invoices read against the day they fall due."""

    def weeks(
        self,
        *,
        as_of: date,
        weeks: int = DEFAULT_WEEKS,
        property_code: str | None = None,
    ) -> tuple[list[WeekBucket], Cents]:
        """The next ``weeks`` weeks of expected receipts, and what falls past the window."""
        if weeks < 1:
            raise UnusableInput("a forecast needs at least one week", field="weeks")
        buckets = [{"invoices": 0, "due": 0, "overdue": 0} for _ in range(weeks)]
        beyond = 0
        for row in movements(
            self._database, OPEN_SQL, (property_code, property_code), through=as_of
        ):
            due_on = date.fromisoformat(row["due_date"])
            amount = int(row["outstanding_cents"])
            if due_on < as_of:
                buckets[0]["overdue"] += amount
                buckets[0]["invoices"] += 1
                continue
            index = (due_on - as_of).days // DAYS_IN_WEEK
            if index >= weeks:
                beyond += amount
                continue
            buckets[index]["due"] += amount
            buckets[index]["invoices"] += 1
        rows = [
            WeekBucket(
                week_start=as_of + timedelta(days=DAYS_IN_WEEK * position),
                week_end=as_of + timedelta(days=DAYS_IN_WEEK * position + DAYS_IN_WEEK - 1),
                invoices=bucket["invoices"],
                due_cents=bucket["due"],
                overdue_cents=bucket["overdue"],
            )
            for position, bucket in enumerate(buckets)
        ]
        return rows, beyond

    def totals(self, rows: list[WeekBucket], beyond: Cents) -> ForecastTotals:
        """What is expected inside the window, what is overdue, and what falls past it."""
        return ForecastTotals(
            expected_cents=sum(row.total_cents for row in rows),
            overdue_cents=sum(row.overdue_cents for row in rows),
            beyond_cents=beyond,
        )


@dataclass(frozen=True)
class MonthBucket:
    """One month of expected receipts, added up from the weeks that fall in it."""

    month: str
    invoices: int
    due_cents: Cents
    overdue_cents: Cents

    @property
    def total_cents(self) -> Cents:
        """What the month is expected to bring in, due and overdue together."""
        return self.due_cents + self.overdue_cents


def by_month(rows: list[WeekBucket]) -> list[MonthBucket]:
    """The forecast per month, earliest first, which is how a cash plan is written."""
    grouped: dict[str, list[WeekBucket]] = {}
    for row in rows:
        grouped.setdefault(row.week_start.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthBucket(
                month=month,
                invoices=sum(line.invoices for line in lines),
                due_cents=sum(line.due_cents for line in lines),
                overdue_cents=sum(line.overdue_cents for line in lines),
            )
            for month, lines in grouped.items()
        ),
        key=lambda item: item.month,
    )
