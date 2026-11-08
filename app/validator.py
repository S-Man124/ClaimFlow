
from datetime import date
from decimal import Decimal, InvalidOperation


def validate_claim(claim: dict, rules: dict) -> list[dict]:
    """Validate structured claims against fictional programme rules."""
    findings = []
    receipt = claim.get("receipt")

    if not isinstance(receipt, dict):
        return [{
            "type": "MISSING_RECEIPT",
            "rule_id": "R001",
            "message": "Required receipt is missing.",
            "evidence": "receipt",
            "needs_human_review": True
        }]

    try:
        claimed = Decimal(str(claim["amount"]))
        paid = Decimal(str(receipt["amount"]))

        if not (claimed.is_finite() and paid.is_finite()):
            raise InvalidOperation

        if claimed != paid:
            findings.append({
                "type": "AMOUNT_MISMATCH",
                "rule_id": "R002",
                "message": "Claim amount differs from receipt amount.",
                "evidence": "receipt.amount",
                "needs_human_review": True
            })

    except (KeyError, TypeError, ValueError, InvalidOperation):
        findings.append({
            "type": "UNVERIFIABLE_AMOUNT",
            "rule_id": "R002",
            "message": "Amount could not be verified.",
            "evidence": "receipt.amount",
            "needs_human_review": True
        })

    try:
        expense_date = date.fromisoformat(receipt["date"])
        start = date.fromisoformat(rules["start_date"])
        end = date.fromisoformat(rules["end_date"])

        if not start <= expense_date <= end:
            findings.append({
                "type": "INVALID_DATE",
                "rule_id": "R003",
                "message": "Expense date is outside the eligible period.",
                "evidence": "receipt.date",
                "needs_human_review": True
            })

    except (KeyError, TypeError, ValueError):
        findings.append({
            "type": "UNVERIFIABLE_DATE",
            "rule_id": "R003",
            "message": "Expense date could not be verified.",
            "evidence": "receipt.date",
            "needs_human_review": True
        })

    return findings
