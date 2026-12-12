"""ISO 4217 currency codes accepted by V1 contracts.

Only active, circulating national/regional currencies. Deliberately excluded
(restrictive default): fund/unit codes (BOV, CLF, COU, MXV, USN, UYI, UYW,
CHE, CHW, XUA, XSU, XDR, XBA-XBD), precious metals (XAU, XAG, XPD, XPT),
the testing code XTS, "no currency" XXX, and withdrawn codes (e.g. HRK, ANG,
CUC, SLL, VEF, MRO, STD, ZWL).

Changing this list is a contract change: see docs/contracts/README.md.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator, Field

__all__ = ["ISO_4217_CODES", "CurrencyCode", "is_iso4217"]

ISO_4217_CODES: frozenset[str] = frozenset(
    """
        AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT
        BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD
        CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP
        DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD
        GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR
        ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD
        KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK
        MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO
        NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR
        RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE
        SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP
        TRY TTD TWD TZS UAH UGX USD UYU UZS VED VES VND
        VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
    """.split()  # noqa: SIM905 - compact, reviewable table
)


def is_iso4217(code: object) -> bool:
    return isinstance(code, str) and code in ISO_4217_CODES


def _check_currency(value: str) -> str:
    if value not in ISO_4217_CODES:
        raise ValueError("must be an active ISO 4217 alphabetic currency code")
    return value


CurrencyCode = Annotated[
    str,
    Field(
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
        json_schema_extra={"enum": sorted(ISO_4217_CODES)},
    ),
    AfterValidator(_check_currency),
]
