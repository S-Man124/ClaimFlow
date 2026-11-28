"""Deterministic financial rechecking of replacement receipt evidence."""

from datetime import date
import re

from app.currency_validation import (
    CurrencyValidationError,
    validate_money,
)

from app.receipt_evidence_validation import (
    verify_receipt_evidence,
)

from app.receipt_extraction import MAX_EXTRACTED_CHARS

from app.security.document_inspection import SUSPICIOUS_PHRASES


def recheck_correction(
    *,
    claimed_amount: str,
    claim_currency: str,
    programme_start: date,
    programme_end: date,
    document_text: str | None,
    evidence: dict | None,
    original_needs_human_review: bool = False,
) -> dict:
    """Recheck replacement evidence without changing workflow state.

    Claim amounts, currency and programme dates must originate
    from trusted server-side records.

    Document text must originate from secure PDF extraction.

    Extracted financial evidence is untrusted until independently
    verified against the document text.
    """

    # --------------------------------------------------------
    # 1. Validate trusted programme and financial configuration.
    # --------------------------------------------------------

    if (
        type(programme_start) is not date
        or type(programme_end) is not date
        or programme_start > programme_end
    ):
        raise ValueError("Invalid programme dates")

    if type(original_needs_human_review) is not bool:
        raise ValueError("Invalid original review flag")

    claimed = validate_money(
        claimed_amount,
        claim_currency,
        transaction_date=programme_start,
    )

    rules = {
        "R1": "not_applicable",
        "R2": "not_applicable",
        "R3": "not_applicable",
    }

    reasons = []

    if original_needs_human_review:
        reasons.append("original_human_review_required")

    security_detected = False

    # --------------------------------------------------------
    # 2. Construct a consistent advisory-only response.
    # --------------------------------------------------------

    def result():
        return {
            "rule_results": dict(rules),
            "claim_currency": claim_currency,
            "claimed_amount": str(claimed),
            "all_rules_passed": all(
                value == "pass"
                for value in rules.values()
            ),
            "security_detected": security_detected,
            "review_reasons": list(dict.fromkeys(reasons)),
            "needs_human_review": bool(reasons) or any(
                value != "pass"
                for value in rules.values()
            ),
            "requires_reviewer_decision": True,
            "advisory_only": True,
        }

    # --------------------------------------------------------
    # 3. R1 — Confirm replacement document availability.
    # --------------------------------------------------------

    if document_text is None or document_text == "":
        rules["R1"] = "fail"
        reasons.append("replacement_receipt_missing")
        return result()

    if (
        not isinstance(document_text, str)
        or not document_text.strip()
        or len(document_text) > MAX_EXTRACTED_CHARS
    ):
        rules["R1"] = "unverified"
        reasons.append("invalid_replacement_document")
        return result()

    rules["R1"] = "pass"
    rules["R2"] = "unverified"
    rules["R3"] = "unverified"

    # --------------------------------------------------------
    # 4. R7 — Independently detect suspicious instructions.
    # --------------------------------------------------------

    security_detected = any(
        phrase in document_text.casefold()
        for phrase in SUSPICIOUS_PHRASES
    )

    if security_detected:
        reasons.append("suspicious_document_instruction")

    # --------------------------------------------------------
    # 5. Validate the structure of untrusted extracted evidence.
    # --------------------------------------------------------

    required_fields = {
        "receipt_total",
        "currency",
        "receipt_date",
        "amount_evidence",
        "date_evidence",
        "uncertain_fields",
    }

    if (
        not isinstance(evidence, dict)
        or set(evidence) != required_fields
        or any(
            not isinstance(evidence[field], str)
            for field in required_fields - {"uncertain_fields"}
        )
        or not isinstance(evidence["uncertain_fields"], list)
        or any(
            not isinstance(field, str)
            for field in evidence["uncertain_fields"]
        )
    ):
        reasons.append("missing_or_invalid_receipt_evidence")
        return result()

    # --------------------------------------------------------
    # 6. Independently verify evidence against source text.
    # --------------------------------------------------------

    verification_reasons = verify_receipt_evidence(
        document_text,
        evidence,
    )

    reasons.extend(verification_reasons)

    # Never mark uncertain or conflicting evidence as verified.
    if verification_reasons:
        return result()

    # --------------------------------------------------------
    # 7. R3 — Validate the verified receipt date.
    # --------------------------------------------------------

    raw_date = evidence["receipt_date"]

    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            raise ValueError("Invalid receipt date")

        receipt_date = date.fromisoformat(raw_date)

    except ValueError:
        reasons.append("invalid_receipt_date")
        return result()

    if programme_start <= receipt_date <= programme_end:
        rules["R3"] = "pass"
    else:
        rules["R3"] = "fail"
        reasons.append("receipt_date_outside_programme")

    # --------------------------------------------------------
    # 8. R2 — Compare verified amounts in the same currency.
    # --------------------------------------------------------

    try:
        receipt_total = validate_money(
            evidence["receipt_total"],
            evidence["currency"],
            transaction_date=receipt_date,
        )

    except CurrencyValidationError:
        reasons.append("invalid_receipt_amount_or_currency")
        return result()

    # Never compare different currencies as equivalent amounts.
    # Historical exchange-rate conversion is outside this MVP.
    if evidence["currency"] != claim_currency:
        reasons.append("currency_conversion_required")
        return result()

    if receipt_total == claimed:
        rules["R2"] = "pass"
    else:
        rules["R2"] = "fail"
        reasons.append("receipt_amount_mismatch")

    # --------------------------------------------------------
    # 9. Return advisory results only.
    # --------------------------------------------------------

    return result()
