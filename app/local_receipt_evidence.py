"""Conservative local extraction of labelled receipt evidence."""

import re

from app.receipt_extraction import MAX_EXTRACTED_CHARS

from app.receipt_evidence_validation import (
    AMOUNT_PATTERN,
    parse_source_date,
    verify_receipt_evidence,
)

from app.currency_validation import validate_money


def extract_local_evidence(document_text: str) -> dict:
    """Extract financial evidence without external AI services.

    Only explicitly labelled amounts, currencies and dates
    are supported. Ambiguous evidence requires human review.
    """

    # --------------------------------------------------------
    # 1. Validate input and initialise the evidence structure.
    # --------------------------------------------------------

    if (
        not isinstance(document_text, str)
        or not document_text.strip()
        or len(document_text) > MAX_EXTRACTED_CHARS
    ):
        raise ValueError("Invalid receipt text")

    evidence = {
        "receipt_total": "",
        "currency": "",
        "receipt_date": "",
        "amount_evidence": "",
        "date_evidence": "",
        "uncertain_fields": [],
    }

    # Remove identical duplicate lines without discarding
    # competing financial values.

    lines = list(dict.fromkeys(
        line.strip()
        for line in document_text.splitlines()
        if line.strip()
    ))

    # --------------------------------------------------------
    # 2. Identify explicitly labelled receipt dates.
    # --------------------------------------------------------

    date_candidates = []

    amount_candidates = []

    for line in lines:

        date_match = re.fullmatch(
            r"(?:purchase date|receipt date|date)\s*:\s*(.+)",
            line,
            re.IGNORECASE,
        )

        if date_match:
            date_candidates.append(
                (line, date_match.group(1))
            )

        # Retain malformed labelled totals as candidates.
        # This prevents silently ignoring competing evidence.

        if re.match(
            r"^(?:total amount|grand total|amount paid|total|amount)\s*:",
            line,
            re.IGNORECASE,
        ):
            amount_candidates.append(line)

    receipt_date = None

    if len(date_candidates) == 1:

        source_line, raw_date = date_candidates[0]

        try:
            receipt_date = parse_source_date(raw_date)

            evidence["receipt_date"] = (
                receipt_date.isoformat()
            )

            evidence["date_evidence"] = source_line

        except ValueError:
            pass

    if receipt_date is None:
        evidence["uncertain_fields"].append(
            "receipt_date"
        )

    # --------------------------------------------------------
    # 3. Extract explicitly identified monetary evidence.
    # --------------------------------------------------------

    if len(amount_candidates) == 1:

        source_line = amount_candidates[0]

        match = AMOUNT_PATTERN.fullmatch(source_line)

        if match:

            markers = {
                marker.upper()
                for marker in (
                    match.group("prefix"),
                    match.group("suffix"),
                )
                if marker
            }

            # The euro symbol is explicitly supported by
            # the existing independent evidence verifier.

            markers = {
                "EUR" if marker == "€" else marker
                for marker in markers
            }

            if len(markers) == 1 and receipt_date is not None:

                currency = next(iter(markers))

                try:
                    amount = validate_money(
                        match.group("amount"),
                        currency,
                        transaction_date=receipt_date,
                    )

                    evidence["receipt_total"] = str(amount)

                    evidence["currency"] = currency

                    evidence["amount_evidence"] = source_line

                except ValueError:
                    pass

    # Never guess missing amounts or currencies.

    for field in ("receipt_total", "currency"):

        if not evidence[field]:

            evidence["uncertain_fields"].append(field)

    # --------------------------------------------------------
    # 4. Independently verify all extracted source evidence.
    # --------------------------------------------------------

    reasons = verify_receipt_evidence(
        document_text,
        evidence,
    )

    return {
        "status": "needs_review" if reasons else "success",
        "extraction": evidence,
        "source": "local_deterministic",
        "needs_human_review": bool(reasons),
        "review_reasons": reasons,
        "advisory_only": True,
    }
