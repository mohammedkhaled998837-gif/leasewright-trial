"""Guarantors: the parties standing behind a lease, and their terms.

A guarantee is read at the end of a lease, when someone has to decide how much
of what the tenant still owes can be asked of the guarantor. Keeping it apart
from the lease's own terms makes that read obvious.
"""

from __future__ import annotations

from datetime import date

from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.lease import Guarantor
from leasewright.store.base import require_row
from leasewright.wiring import AuditedComponent


class GuarantorStore(AuditedComponent):
    """Guarantors on a lease, each with an optional cap and expiry."""

    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        party_id: int,
        cap_cents: int | None = None,
        expires_on: date | None = None,
    ) -> Guarantor:
        if cap_cents is not None and cap_cents < 0:
            raise UnusableInput("a guarantee cap must not be negative", field="cap_cents")
        if cap_cents == 0:
            # Zero and "no cap" read the same on a lease file and mean opposite things at the end
            # of a tenancy, so the empty cap is spelled by leaving the number out.
            raise UnusableInput(
                "a guarantee capped at zero covers nothing; leave the cap empty for no cap",
                field="cap_cents",
            )
        lease_rows = self._database.query(
            "SELECT id, code, start_date FROM leases WHERE id = ?", (lease_id,)
        )
        if not lease_rows:
            raise NotFound("lease", lease_id)
        if expires_on is not None and expires_on < date.fromisoformat(lease_rows[0]["start_date"]):
            # A guarantee that has run out before the tenancy begins stands behind nothing, and
            # the file would read as covered until the day someone tried to call on it.
            raise RuleViolation(
                f"the guarantee expires on {expires_on.isoformat()}, before lease "
                f"{lease_rows[0]['code']} starts on {lease_rows[0]['start_date']}",
                lease_code=str(lease_rows[0]["code"]),
            )
        party_rows = self._database.query("SELECT id FROM parties WHERE id = ?", (party_id,))
        if not party_rows:
            raise NotFound("party", party_id)
        existing = self._database.query(
            "SELECT id FROM lease_guarantors WHERE lease_id = ? AND party_id = ?",
            (lease_id, party_id),
        )
        if existing:
            raise Conflict(
                f"party {party_id} already guarantees lease {lease_id}", lease_id=lease_id
            )
        expiry = None if expires_on is None else expires_on.isoformat()
        with self._database.transaction():
            guarantor_id = self.insert_audited(
                table="lease_guarantors",
                values={
                    "lease_id": lease_id,
                    "party_id": party_id,
                    "cap_cents": cap_cents,
                    "expires_on": expiry,
                    "created_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=lease_id,
                action="guarantor_added",
                details={"party_id": party_id, "cap_cents": cap_cents, "expires_on": expiry},
            )
        return self.get(guarantor_id)

    def get(self, guarantor_id: int) -> Guarantor:
        rows = self._database.query("SELECT * FROM lease_guarantors WHERE id = ?", (guarantor_id,))
        return Guarantor.from_row(require_row(rows[0] if rows else None, "guarantor", guarantor_id))

    def all(self, lease_id: int) -> list[Guarantor]:
        rows = self._database.query(
            "SELECT * FROM lease_guarantors WHERE lease_id = ? ORDER BY id", (lease_id,)
        )
        return [Guarantor.from_row(row) for row in rows]

    def remove(self, guarantor_id: int, *, actor: str, occurred_at: str) -> None:
        with self._database.transaction():
            guarantor = self.get(guarantor_id)
            self._database.execute("DELETE FROM lease_guarantors WHERE id = ?", (guarantor_id,))
            self._audit.record(
                actor=actor,
                occurred_at=occurred_at,
                entity="lease",
                entity_id=guarantor.lease_id,
                action="guarantor_removed",
                details={"party_id": guarantor.party_id},
            )

    def names(self, lease_id: int) -> dict[int, str]:
        """Party names for every guarantor on the lease, in one query."""
        rows = self._database.query(
            "SELECT g.party_id, p.legal_name FROM lease_guarantors g "
            "JOIN parties p ON p.id = g.party_id WHERE g.lease_id = ?",
            (lease_id,),
        )
        return {row["party_id"]: row["legal_name"] for row in rows}
