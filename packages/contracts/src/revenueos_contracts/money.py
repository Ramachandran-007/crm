"""Money types (ratified D-22 money rule, owner 2026-12-12).

1. **Amounts** are always integer minor units (paise for INR),
   ``0 <= n <= 2**53 - 1``, validated strictly: floats (including ``1.0``),
   strings, booleans and larger values are a 422. Amount fields are named
   ``*_minor`` and sit next to a ``currency`` field.
2. **Rates, unit prices and tax percentages** are always **decimal strings**
   (``DecimalString``) in separately named fields (``*_rate``, ``*_price``,
   ``*_percent``). None exist yet.
3. **No field may accept both forms** (enforced by a package test over every
   contract model).
4. ``currency`` is ISO 4217 and, for now, ``INR`` only (DB: ``CHECK (currency =
   'INR')``). Adding a currency later is a constraint change only.

Rationale: under RFC 8785 every number is an IEEE 754 double, so integer
amounts above ``2**53 - 1`` and decimal fractions would be silently rounded
before hashing. Integers in range and decimal strings are exact.
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import Field, StrictInt, StrictStr

from .jcs import MAX_SAFE_INTEGER

__all__ = [
    "AMOUNT_MINOR_MAX",
    "SUPPORTED_CURRENCIES",
    "AmountMinor",
    "Currency",
    "DecimalString",
]

AMOUNT_MINOR_MAX: Final = MAX_SAFE_INTEGER  # 2**53 - 1

AmountMinor = Annotated[
    StrictInt,
    Field(
        ge=0,
        le=AMOUNT_MINOR_MAX,
        description="Integer minor units (paise for INR), 0 <= n <= 2^53-1. Never a float or string.",
    ),
]

Currency = Literal["INR"]
SUPPORTED_CURRENCIES: frozenset[str] = frozenset({"INR"})

# For future rate / unit price / percentage fields only. Plain decimal
# notation, no exponent, no sign other than a leading '-', at most 18
# fractional digits; e.g. "18", "18.5", "0.075".
DecimalString = Annotated[
    StrictStr,
    Field(pattern=r"^-?(0|[1-9][0-9]{0,17})(\.[0-9]{1,18})?$", max_length=40),
]
