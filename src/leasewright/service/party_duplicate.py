"""Parties entered twice under the same legal name.

The same tenant on two codes is one tenant split in half: the concentration report counts two
smaller tenants, the aging report splits the debt, and a notice goes to one code and not the
other. The report groups the parties by their folded legal name and names every code in the group.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.wiring import AuditedComponent

DUPLICATE_SQL = (
    "SELECT lower(trim(legal_name)) AS folded, count(*) AS codes, "
    "group_concat(code, ', ') AS code_list, group_concat(legal_name, ' | ') AS names "
    "FROM parties GROUP BY lower(trim(legal_name)) HAVING count(*) > 1 ORDER BY folded"
)


@dataclass(frozen=True)
class DuplicateRow:
    """One legal name carried by more than one party code."""

    legal_name: str
    codes: int
    code_list: str
    names: str


@dataclass(frozen=True)
class DuplicateTotal:
    """How many parties there are, how many names repeat, and how many codes that adds up to."""

    parties: int
    repeated_names: int
    extra_codes: int


class PartyDuplicateService(AuditedComponent):
    """One query over the party table, grouped by the folded legal name."""

    def rows(self) -> tuple[list[DuplicateRow], DuplicateTotal]:
        found = self._database.query(DUPLICATE_SQL)
        rows = [
            DuplicateRow(
                legal_name=str(row["folded"]),
                codes=int(row["codes"]),
                code_list=str(row["code_list"]),
                names=str(row["names"]),
            )
            for row in found
        ]
        parties = int(self._database.scalar("SELECT count(*) FROM parties") or 0)
        total = DuplicateTotal(
            parties=parties,
            repeated_names=len(rows),
            extra_codes=sum(row.codes - 1 for row in rows),
        )
        return rows, total
