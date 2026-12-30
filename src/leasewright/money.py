"""Exact money arithmetic in integer USD cents.

The engine never holds a float and never carries a half cent. Parsing refuses
anything that is not exactly representable, allocation always returns parts
that add back to the total, and rate application takes an explicit rounding
mode so a caller cannot inherit a default it did not choose.

``Decimal`` appears only at the boundary: a rate arrives as text or Decimal,
is applied through :class:`~fractions.Fraction`, and the result is an int.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal, InvalidOperation
from enum import Enum
from fractions import Fraction

from leasewright.errors import UnusableInput

Cents = int

MAX_ABS_CENTS = 10**15
MAX_DECIMAL_PLACES = 2


class RoundingMode(str, Enum):
    """How a non-integral cent amount becomes an integer amount."""

    HALF_UP = "half_up"
    HALF_EVEN = "half_even"
    FLOOR = "floor"
    CEILING = "ceiling"
    DOWN = "down"
    UP = "up"


def parse_cents(raw: str, *, field: str = "amount") -> Cents:
    """Parse a decimal money string into cents, refusing everything ambiguous.

    Accepted: an optional leading ``-``, digits, and an optional ``.`` followed
    by one or two digits. Refused: empty input, a bare sign, exponents,
    thousands separators, surrounding text, more than two decimal places, and
    magnitudes past :data:`MAX_ABS_CENTS`. A thousands separator is refused
    rather than guessed at because ``1,000`` and ``1.000`` mean different
    things in different locales, and guessing silently changes the amount.
    """
    text = _clean(raw, field=field)
    sign, body = _split_sign(text, raw, field=field)
    whole, fraction = _split_decimal(body, raw, field=field)
    digits = (whole or "0") + fraction.ljust(MAX_DECIMAL_PLACES, "0")
    return _in_range(int(digits) * sign, raw, field=field)


def _clean(raw: str, *, field: str) -> str:
    """The text to parse, or a refusal naming the field that was empty."""
    text = raw.strip() if isinstance(raw, str) else raw
    if not isinstance(text, str) or text == "":
        raise UnusableInput(f"{field} is empty", field=field)
    return text


def _split_sign(text: str, raw: str, *, field: str) -> tuple[int, str]:
    """The sign and the unsigned body; a sign with nothing after it is refused."""
    if text[0] not in "+-":
        return 1, text
    if len(text) == 1:
        raise UnusableInput(f"{field} is only a sign: {raw!r}", field=field)
    return (-1 if text[0] == "-" else 1), text[1:]


def _split_decimal(body: str, raw: str, *, field: str) -> tuple[str, str]:
    """The whole and fraction parts, refusing everything that is not a plain decimal."""
    if "," in body:
        raise UnusableInput(f"{field} contains a thousands separator: {raw!r}", field=field)
    whole, dot, fraction = body.partition(".")
    if whole == "" and fraction == "":
        raise UnusableInput(f"{field} has no digits: {raw!r}", field=field)
    if dot and fraction == "":
        raise UnusableInput(f"{field} ends with a decimal point: {raw!r}", field=field)
    if whole == "":
        raise UnusableInput(f"{field} has no whole part: {raw!r}", field=field)
    if len(fraction) > MAX_DECIMAL_PLACES:
        raise UnusableInput(
            f"{field} has more than {MAX_DECIMAL_PLACES} decimal places: {raw!r}",
            field=field,
        )
    if not whole.isdigit():
        raise UnusableInput(f"{field} is not a plain decimal number: {raw!r}", field=field)
    if fraction and not fraction.isdigit():
        raise UnusableInput(f"{field} is not a plain decimal number: {raw!r}", field=field)
    return whole, fraction


def _in_range(value: Cents, raw: str, *, field: str) -> Cents:
    """Refuse a magnitude past what the column can hold, instead of wrapping it."""
    if abs(value) > MAX_ABS_CENTS:
        raise UnusableInput(f"{field} is out of range: {raw!r}", field=field)
    return value


def format_cents(value: Cents, *, currency: str | None = None) -> str:
    """Render cents as a fixed two-decimal string, optionally with a currency code."""
    sign = "-" if value < 0 else ""
    magnitude = abs(value)
    text = f"{sign}{magnitude // 100}.{magnitude % 100:02d}"
    return f"{text} {currency}" if currency else text


def _round(value: Fraction, mode: RoundingMode) -> Cents:
    """Round an exact rational to the nearest cent under the given mode.

    ``divmod`` on a Fraction floors, so ``floor`` is the quotient and the
    remainder is always in ``[0, denominator)``. The directed modes are one
    lookup table, and the two nearest modes share the tie logic, which keeps
    negative amounts (credits, refunds) symmetric with positive ones.
    """
    floor, remainder = divmod(value.numerator, value.denominator)
    if remainder == 0:
        return floor
    negative = value < 0
    directed = _DIRECTED_ROUNDING.get((mode, negative))
    if directed is not None:
        return floor + directed
    doubled = remainder * 2
    if doubled > value.denominator:
        return floor + 1
    if doubled < value.denominator:
        return floor
    if mode is RoundingMode.HALF_EVEN:
        return floor if floor % 2 == 0 else floor + 1
    return floor + 1 if not negative else floor


_DIRECTED_ROUNDING: dict[tuple[RoundingMode, bool], int] = {
    (RoundingMode.FLOOR, True): 0,
    (RoundingMode.FLOOR, False): 0,
    (RoundingMode.CEILING, True): 1,
    (RoundingMode.CEILING, False): 1,
    (RoundingMode.DOWN, True): 1,
    (RoundingMode.DOWN, False): 0,
    (RoundingMode.UP, True): 0,
    (RoundingMode.UP, False): 1,
}


def parse_rate(raw: str | Decimal, *, field: str = "rate") -> Decimal:
    """Parse a non-negative decimal rate, refusing NaN, infinities and negatives."""
    if isinstance(raw, Decimal):
        value = raw
    else:
        try:
            value = Decimal(str(raw).strip())
        except (InvalidOperation, ValueError) as exc:
            raise UnusableInput(f"{field} is not a decimal number: {raw!r}", field=field) from exc
    if not value.is_finite():
        raise UnusableInput(f"{field} must be finite: {raw!r}", field=field)
    if value < 0:
        raise UnusableInput(f"{field} must not be negative: {raw!r}", field=field)
    return value


def apply_rate(value: Cents, rate: Decimal, *, mode: RoundingMode = RoundingMode.HALF_UP) -> Cents:
    """Apply a decimal rate to an amount, rounding the exact product once."""
    return _round(Fraction(value) * Fraction(rate), mode)


def apply_ratio(
    value: Cents, numerator: int, denominator: int, *, mode: RoundingMode = RoundingMode.HALF_UP
) -> Cents:
    """Apply an exact ratio such as a proration fraction."""
    if denominator == 0:
        raise UnusableInput("ratio denominator must not be zero")
    return _round(Fraction(value) * Fraction(numerator, denominator), mode)


def split_evenly(total: Cents, parts: int) -> list[Cents]:
    """Split a total into ``parts`` cents as evenly as possible, summing exactly."""
    if parts <= 0:
        raise UnusableInput("parts must be at least one")
    return allocate(total, [1] * parts)


def allocate(total: Cents, weights: Sequence[int]) -> list[Cents]:
    """Allocate a total by weight, returning parts that add back to ``total``.

    Uses largest-remainder allocation so the sum is exact, and breaks ties by
    position so the same input always yields the same parts. A negative total
    is allocated on its magnitude and negated, which keeps refunds symmetric
    with the charges they reverse.
    """
    if not weights:
        raise UnusableInput("weights must not be empty")
    if any(weight < 0 for weight in weights):
        raise UnusableInput("weights must not be negative", weights=list(weights))
    weight_total = sum(weights)
    if weight_total == 0:
        if total == 0:
            return [0] * len(weights)
        raise UnusableInput("cannot allocate a non-zero total across zero weights")
    magnitude = abs(total)
    exact = [Fraction(magnitude) * Fraction(weight, weight_total) for weight in weights]
    floors = [int(item) for item in exact]
    residual = magnitude - sum(floors)
    order = sorted(
        range(len(weights)),
        key=lambda index: (floors[index] - exact[index], index),
    )
    for index in order[:residual]:
        floors[index] += 1
    sign = -1 if total < 0 else 1
    return [sign * part for part in floors]


def allocate_exact(total: Cents, ideals: Sequence[Fraction]) -> list[Cents]:
    """Hand out ``total`` across exact cent shares, summing back to ``total``.

    ``ideals`` are the shares the division produced, already in cents and not yet rounded. The
    same largest-remainder rule as :func:`allocate` applies: floor every share, then give the
    leftover cents to the shares that lost the most, breaking ties by position. This is the rule
    a prorated month needs - rounding each slice on its own is how a month's rent comes out a
    cent short.
    """
    if not ideals:
        raise UnusableInput("ideals must not be empty")
    if any(ideal < 0 for ideal in ideals):
        raise UnusableInput("ideals must not be negative")
    sign = -1 if total < 0 else 1
    magnitude = abs(total)
    floors = [int(ideal) for ideal in ideals]
    residual = magnitude - sum(floors)
    if residual < 0:
        raise UnusableInput("the total is smaller than the parts already rounded down")
    order = sorted(range(len(ideals)), key=lambda index: (floors[index] - ideals[index], index))
    for index in order[:residual]:
        floors[index] += 1
    return [sign * part for part in floors]


def sum_cents(values: Iterable[Cents]) -> Cents:
    """Sum amounts, refusing to overflow the documented magnitude."""
    total = 0
    for value in values:
        total += value
        if abs(total) > MAX_ABS_CENTS:
            raise UnusableInput("money total is out of range")
    return total


def remainder(total: Cents, taken: Cents) -> Cents:
    """What is left of a total once a part of it is taken, the one subtraction in the product."""
    return total - taken
