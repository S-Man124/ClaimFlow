
"""Text extraction from local, text-based PDF receipts."""

from pathlib import Path

from pypdf import PdfReader


# PDF processing limits
MAX_PDF_SIZE_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 10
MAX_EXTRACTED_CHARS = 50_000


class ReceiptExtractionError(Exception):
    """Raised when a receipt cannot be safely processed."""


def extract_receipt_text(file_path: str | Path) -> dict:
    """Extract text from a local PDF with basic resource limits."""

    path = Path(file_path)

    # Step 1: Confirm the file exists.
    if not path.is_file():
        raise ReceiptExtractionError(
            "Receipt file not found"
        )

    # Step 2: Validate the file extension.
    if path.suffix.lower() != ".pdf":
        raise ReceiptExtractionError(
            "Only PDF files are supported"
        )

    # Step 3: Validate file size.
    file_size = path.stat().st_size

    if file_size > MAX_PDF_SIZE_BYTES:
        raise ReceiptExtractionError(
            "PDF exceeds the 5 MB size limit"
        )

    if file_size == 0:
        raise ReceiptExtractionError(
            "PDF file is empty"
        )

    try:
        with path.open("rb") as file:

            # Step 4: Validate the PDF signature.
            if file.read(5) != b"%PDF-":
                raise ReceiptExtractionError(
                    "Invalid PDF file signature"
                )

            # Return to the beginning of the file.
            file.seek(0)

            # Step 5: Open the PDF using strict parsing.
            reader = PdfReader(file, strict=True)

            # Step 6: Reject encrypted PDFs.
            if reader.is_encrypted:
                raise ReceiptExtractionError(
                    "Encrypted PDFs are not supported"
                )

            # Step 7: Validate page count.
            page_count = len(reader.pages)

            if page_count == 0 or page_count > MAX_PDF_PAGES:
                raise ReceiptExtractionError(
                    "PDF page count is outside allowed limits"
                )

            # Step 8: Extract text with character limits.
            text_parts = []
            total_chars = 0

            for page in reader.pages:
                page_text = page.extract_text() or ""

                total_chars += len(page_text)

                if total_chars > MAX_EXTRACTED_CHARS:
                    raise ReceiptExtractionError(
                        "Extracted text exceeds the character limit"
                    )

                text_parts.append(page_text)

        # Step 9: Combine extracted text.
        extracted_text = "\n".join(text_parts).strip()

        # Step 10: Reject PDFs without selectable text.
        if not extracted_text:
            raise ReceiptExtractionError(
                "No selectable text found; OCR may be required"
            )

        # Step 11: Return structured extraction results.
        return {
            "filename": path.name,
            "page_count": page_count,
            "text": extracted_text,
            "needs_human_review": False,
        }

    except ReceiptExtractionError:
        raise

    except Exception as exc:
        raise ReceiptExtractionError(
            "PDF could not be processed"
        ) from exc
