"""Transfer fee.

Wiremit charges 3% of the amount, and at least USD 2.00.
The customer pays the amount plus this fee. Amounts must be from 10.00 to 1,000.00.
That range is checked by the API and by the database. This function only prices a fee.

The first draft was wrong in three ways:

    fee = amount * 0.3       # 30%, not 3%
    if fee < 2:
        fee == 2             # compares, and never assigns, so the minimum does nothing
    return round(fee)        # whole dollars; Python also rounds halves to even

Decimal keeps cents exact: 66.67 * 3 / 100 is 2.0001, which is 2.00 once it is
rounded to cents. Rounding is half-up, matching PostgreSQL ROUND on NUMERIC.
Python's built-in round() would not match. 67.50 * 3% is 2.025, which is 2.03
half-up and 2.02 half-even.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MIN_FEE = Decimal("2.00")
MIN_AMOUNT = Decimal("10.00")
MAX_AMOUNT = Decimal("1000.00")
CENT = Decimal("0.01")

RANGE_MESSAGE = "amount must be between 10.00 and 1000.00 USD"
CENTS_MESSAGE = "amount must be a number with at most 2 decimal places"

_AMOUNT_TEXT = re.compile(r"^\d+(\.\d{1,2})?$")


def calculate_fee(amount: Decimal | int | str) -> Decimal:
    """Return the fee for one transfer, in USD, rounded to cents."""
    # True is a kind of int in Python, so it has to be rejected before the int branch.
    if isinstance(amount, bool) or not isinstance(amount, (Decimal, int, str)):
        raise TypeError("amount must be Decimal, int, or str")
    if isinstance(amount, str):
        amount = Decimal(amount)
    elif isinstance(amount, int):
        amount = Decimal(amount)

    if amount < 0:
        raise ValueError("amount must not be negative")
    if amount != amount.quantize(CENT):
        raise ValueError(CENTS_MESSAGE)

    amount = amount.quantize(CENT)
    # 3 percent, rounded half-up to the nearest cent. 67.50 * 3% is 2.025, which becomes 2.03.
    percentage = (amount * 3 / Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)
    # USD 2.00 minimum. 50 * 3% is 1.50, so the fee is 2.00.
    if percentage < MIN_FEE:
        return MIN_FEE
    return percentage


def parse_amount(value: object) -> Decimal:
    """Turn an API value into cents. Rejects binary floats and extra decimal places."""
    if isinstance(value, bool):
        raise ValueError(CENTS_MESSAGE)
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, str):
        text = value.strip()
        if not _AMOUNT_TEXT.fullmatch(text):
            raise ValueError(CENTS_MESSAGE)
        try:
            amount = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(CENTS_MESSAGE) from exc
    elif isinstance(value, float):
        # JSON numbers arrive as floats. str(66.67) is "66.67", so the cents survive.
        if not math.isfinite(value):
            raise ValueError(CENTS_MESSAGE)
        text = str(value)
        if not _AMOUNT_TEXT.fullmatch(text):
            raise ValueError(CENTS_MESSAGE)
        amount = Decimal(text)
    else:
        raise ValueError(CENTS_MESSAGE)

    # An exponent of -3 means three decimal places, for example 10.001.
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError(CENTS_MESSAGE)
    return amount.quantize(CENT)


def amount_in_range(amount: Decimal) -> bool:
    return MIN_AMOUNT <= amount <= MAX_AMOUNT
