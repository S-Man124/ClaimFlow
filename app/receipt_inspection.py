
"""Shared PDF receipt inspection for ClaimFlow."""

import tempfile
from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException

from app.receipt_extraction import (
    MAX_PDF_SIZE_BYTES,
    ReceiptExtractionError,
)
from app.ai_receipt_service import inspect_receipt_with_ai
from app.receipt_worker import extract_receipt_with_timeout
from app.security.security_checks import check_document_security


def inspect_receipt(
    claim_id: str,
    line_id: str,
    filename: str | None,
    file_stream: BinaryIO,
    *,
    ai_authorised: bool = False,
) -> dict:
    """Validate and inspect a PDF receipt."""

    if (
        not filename
        or len(filename) > 150
        or "/" in filename
        or "\\" in filename
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
        or not filename.lower().endswith(".pdf")
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid or unsupported PDF filename",
        )

    try:
        with tempfile.TemporaryDirectory(prefix="claimflow_") as directory:
            pdf_path = Path(directory) / "receipt.pdf"
            total_bytes = 0

            with pdf_path.open("wb") as destination:
                while chunk := file_stream.read(64 * 1024):
                    total_bytes += len(chunk)

                    if total_bytes > MAX_PDF_SIZE_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="PDF exceeds the 5 MB size limit",
                        )

                    destination.write(chunk)

            extraction = extract_receipt_with_timeout(pdf_path)

            security_result = check_document_security(
                claim_id=claim_id,
                line_id=line_id,
                document_file=filename,
                document_text=extraction["text"],
            )

            # Optional AI evidence extraction.
            # The service enforces dual authorisation.
            ai_result = inspect_receipt_with_ai(
                extraction["text"],
                authorised=ai_authorised,
            )

            return {
                "claim_id": claim_id,
                "line_id": line_id,
                "document_file": filename,
                "page_count": extraction["page_count"],
                "security_observations": security_result["observations"],
                "audit_events": security_result["audit_events"],
                "ai_analysis": ai_result,
                "needs_human_review": (
                    extraction["needs_human_review"]
                    or bool(security_result["observations"])
                    or ai_result["needs_human_review"]
                ),
            }

    except ReceiptExtractionError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
