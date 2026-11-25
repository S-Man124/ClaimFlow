"""Regression tests for international currency validation."""

from datetime import date
from decimal import Decimal

import pytest

from app.currency_validation import (
    CurrencyValidationError,
    validate_currency,
    validate_money,
)


# Use a fixed date for reproducible competition tests.
TEST_DATE = date(2026, 11, 25)


@pytest.mark.parametrize(
    "amount,currency,expected",
    [
        ("250.00", "ZAR", "250.00"),
        ("95.50", "USD", "95.50"),
        ("150.75", "GBP", "150.75"),
        ("200.50", "EUR", "200.50"),
        ("15000.00", "NGN", "15000.00"),
        ("500.00", "KES", "500.00"),
        ("1500", "JPY", "1500"),
        ("25.750", "KWD", "25.750"),
        ("45.125", "BHD", "45.125"),
        ("100.00", "AED", "100.00"),
        ("500.00", "INR", "500.00"),
        ("0", "USD", "0.00"),
        ("100", "ZAR", "100.00"),
    ],
)
def test_valid_international_amounts(
    amount, currency, expected
):
    """Accept valid amounts using currency-specific precision."""

    result = validate_money(
        amount,
        currency,
        transaction_date=TEST_DATE,
    )

    assert isinstance(result, Decimal)
    assert str(result) == expected


@pytest.mark.parametrize(
    "amount,currency",
    [
        ("1500.50", "JPY"),
        ("25.7519", "KWD"),
        ("100.999", "USD"),
        ("100.00", "XYZ"),
        ("100.00", "XXX"),
        ("100.00", "XAU"),
        ("100.00", "usd"),
        ("100.00", ""),
        ("-250.00", "ZAR"),
        ("NaN", "USD"),
        ("Infinity", "USD"),
        ("1e5", "USD"),
        ("1,000.00", "USD"),
        ("100,50", "EUR"),
        ("", "USD"),
        (None, "USD"),
        (250.00, "ZAR"),
        ("9" * 25, "USD"),
    ],
)
def test_invalid_monetary_evidence(amount, currency):
    """Reject unsupported or ambiguous monetary evidence."""

    with pytest.raises(CurrencyValidationError):
        validate_money(
            amount,
            currency,
            transaction_date=TEST_DATE,
        )


def test_historical_currency():
    """Accept historical tender during its valid period."""

    assert validate_currency(
        "DEM",
        transaction_date=date(1995, 1, 1),
    ) == "DEM"


def test_inactive_currency():
    """Reject historical tender outside its valid period."""

    with pytest.raises(CurrencyValidationError):
        validate_currency(
            "DEM",
            transaction_date=TEST_DATE,
        )
