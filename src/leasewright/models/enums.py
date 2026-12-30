"""Closed vocabularies stored as text in the database.

Each enum owns the question "is this a legal value?", so a typo in a CSV import
fails in one predictable place instead of becoming a row nothing can read.
"""

from __future__ import annotations

from enum import Enum
from typing import TypeVar

from leasewright.errors import UnusableInput

_TextEnumT = TypeVar("_TextEnumT", bound="_TextEnum")


class _TextEnum(str, Enum):
    @classmethod
    def coerce(cls: type[_TextEnumT], value: _TextEnum | str, *, field: str) -> _TextEnumT:
        """Accept either a member or the text a CLI or CSV row carries."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.parse(value, field=field)
        raise UnusableInput(
            f"{field} must be one of: {', '.join(sorted(m.value for m in cls))}",
            field=field,
            value=repr(value),
        )

    @classmethod
    def parse(cls: type[_TextEnumT], raw: str, *, field: str) -> _TextEnumT:
        """Parse a stored or user-supplied value, naming the field on failure."""
        try:
            return cls(raw.strip().lower())
        except ValueError as exc:
            allowed = ", ".join(sorted(member.value for member in cls))
            raise UnusableInput(
                f"{field} must be one of: {allowed}", field=field, value=raw
            ) from exc


class UnitStatus(_TextEnum):
    VACANT = "vacant"
    OCCUPIED = "occupied"
    OUT_OF_SERVICE = "out_of_service"


class LeaseStatus(_TextEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    HOLDOVER = "holdover"
    EXPIRED = "expired"
    TERMINATED = "terminated"


class EscalationKind(_TextEnum):
    FIXED_PERCENT = "fixed_percent"
    FIXED_AMOUNT = "fixed_amount"
    CPI = "cpi"


class ChargeKind(_TextEnum):
    RENT = "rent"
    CAM = "cam"
    TAX = "tax"
    INSURANCE = "insurance"
    UTILITY = "utility"
    PERCENTAGE_RENT = "percentage_rent"
    FEE = "fee"
    OTHER = "other"


class Frequency(_TextEnum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"
    ONE_OFF = "one_off"


class AllocationBasis(_TextEnum):
    AREA = "area"
    EQUAL = "equal"
    FIXED_SHARE = "fixed_share"


class CamPoolStatus(_TextEnum):
    DRAFT = "draft"
    ALLOCATED = "allocated"
    POSTED = "posted"
    CLOSED = "closed"


class InvoiceStatus(_TextEnum):
    DRAFT = "draft"
    ISSUED = "issued"
    PART_PAID = "part_paid"
    PAID = "paid"
    VOID = "void"


class OptionKind(_TextEnum):
    RENEWAL = "renewal"
    EARLY_TERMINATION = "early_termination"
    PURCHASE = "purchase"


class OptionStatus(_TextEnum):
    OPEN = "open"
    EXERCISED = "exercised"
    LAPSED = "lapsed"


class PaymentMethod(_TextEnum):
    BANK_TRANSFER = "bank_transfer"
    CARD = "card"
    CHEQUE = "cheque"
    CASH = "cash"
    OTHER = "other"


BASE_POINTS = 10_000
