"""Deterministic verification of AI-extracted receipt evidence."""

import re

from datetime import date
from decimal import Decimal

from app.currency_validation import (
    CurrencyValidationError,
    validate_money,
)


# Explicit currency codes are preferred.
# Ambiguous symbols such as $, R and yen are not
# sufficient by themselves to establish a currency.
UNAMBIGUOUS_SYMBOLS = {
    "EUR": "€",
}


# Restrict verification to clearly labelled receipt totals.
AMOUNT_PATTERN = re.compile(
    r"(?:total amount|grand total|amount paid|total|amount)"
    r"\s*:\s*"
    r"(?:(?P<prefix>[A-Z]{3}|€)\s*)?"
    r"(?P<amount>[0-9]+(?:\.[0-9]+)?)"
    r"(?:\s*(?P<suffix>[A-Z]{3}|€))?",
    re.IGNORECASE,
)


# Explicit English month names avoid locale-dependent parsing.
MONTHS = {
    name: index
    for index, name in enumerate(
        (
            "january", "february", "march", "april",
            "may", "june", "july", "august",
            "september", "october", "november", "december",
        ),
        start=1,
    )
}


def parse_source_date(value: str) -> date:
    """Parse an explicitly supported receipt date format."""

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)

    match = re.fullmatch(
        r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})",
        value,
    )

    if match:
        day, month, year = match.groups()
        month_number = MONTHS.get(month.casefold())

        if month_number:
            return date(
                int(year),
                month_number,
                int(day),
            )

    raise ValueError("Unsupported or ambiguous receipt date")


def verify_receipt_evidence(
    document_text: str,
    evidence: dict,
) -> list[str]:
    """Return reasons why extracted evidence needs human review."""

    reasons = []

    # Step 1: Validate the extracted receipt date.
    receipt_date = None

    try:
        raw_date = evidence.get("receipt_date", "")

        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            raise ValueError("Invalid date format")

        receipt_date = date.fromisoformat(raw_date)

        date_quote = evidence.get("date_evidence", "")

        # Require a complete source line, not a partial substring.
        source_lines = {
            line.strip()
            for line in document_text.splitlines()
        }

        if date_quote.strip() not in source_lines:
            raise ValueError("Date evidence not found")

        match = re.fullmatch(
            r"(?:purchase date|receipt date|date)\s*:\s*(.+)",
            date_quote.strip(),
            re.IGNORECASE,
        )

        if not match:
            raise ValueError("Missing receipt date label")

        if parse_source_date(match.group(1)) != receipt_date:
            raise ValueError("Receipt date does not match source")

    except (ValueError, TypeError):
        reasons.append("unverified_receipt_date")

    # Step 2: Validate amount and currency against source evidence.
    try:
        currency = evidence.get("currency", "")
        amount = validate_money(
            evidence.get("receipt_total", ""),
            currency,
            transaction_date=receipt_date,
        )

        amount_quote = evidence.get("amount_evidence", "")

        source_lines = {
            line.strip()
            for line in document_text.splitlines()
        }

        if amount_quote.strip() not in source_lines:
            raise ValueError("Amount evidence not found")

        match = AMOUNT_PATTERN.fullmatch(amount_quote.strip())

        if not match:
            raise ValueError("Unsupported amount evidence")

        source_amount = Decimal(match.group("amount"))

        if source_amount != amount:
            raise ValueError("Receipt amount does not match source")

        # Require explicit currency evidence on the amount line.
        markers = [
            marker.upper()
            for marker in (
                match.group("prefix"),
                match.group("suffix"),
            )
            if marker
        ]

        accepted_markers = {currency}

        symbol = UNAMBIGUOUS_SYMBOLS.get(currency)

        if symbol:
            accepted_markers.add(symbol)

        if not markers or any(
            marker not in accepted_markers
            for marker in markers
        ):
            raise ValueError("Currency evidence is ambiguous")

    except (CurrencyValidationError, ValueError, TypeError):
        reasons.append("unverified_amount_or_currency")

    # Step 3: Detect competing financial evidence.
    # Multiple different labelled totals or dates require
    # human verification, even when the selected quote matches.
    amount_candidates = set()
    date_candidates = set()

    for line in document_text.splitlines():
        line = line.strip()

        # Identify all potentially relevant financial total lines.
        if re.match(
            r"^(?:total amount|grand total|amount paid|total|amount)"
            r"\s*:",
            line,
            re.IGNORECASE,
        ):
            amount_candidates.add(line.casefold())

        # Identify all potentially relevant receipt date lines.
        if re.match(
            r"^(?:purchase date|receipt date|date)\s*:",
            line,
            re.IGNORECASE,
        ):
            date_candidates.add(line.casefold())

    if len(amount_candidates) > 1:
        reasons.append("multiple_receipt_amount_candidates")

    if len(date_candidates) > 1:
        reasons.append("multiple_receipt_date_candidates")

    # Step 4: Preserve uncertainty reported by Gemini.
    if evidence.get("uncertain_fields"):
        reasons.append("model_reported_uncertainty")

    return list(dict.fromkeys(reasons))
