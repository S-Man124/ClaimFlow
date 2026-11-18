
"""Tests for isolated PDF receipt processing."""

import tempfile
import unittest
from pathlib import Path
from queue import Empty
from unittest.mock import patch

from reportlab.pdfgen import canvas

from app.receipt_extraction import ReceiptExtractionError
from app.receipt_worker import extract_receipt_with_timeout


class ReceiptWorkerTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.folder = Path(self.temp_dir.name)

    def test_valid_pdf_extracts_text(self):
        path = self.folder / "valid.pdf"

        pdf = canvas.Canvas(str(path))
        pdf.drawString(50, 750, "Receipt Total: R250.00")
        pdf.save()

        result = extract_receipt_with_timeout(
            path,
            timeout_seconds=5,
        )

        self.assertEqual(result["filename"], "valid.pdf")
        self.assertIn("R250.00", result["text"])
        self.assertFalse(result["needs_human_review"])

    def test_invalid_pdf_is_rejected(self):
        path = self.folder / "invalid.pdf"
        path.write_bytes(b"NOT-A-PDF")

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_with_timeout(
                path,
                timeout_seconds=5,
            )

    def test_missing_pdf_is_rejected(self):
        path = self.folder / "missing.pdf"

        with self.assertRaises(ReceiptExtractionError):
            extract_receipt_with_timeout(
                path,
                timeout_seconds=5,
            )

    def test_invalid_timeout_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_receipt_with_timeout(
                "receipt.pdf",
                timeout_seconds=0,
            )

    def test_worker_timeout_terminates_process(self):
        with patch(
            "app.receipt_worker.multiprocessing.get_context"
        ) as mock_context:
            mock_process = mock_context.return_value.Process.return_value
            mock_process.pid = 12345
            mock_process.is_alive.side_effect = [True, True, False]

            mock_queue = mock_context.return_value.Queue.return_value
            mock_queue.get.side_effect = Empty

            with self.assertRaisesRegex(
                ReceiptExtractionError,
                "PDF processing exceeded the time limit",
            ):
                extract_receipt_with_timeout(
                    "slow.pdf",
                    timeout_seconds=0.1,
                )

            mock_process.terminate.assert_called_once()
            mock_process.kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
