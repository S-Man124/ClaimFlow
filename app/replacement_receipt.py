"""Secure replacement receipt processing for participant corrections."""

import hashlib
import tempfile

from datetime import date
from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException

from app.receipt_extraction import (
    MAX_PDF_SIZE_BYTES,
    ReceiptExtractionError,
)

from app.receipt_worker import extract_receipt_with_timeout

from app.local_receipt_evidence import extract_local_evidence

from app.correction_recheck import recheck_correction


def process_replacement_receipt(
    *,
    filename: str,
    file_stream: BinaryIO,
    claimed_amount: str,
    claim_currency: str,
    programme_start: date,
    programme_end: date,
) -> dict:
    """Process replacement evidence without external AI calls.

    Claim amount, currency and programme dates must originate
    from trusted server-side configuration.

    This service does not authorise users, persist documents,
    resolve findings or approve claims.
    """

    # ========================================================
    # 1. VALIDATE THE UNTRUSTED DOCUMENT FILENAME
    # ========================================================

    if (
        not isinstance(filename, str)
        or not filename
        or len(filename) > 150
        or "/" in filename
        or "\\" in filename
        or any(
            ord(char) < 32 or ord(char) == 127
            for char in filename
        )
        or not filename.lower().endswith(".pdf")
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid or unsupported PDF filename",
        )

    # ========================================================
    # 2. COPY THE DOCUMENT INTO ISOLATED TEMPORARY STORAGE
    # ========================================================

    digest = hashlib.sha256()

    total_bytes = 0

    try:

        with tempfile.TemporaryDirectory(
            prefix="claimflow_correction_",
        ) as directory:

            # Never use the participant's filename as a path.

            pdf_path = Path(directory) / "receipt.pdf"

            with pdf_path.open("wb") as destination:

                while chunk := file_stream.read(64 * 1024):

                    total_bytes += len(chunk)

                    if total_bytes > MAX_PDF_SIZE_BYTES:

                        raise HTTPException(
                            status_code=413,
                            detail="PDF exceeds the 5 MB size limit",
                        )

                    digest.update(chunk)

                    destination.write(chunk)

            # =================================================
            # 3. REUSE THE SECURE PDF EXTRACTION WORKER
            # =================================================

            extracted = extract_receipt_with_timeout(
                pdf_path
            )

            document_text = extracted["text"]

            # =================================================
            # 4. EXTRACT FINANCIAL EVIDENCE LOCALLY
            # =================================================

            local_result = extract_local_evidence(
                document_text
            )

            # =================================================
            # 5. RECHECK ALL SUPPORTED FINANCIAL RULES
            # =================================================

            recheck = recheck_correction(
                claimed_amount=claimed_amount,
                claim_currency=claim_currency,
                programme_start=programme_start,
                programme_end=programme_end,
                document_text=document_text,
                evidence=local_result["extraction"],
            )

            # =================================================
            # 6. RETURN A STRUCTURED EVIDENCE PACKAGE
            # =================================================

            return {
                "document_file": filename,
                "document_sha256": digest.hexdigest(),
                "document_size_bytes": total_bytes,
                "page_count": extracted["page_count"],
                "extraction_source": "local_deterministic",
                "extraction_status": local_result["status"],
                "evidence": local_result["extraction"],
                "review_reasons": local_result["review_reasons"],
                "recheck": recheck,
                "needs_human_review": (
                    extracted["needs_human_review"]
                    or local_result["needs_human_review"]
                    or recheck["needs_human_review"]
                ),
                "requires_reviewer_decision": True,
                "advisory_only": True,
            }

    except ReceiptExtractionError:

        # Avoid exposing internal parser details or file paths.

        raise HTTPException(
            status_code=422,
            detail="Replacement PDF could not be safely processed",
        ) from None
