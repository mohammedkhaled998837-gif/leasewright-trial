"""What a credit note takes back: taxable supply and the tax on it.

A credit note reverses part of what an invoice billed, so it gives back tax at the rate that
invoice charged the day it was issued, not at today's rate: a rate that changed in July must
not rewrite what January credited. Both numbers are read off the invoice itself, so nothing
has to reconstruct a historical rate.

The credit carries one amount and the invoice carries many lines, so the split is
proportional: the credit reverses the invoice's taxable share of the supply it reverses, in
proportion to how much of the invoice was taxable. On an invoice that is wholly taxable that
is exactly a percentage, which is the case the report has to get right; on a mixed invoice it
is the honest apportionment rather than a claim about which line the tenant meant.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.money import apply_ratio


@dataclass(frozen=True)
class CreditSplit:
    """The supply a credit reverses, and the tax that goes back with it. Both negative."""

    taxable_cents: int
    tax_cents: int


def credit_split(
    *,
    amount_cents: int,
    subtotal_cents: int,
    taxable_base_cents: int,
    invoice_tax_cents: int,
    already_credited_tax_cents: int = 0,
) -> CreditSplit:
    """Split a credit note into the taxable supply it reverses and the tax it gives back.

    ``already_credited_tax_cents`` is the tax earlier credits on the same invoice gave back,
    stored negative. Neither number can take back more than the invoice charged, so no month
    can end up with negative tax or a negative taxable base.
    """
    if amount_cents >= 0 or subtotal_cents <= 0:
        return CreditSplit(0, 0)
    # A share of cents is a ratio of integers, so it is rounded the way every other amount in
    # the repository is: half away from zero. round() on the float breaks the tie to the even
    # cent and quietly gives back a cent less base and a cent less tax on such a credit.
    share = apply_ratio(abs(amount_cents), taxable_base_cents, subtotal_cents)
    share = min(share, taxable_base_cents)
    if share <= 0 or invoice_tax_cents <= 0:
        return CreditSplit(-share, 0)
    tax = apply_ratio(share, invoice_tax_cents, taxable_base_cents)
    remaining = invoice_tax_cents + already_credited_tax_cents
    return CreditSplit(-share, -min(tax, max(remaining, 0)))
