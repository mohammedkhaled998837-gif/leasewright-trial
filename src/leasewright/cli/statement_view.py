"""One rendering of a lease statement, used by both places that print one.

`dunning statement` and `report tenant-statement` show the same object; two
renderings would drift, and a statement whose totals read differently depending
on which command printed it is worse than no statement.
"""

from __future__ import annotations

from leasewright.cli.render import key_values, money_column, section, table
from leasewright.service.statements import Statement


def statement_text(statement: Statement) -> str:
    """The head, the dated movements and the totals a reader checks the maths with."""
    head = key_values(
        [
            ("lease", statement.lease_code),
            ("tenant", statement.tenant),
            ("period", f"{statement.period.start} to {statement.period.end}"),
            ("opening", money_column(statement.opening_balance_cents)),
        ]
    )
    body = table(
        ["date", "reference", "description", "amount", "balance"],
        [
            [
                line.occurred_on.isoformat(),
                line.reference,
                line.description,
                money_column(line.amount_cents),
                money_column(line.balance_cents),
            ]
            for line in statement.lines
        ],
    )
    totals = key_values(
        [
            ("billed", money_column(statement.billed_cents)),
            ("paid", money_column(statement.paid_cents)),
            ("credited", money_column(statement.credited_cents)),
            ("written off", money_column(statement.written_off_cents)),
            ("refunded", money_column(statement.refunded_cents)),
            ("closing", money_column(statement.closing_balance_cents)),
        ]
    )
    return section(head, body, totals)
