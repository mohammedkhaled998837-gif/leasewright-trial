"""Whether a month is ready to close, stated as the items a person checks before closing it.

Closing a month is a judgement, and the judgement rests on a handful of facts: was everything
billed, is any cash still unapplied, does anything stand in arrears, did units stand empty, and
are there rent steps nobody has billed yet. Each of those lives in its own report, so the person
closing the month opens five of them; this reads the same services and states the five lines with
a verdict, so nothing is missed by forgetting to look.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import format_cents
from leasewright.service.arrears import ArrearsService
from leasewright.service.cash_receipts import CashReceiptsService
from leasewright.service.movements import movements
from leasewright.service.register import RegisterService
from leasewright.service.vacancy import VacancyService
from leasewright.wiring import AuditedComponent

READY = "ready"
ATTENTION = "attention"

DRAFTS_SQL = (
    "SELECT count(*) AS drafts FROM base i JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE i.status = 'draft' AND i.posting_day BETWEEN ? AND ? AND (? IS NULL OR p.code = ?)"
)


@dataclass(frozen=True)
class CloseCheckRow:
    """One thing to look at before the month is closed, and what it found."""

    check: str
    state: str
    detail: str


class CloseCheckService(AuditedComponent):
    """The five reports a month close reads, read once, with a verdict on each."""

    def checks(
        self, *, period_start: date, period_end: date, property_code: str | None = None
    ) -> list[CloseCheckRow]:
        register = RegisterService(self._database, self._audit).register(
            from_date=period_start, to_date=period_end, property_code=property_code
        )
        billed = sum(row.invoices for row in register)
        drafts = int(
            movements(
                self._database,
                DRAFTS_SQL,
                (period_start.isoformat(), period_end.isoformat(), property_code, property_code),
            )[0]["drafts"]
        )
        open_money = sum(row.outstanding_cents for row in register)
        receipts = CashReceiptsService(self._database, self._audit).receipts(
            period_start=period_start, period_end=period_end, property_code=property_code
        )
        unapplied = sum(row.unapplied_cents for row in receipts)
        arrears = ArrearsService(self._database, self._audit).by_lease(
            as_of=period_end, property_code=property_code
        )
        outstanding = sum(row.outstanding_cents for row in arrears)
        gaps = VacancyService(self._database, self._audit).vacancies(
            period_start=period_start, period_end=period_end, property_code=property_code
        )
        empty_days = sum(gap.days for gap in gaps)
        return [
            CloseCheckRow(
                check="billing",
                state=READY if billed > 0 and not drafts else ATTENTION,
                detail=f"{billed} invoice(s) billed in the month"
                + (f", {drafts} still a draft and not counted" if drafts else ""),
            ),
            CloseCheckRow(
                check="unapplied cash",
                state=READY if unapplied == 0 else ATTENTION,
                detail=f"{format_cents(unapplied)} received but not applied",
            ),
            CloseCheckRow(
                check="open money",
                state=READY if open_money == 0 else ATTENTION,
                detail=f"{format_cents(open_money)} still open on the month's invoices",
            ),
            CloseCheckRow(
                check="arrears",
                state=READY if outstanding == 0 else ATTENTION,
                detail=f"{format_cents(outstanding)} outstanding at the month end",
            ),
            CloseCheckRow(
                check="vacancy",
                state=READY if empty_days == 0 else ATTENTION,
                detail=f"{empty_days} day(s) of empty space inside the month",
            ),
        ]

    def verdict(self, rows: list[CloseCheckRow]) -> str:
        """The month is ready when every line is, and the line that is not says why."""
        blocked = [row for row in rows if row.state != READY]
        if not blocked:
            return "the month is ready to close"
        return f"{len(blocked)} item(s) to look at: " + ", ".join(row.check for row in blocked)
