
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfWriter

from app.receipt_extraction import (
    ReceiptExtractionError,
    extract_receipt_text,
)


class ReceiptExtractionTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.folder = Path(self.temp_dir.name)

    def make_pdf(self, filename="receipt.pdf", pages=1):
        path = self.folder / filename
        writer = PdfWriter()

        for _ in range(pages):
            writer.add_blank_page(width=300, height=400)

        with path.open("wb") as output:
            writer.write(output)

        return path

    def test_missing_file(self):
        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(self.folder / "missing.pdf")

    def test_non_pdf_extension(self):
        path = self.folder / "receipt.txt"
        path.write_text("Not a PDF")

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(path)

    def test_empty_pdf(self):
        path = self.folder / "empty.pdf"
        path.write_bytes(b"")

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(path)

    def test_pdf_exceeding_size_limit(self):
        path = self.folder / "large.pdf"

        with path.open("wb") as output:
            output.truncate(5 * 1024 * 1024 + 1)

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(path)

    def test_too_many_pages(self):
        path = self.make_pdf(pages=11)

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_text(path)

    def test_blank_pdf_requires_review(self):
        path = self.make_pdf()

        with self.assertRaisesRegex(
            ReceiptExtractionError,
            "No selectable text",
        ):
            extract_receipt_text(path)

    def test_valid_pdf_extracts_text(self):
        path = self.make_pdf()

        with patch(
            "pypdf._page.PageObject.extract_text",
            return_value="Receipt Total: R250.00",
        ):
            result = extract_receipt_text(path)

        self.assertEqual(result["filename"], "receipt.pdf")
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["text"], "Receipt Total: R250.00")
        self.assertFalse(result["needs_human_review"])


if __name__ == "__main__":
    unittest.main()
