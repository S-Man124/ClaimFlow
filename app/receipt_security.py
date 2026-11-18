
"""Connect PDF receipt extraction to ClaimFlow security inspection."""

from pathlib import Path

from app.receipt_extraction import extract_receipt_text
from app.security.security_checks import check_document_security


def inspect_pdf_receipt(
    claim_id: str,
    line_id: str,
    pdf_path: str | Path,
) -> dict:
    """Extract receipt text and inspect it for suspicious instructions."""

    extraction = extract_receipt_text(pdf_path)

    security_result = check_document_security(
        claim_id=claim_id,
        line_id=line_id,
        document_file=extraction["filename"],
        document_text=extraction["text"],
    )

    return {
        "claim_id": claim_id,
        "line_id": line_id,
        "document_file": extraction["filename"],
        "page_count": extraction["page_count"],
        "security_observations": security_result["observations"],
        "audit_events": security_result["audit_events"],
        "needs_human_review": (
            extraction["needs_human_review"]
            or bool(security_result["observations"])
        ),
    }
