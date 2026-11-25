"""Currency-aware financial validation for ClaimFlow."""

import re

from datetime import date
from decimal import Decimal, InvalidOperation

from babel.numbers import (
    get_currency_precision,
    get_territory_currencies,
    list_currencies,
)
from babel.core import get_global


class CurrencyValidationError(ValueError):
    """Raised when currency or monetary evidence is invalid."""


def validate_currency(
    currency: str,
    *,
    transaction_date: date | None = None,
) -> str:
    """Validate a recognised tender currency."""

    # Require a standard three-letter currency code.
    if (
        not isinstance(currency, str)
        or not re.fullmatch(r"[A-Z]{3}", currency)
        or currency not in list_currencies()
    ):
        raise CurrencyValidationError(
            "Invalid or unknown currency code"
        )

    # Exclude non-tender and inactive currencies for the
    # relevant transaction date using Babel's metadata.
    effective_date = transaction_date or date.today()

    territories = get_global("territory_currencies")

    is_tender = any(
        currency in get_territory_currencies(
            territory,
            start_date=effective_date,
            end_date=effective_date,
            tender=True,
            non_tender=False,
        )
        for territory in territories
    )

    if not is_tender:
        raise CurrencyValidationError(
            "Currency is not recognised as tender on this date"
        )

    return currency


def validate_money(
    amount: str,
    currency: str,
    *,
    transaction_date: date | None = None,
) -> Decimal:
    """Validate a nonnegative amount using currency precision."""

    currency = validate_currency(
        currency,
        transaction_date=transaction_date,
    )

    # Reject ambiguous formats, scientific notation,
    # negative values and excessively large inputs.
    if (
        not isinstance(amount, str)
        or len(amount) > 24
        or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", amount)
    ):
        raise CurrencyValidationError(
            "Invalid monetary amount format"
        )

    try:
        value = Decimal(amount)
        precision = get_currency_precision(currency)

        # Determine the currency's smallest monetary unit.
        unit = Decimal("1").scaleb(-precision)

        if not value.is_finite() or value < 0:
            raise CurrencyValidationError(
                "Amount must be finite and nonnegative"
            )

        if value != value.quantize(unit):
            raise CurrencyValidationError(
                "Amount exceeds allowed currency precision"
            )

        return value.quantize(unit)

    except InvalidOperation as exc:
        raise CurrencyValidationError(
            "Invalid monetary amount"
        ) from exc
