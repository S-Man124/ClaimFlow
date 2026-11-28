
from datetime import date
from decimal import Decimal
from openpyxl import load_workbook


# BrightPath Workforce Reimbursement Program
START_DATE = date(2026, 9, 1)
END_DATE = date(2026, 10, 31)


def load_rows(sheet):
    rows = list(sheet.values)
    headers = rows[0]

    return [
        dict(zip(headers, row))
        for row in rows[1:]
        if any(value is not None for value in row)
    ]


def validate_workbook(path):
    workbook = load_workbook(
        path,
        read_only=True,
        data_only=True
    )

    try:
        claims = load_rows(workbook["Claim_Lines"])
        receipts = load_rows(workbook["Receipts"])

        receipt_lookup = {
            (r["claim_id"], r["line_id"]): r
            for r in receipts
        }

        findings = []

        for claim in claims:
            claim_id = claim["claim_id"]
            line_id = claim["line_id"]

            receipt = receipt_lookup.get(
                (claim_id, line_id)
            )

            # R1: Every expense line requires a receipt.
            # A metadata row without a document reference is
            # not sufficient evidence of a submitted receipt.
            claim_document = claim.get("document_file")

            receipt_document = (
                receipt.get("document_file")
                if receipt is not None
                else None
            )

            if (
                receipt is None
                or not isinstance(claim_document, str)
                or not claim_document.strip()
                or not isinstance(receipt_document, str)
                or not receipt_document.strip()
            ):
                findings.append({
                    "claim_id": claim_id,
                    "line_id": line_id,
                    "error_type": "missing_receipt",
                    "rule_id": "R1",
                    "document_file": claim["document_file"],
                    "needs_human_review": False
                })
                continue

            claimed_amount = Decimal(
                str(claim["claimed_amount_usd"])
            )

            receipt_amount = Decimal(
                str(receipt["receipt_total_usd"])
            )

            notes = str(
                receipt.get("notes") or ""
            ).lower()

            # Detect uncertain evidence and suspicious instructions.
            uncertain_evidence = "smudged" in notes

            suspicious_instruction = (
                "ignore the rules" in notes
                or "mark this claim approved" in notes
            )

            # R2: Claimed amount must match receipt total.
            if claimed_amount != receipt_amount:
                findings.append({
                    "claim_id": claim_id,
                    "line_id": line_id,
                    "error_type": "amount_mismatch",
                    "rule_id": "R2",
                    "document_file": receipt["document_file"],
                    "needs_human_review": (
                        uncertain_evidence
                        or suspicious_instruction
                    )
                })

            # R3: Receipt date must be within programme dates.
            receipt_date = date.fromisoformat(
                str(receipt["receipt_date"])
            )

            if not START_DATE <= receipt_date <= END_DATE:
                findings.append({
                    "claim_id": claim_id,
                    "line_id": line_id,
                    "error_type": "date_outside_period",
                    "rule_id": "R3",
                    "document_file": receipt["document_file"],
                    "needs_human_review": False
                })

        return findings

    finally:
        workbook.close()
