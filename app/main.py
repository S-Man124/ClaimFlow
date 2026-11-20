
"""ClaimFlow local development API."""

import tempfile
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    UploadFile,
)

from app.claimflow_pipeline import run_pipeline
from app.receipt_extraction import (
    MAX_PDF_SIZE_BYTES,
    ReceiptExtractionError,
)
from app.receipt_worker import extract_receipt_with_timeout
from app.security.api_access import require_demo_api_key
from app.security.security_checks import check_document_security


app = FastAPI(
    title="ClaimFlow API",
    description="Reimbursement validation and security inspection",
    version="0.1.0",
)

DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "ClaimFlow",
    }


@app.get(
    "/api/v1/demo/results",
    dependencies=[Depends(require_demo_api_key)],
)
def demo_results():
    """Read the local synthetic dataset for development only."""

    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503,
            detail="Synthetic demo dataset is unavailable",
        )

    return run_pipeline(DATA_FILE)


@app.post(
    "/api/v1/receipts/inspect",
    dependencies=[Depends(require_demo_api_key)],
)
def inspect_uploaded_receipt(
    claim_id: str = Form(..., min_length=1, max_length=100),
    line_id: str = Form(..., min_length=1, max_length=100),
    file: UploadFile = File(...),
):
    """Inspect an uploaded PDF receipt for suspicious instructions."""

    # Validate the client-supplied filename.
    filename = file.filename

    if (
        not filename
        or len(filename) > 150
        or "/" in filename
        or "\\" in filename
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
        or not filename.lower().endswith(".pdf")
    ):
        file.file.close()
        raise HTTPException(
            status_code=400,
            detail="Invalid or unsupported PDF filename",
        )

    try:
        # Create an isolated temporary directory for the uploaded file.
        with tempfile.TemporaryDirectory(prefix="claimflow_") as directory:
            pdf_path = Path(directory) / "receipt.pdf"

            # Read the upload in bounded chunks.
            total_bytes = 0

            with pdf_path.open("wb") as destination:
                while chunk := file.file.read(64 * 1024):
                    total_bytes += len(chunk)

                    if total_bytes > MAX_PDF_SIZE_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="PDF exceeds the 5 MB size limit",
                        )

                    destination.write(chunk)

            # Extract text using our timeout-protected worker.
            extraction = extract_receipt_with_timeout(pdf_path)

            # Apply ClaimFlow Rule R7 security inspection.
            security_result = check_document_security(
                claim_id=claim_id,
                line_id=line_id,
                document_file=filename,
                document_text=extraction["text"],
            )

            return {
                "claim_id": claim_id,
                "line_id": line_id,
                "document_file": filename,
                "page_count": extraction["page_count"],
                "security_observations": security_result["observations"],
                "audit_events": security_result["audit_events"],
                "needs_human_review": (
                    extraction["needs_human_review"]
                    or bool(security_result["observations"])
                ),
            }

    except ReceiptExtractionError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    finally:
        file.file.close()
