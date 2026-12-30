"""Named limits the code compares against.

These were literals in a dozen modules; naming them keeps the calendar, money
and validation rules speaking the same vocabulary.
"""

from __future__ import annotations

BASIS_POINTS = 10_000
MONTHS_PER_YEAR = 12
DAYS_PER_MONTH = 30
MAX_BILLING_DAY = 31
MIN_BILLING_DAY = 1
CENT_PLACES = 2
MAX_TAX_RATE_BP = BASIS_POINTS
MIN_PAGE_SIZE = 1
MAX_PAGE_SIZE = 1000
