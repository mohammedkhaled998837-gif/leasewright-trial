"""The rows that will cost someone money later: leases whose terms contradict themselves.

Every report in the tool answers a question about money. This one answers a question about the data
the other reports are built on, and it exists because the expensive mistakes in a lease file are
quiet: a rent charge sitting on top of base rent, a step dated after the term ended, a lease running
with no deposit behind it. Each finding names the lease and the row, so the fix is a click away
rather than a hunt.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from leasewright.models.enums import ChargeKind
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, "
    "l.base_rent_cents, l.deposit_cents, p.code AS property_code, pt.legal_name AS tenant, "
    "pt.email AS tenant_email, pt.phone AS tenant_phone "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

STEPS_SQL = (
    "SELECT e.lease_id, e.effective_date FROM lease_escalations e "
    "JOIN leases l ON l.id = e.lease_id WHERE l.status IN ('active', 'holdover')"
)

CHARGES_SQL = (
    "SELECT lc.lease_id, cc.code AS charge_code, cc.kind AS charge_kind, lc.start_date "
    "FROM lease_charges lc JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "JOIN leases l ON l.id = lc.lease_id WHERE l.status IN ('active', 'holdover')"
)

HIGH = "high"
MEDIUM = "medium"


@dataclass(frozen=True)
class Finding:
    """One contradiction between two rows, stated so it can be checked without re-deriving it."""

    code: str
    severity: str
    lease_code: str
    tenant: str
    property_code: str
    detail: str

    @property
    def is_high(self) -> bool:
        return self.severity == HIGH


def _finding(lease: sqlite3.Row, *, code: str, severity: str, detail: str) -> Finding:
    """One finding against the lease it was read from, so the row is never re-queried."""
    return Finding(
        code=code,
        severity=severity,
        lease_code=lease["lease_code"],
        tenant=lease["tenant"],
        property_code=lease["property_code"],
        detail=detail,
    )


class DataAuditService(AuditedComponent):
    """The running leases, read against their own charges, steps and deposits."""

    def findings(self, *, as_of: date, property_code: str | None = None) -> list[Finding]:
        leases = self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        if not leases:
            return []
        steps: dict[int, list[str]] = {}
        for row in self._database.query(STEPS_SQL):
            steps.setdefault(int(row["lease_id"]), []).append(row["effective_date"])
        charges: dict[int, list[tuple[str, str, str]]] = {}
        for row in self._database.query(CHARGES_SQL):
            charges.setdefault(int(row["lease_id"]), []).append(
                (row["charge_code"], row["charge_kind"], row["start_date"])
            )
        found: list[Finding] = []
        for lease in leases:
            lease_id = int(lease["lease_id"])
            found.extend(
                self._lease_findings(lease, steps.get(lease_id, []), charges.get(lease_id, []))
            )
        return sorted(found, key=lambda item: (not item.is_high, item.lease_code, item.code))

    def _lease_findings(
        self,
        lease: sqlite3.Row,
        step_dates: list[str],
        charge_rows: list[tuple[str, str, str]],
    ) -> list[Finding]:
        """Everything wrong with one lease, read against the rows that reference it."""
        found: list[Finding] = []
        term_end = lease["end_date"]
        if not lease["tenant_email"] and not lease["tenant_phone"]:
            found.append(
                _finding(
                    lease,
                    code="no-contact-details",
                    severity=HIGH,
                    detail=(
                        "the tenant has neither an email nor a phone number, so a dunning letter"
                        " or a renewal notice has nowhere to go"
                    ),
                )
            )
        if int(lease["deposit_cents"]) == 0:
            found.append(
                _finding(
                    lease,
                    code="no-deposit",
                    severity=MEDIUM,
                    detail="the lease runs with no deposit recorded against it",
                )
            )
        if term_end is not None:
            for day in sorted(day for day in step_dates if day > term_end):
                found.append(
                    _finding(
                        lease,
                        code="step-past-term",
                        severity=HIGH,
                        detail=(
                            f"a rent step is dated {day}, after the term ends on {term_end},"
                            " so it can never be billed"
                        ),
                    )
                )
        for charge_code, charge_kind, start_date in charge_rows:
            if term_end is not None and start_date > term_end:
                found.append(
                    _finding(
                        lease,
                        code="charge-after-term",
                        severity=HIGH,
                        detail=(
                            f"charge {charge_code} starts on {start_date}, after the term ends on"
                            f" {term_end}, so it can never be billed"
                        ),
                    )
                )
                continue
            if charge_kind != ChargeKind.RENT.value or int(lease["base_rent_cents"]) <= 0:
                continue
            found.append(
                _finding(
                    lease,
                    code="rent-charge-on-base-rent",
                    severity=HIGH,
                    detail=(
                        f"charge {charge_code} from {start_date} bills rent on a lease that"
                        " already bills base rent, so every invoice shows rent twice"
                    ),
                )
            )
        return found

    def totals(self, findings: list[Finding]) -> tuple[int, int]:
        """How many findings there are, and how many of them are the expensive kind."""
        return len(findings), sum(1 for finding in findings if finding.is_high)
