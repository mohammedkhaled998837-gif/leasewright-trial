"""What a renewal left behind on the lease it replaced.

The successor lease is created from the old rent and terms. The terms that hang off the
lease rather than the tenant - recurring charges, escalation steps still to come, a
concession window running past the term end - are separate rows, so a renewal could
drop them without anything saying so. This compares each successor with its
predecessor and lists the difference.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from leasewright.models.lease import Abatement
from leasewright.store.lease_terms import AbatementStore, EscalationStore, LeaseChargeStore
from leasewright.wiring import AuditedComponent

Row = sqlite3.Row

GAPS_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.end_date, pt.legal_name AS tenant, "
    "p.code AS property_code, s.id AS successor_id, s.code AS successor_code, "
    "s.start_date AS successor_start, s.end_date AS successor_end "
    "FROM lease_options o "
    "JOIN leases l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN leases s ON s.unit_id = l.unit_id AND s.start_date = date(l.end_date, '+1 day') "
    "WHERE o.kind = 'renewal' AND o.status = 'exercised' "
    "ORDER BY l.end_date, l.code"
)


@dataclass(frozen=True)
class RenewalGapRow:
    """A renewal where the successor did not inherit something the old lease carried."""

    lease_code: str
    successor_code: str
    tenant: str
    property_code: str
    missing_charges: tuple[str, ...]
    missing_escalations: int
    missing_abatements: int

    @property
    def has_gap(self) -> bool:
        return (
            bool(self.missing_charges)
            or bool(self.missing_escalations)
            or bool(self.missing_abatements)
        )


@dataclass(frozen=True)
class RenewalGapTotal:
    """The gaps of one property: how many renewals and what each one left behind."""

    property_code: str
    renewals: int
    missing_charges: int
    missing_escalations: int
    missing_abatements: int


class RenewalGapService(AuditedComponent):
    """Compares a successor lease with the lease it replaced."""

    def gaps(self) -> list[RenewalGapRow]:
        """What each successor did not inherit from the lease it replaced.

        The successor is created from the old lease's rent and terms, but the things
        that hang off the lease rather than the tenant - recurring charges, escalations
        still to come, an abatement that runs past the term end - are separate rows and
        were dropped silently. This lists them so the gap is a decision, not an accident.
        """
        charges = LeaseChargeStore(self._database, self._audit)
        escalations = EscalationStore(self._database, self._audit)
        abatements = AbatementStore(self._database, self._audit)
        found: list[RenewalGapRow] = []
        for row in self._database.query(GAPS_SQL):
            start = date.fromisoformat(row["successor_start"])
            end = None if row["successor_end"] is None else date.fromisoformat(row["successor_end"])
            found.append(
                RenewalGapRow(
                    lease_code=row["lease_code"],
                    successor_code=row["successor_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    missing_charges=self._missing_charges(charges, row, start=start),
                    missing_escalations=self._missing_escalations(escalations, row, start=start),
                    missing_abatements=self._missing_abatements(
                        abatements, row, start=start, end=end
                    ),
                )
            )
        return found

    def _missing_charges(
        self, charges: LeaseChargeStore, row: Row, *, start: date
    ) -> tuple[str, ...]:
        """The recurring charges on the old lease that the successor does not carry."""
        new_codes = {charge.charge_code_id for charge in charges.all(row["successor_id"])}
        return tuple(
            sorted(
                self._code_of(charge.charge_code_id)
                for charge in charges.all(row["lease_id"])
                if charge.charge_code_id not in new_codes
                and (charge.end_date is None or charge.end_date >= start)
            )
        )

    def _missing_escalations(self, escalations: EscalationStore, row: Row, *, start: date) -> int:
        """How many steps still to come on the old lease the successor does not repeat."""
        carried = {
            (item.effective_date, item.kind, item.percent_bp, item.amount_cents)
            for item in escalations.all(row["successor_id"])
        }
        return sum(
            1
            for item in escalations.all(row["lease_id"])
            if item.effective_date >= start
            and (item.effective_date, item.kind, item.percent_bp, item.amount_cents) not in carried
        )

    def _missing_abatements(
        self, abatements: AbatementStore, row: Row, *, start: date, end: date | None
    ) -> int:
        """How many abatement windows overlap the new term and are not carried into it."""
        carried = abatements.all(row["successor_id"])
        return len(
            [
                1
                for item in abatements.all(row["lease_id"])
                if item.end_date >= start
                and (end is None or item.start_date <= end)
                and not self._abatement_carried(item, carried, start=start, end=end)
            ]
        )

    def _abatement_carried(
        self,
        window: Abatement,
        carried: list[Abatement],
        *,
        start: date,
        end: date | None,
    ) -> bool:
        """Whether a carried window covers the part of ``window`` that falls in the new term.

        A renewal clips a straddling window to the new term, so the dates are not the
        old ones; what has to match is the share of rent given up over the overlap.
        """
        first = max(window.start_date, start)
        last = window.end_date if end is None else min(window.end_date, end)
        return any(
            item.percent_bp == window.percent_bp
            and item.start_date <= first
            and item.end_date >= last
            for item in carried
        )

    def _code_of(self, charge_code_id: int) -> str:
        row = self._database.query_one(
            "SELECT code FROM charge_codes WHERE id = ?", (charge_code_id,)
        )
        return "" if row is None else str(row["code"])

    def by_property(self, rows: list[RenewalGapRow]) -> list[RenewalGapTotal]:
        """The gaps added up per property, which is the list a property manager works."""
        grouped: dict[str, list[RenewalGapRow]] = {}
        for row in rows:
            if row.has_gap:
                grouped.setdefault(row.property_code, []).append(row)
        return [
            RenewalGapTotal(
                property_code=property_code,
                renewals=len(items),
                missing_charges=sum(1 for item in items if item.missing_charges),
                missing_escalations=sum(item.missing_escalations for item in items),
                missing_abatements=sum(item.missing_abatements for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]
