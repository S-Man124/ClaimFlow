
"""Additional PDF receipt extraction security tests."""

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfWriter

from app.receipt_extraction import (
    ReceiptExtractionError,
    extract_receipt_text,
)


class ReceiptExtractionHardeningTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.folder = Path(self.temp_dir.name)

    def test_encrypted_pdf_is_rejected(self):
        path = self.folder / "encrypted.pdf"

        writer = PdfWriter()
        writer.add_blank_page(width=300, height=400)
        writer.encrypt("synthetic-test-password")

        with path.open("wb") as output:
            writer.write(output)

        with self.assertRaisesRegex(
            ReceiptExtractionError,
            "Encrypted PDFs are not supported",
        ):
            extract_receipt_text(path)

    def test_malformed_pdf_is_rejected(self):
        path = self.folder / "malformed.pdf"
        path.write_bytes(
            b"%PDF-1.7\nThis is not a valid PDF structure."
        )

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(path)

    def test_pdf_extension_with_non_pdf_content_is_rejected(self):
        path = self.folder / "fake.pdf"
        path.write_text(
            "This is plain text, not a PDF.",
            encoding="utf-8",
        )

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(path)

    def test_invalid_pdf_signature_is_rejected(self):
        path = self.folder / "invalid_signature.pdf"
        path.write_bytes(
            b"NOT-A-PDF\n" + b"0" * 100
        )

        with self.assertRaisesRegex(
            ReceiptExtractionError,
            "Invalid PDF file signature",
        ):
            extract_receipt_text(path)


if __name__ == "__main__":
    unittest.main()
