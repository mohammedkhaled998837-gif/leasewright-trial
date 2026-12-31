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
    already_credited_base_cents: int = 0,
    prior_gross_cents: int = 0,
) -> CreditSplit:
    """Split a credit note into the taxable supply it reverses and the tax it gives back.

    ``already_credited_tax_cents`` is the tax earlier credits on the same invoice gave back,
    stored negative. Use gross consideration as the denominator for both components.
    Each reversal is capped at the original component less prior credits.
    """
    if amount_cents >= 0 or subtotal_cents <= 0:
        return CreditSplit(0, 0)
    gross = subtotal_cents + invoice_tax_cents
    amount = min(abs(amount_cents), gross)

    # Round a running share, then subtract the previous share. Many small
    # credits therefore return the same last cent as one combined credit.
    def share(component: int, returned: int) -> int:
        total = apply_ratio(min(gross, prior_gross_cents + amount), component, gross)
        previous = apply_ratio(min(gross, prior_gross_cents), component, gross)
        return max(0, min(component + returned, total - previous))

    tax = share(invoice_tax_cents, already_credited_tax_cents)
    # At an exact half-cent both rounded shares can round up. When there
    # is no exempt line every cent left after tax belongs to the taxable base.
    remaining = max(0, taxable_base_cents + already_credited_base_cents)
    base = (
        remaining
        if taxable_base_cents == subtotal_cents
        else share(taxable_base_cents, already_credited_base_cents)
    )
    base = min(base, amount - tax)
    return CreditSplit(-base, -tax)
