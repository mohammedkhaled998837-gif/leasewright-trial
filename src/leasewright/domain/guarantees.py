"""What a guarantor actually covers, once the cap and the expiry are applied.

A guarantee is not a second tenant. It answers one question at the end of a
lease: of the money the tenant still owes, how much can the landlord ask the
guarantor for. A cap limits the answer, an expiry date ends it, and neither is
allowed to make the guarantor cover more than the arrears themselves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.models.lease import Guarantor
from leasewright.money import Cents


@dataclass(frozen=True)
class GuaranteeCoverage:
    party_id: int
    name: str
    cap_cents: int | None
    expires_on: date | None
    covered_cents: Cents

    @property
    def limited_by(self) -> str:
        """Which term decided the coverage, so a report can say why."""
        if self.covered_cents == 0:
            return "expired" if self.expires_on is not None else "nothing owed"
        if self.cap_cents is not None and self.covered_cents == self.cap_cents:
            return "cap"
        return "full"


def coverage_for(
    *,
    guarantor: Guarantor,
    name: str,
    outstanding_cents: Cents,
    as_of: date,
) -> GuaranteeCoverage:
    """The part of ``outstanding_cents`` this guarantor stands behind on ``as_of``."""
    if outstanding_cents <= 0 or (
        guarantor.expires_on is not None and as_of > guarantor.expires_on
    ):
        covered = 0
    elif guarantor.cap_cents is None:
        covered = outstanding_cents
    else:
        covered = min(guarantor.cap_cents, outstanding_cents)
    return GuaranteeCoverage(
        party_id=guarantor.party_id,
        name=name,
        cap_cents=guarantor.cap_cents,
        expires_on=guarantor.expires_on,
        covered_cents=covered,
    )
