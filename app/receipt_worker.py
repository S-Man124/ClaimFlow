
"""Run PDF receipt extraction in a separate process."""

import math
import multiprocessing
from pathlib import Path
from queue import Empty

from app.receipt_extraction import (
    ReceiptExtractionError,
    extract_receipt_text,
)

DEFAULT_TIMEOUT_SECONDS = 5


def _extract_worker(pdf_path: str, result_queue) -> None:
    """Extract PDF text inside a child process."""
    try:
        result = extract_receipt_text(pdf_path)
        result_queue.put(("success", result))
    except ReceiptExtractionError as exc:
        result_queue.put(("error", str(exc)))
    except Exception:
        result_queue.put(("error", "PDF could not be processed"))


def extract_receipt_with_timeout(
    pdf_path: str | Path,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict:
    """Extract a PDF in a child process with a timeout."""

    if (
        not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or not 0 < timeout_seconds <= 60
    ):
        raise ValueError("Timeout must be between 0 and 60 seconds")

    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue(maxsize=1)

    process = context.Process(
        target=_extract_worker,
        args=(str(pdf_path), result_queue),
    )

    try:
        process.start()

        try:
            status, payload = result_queue.get(
                timeout=timeout_seconds
            )
        except Empty as exc:
            process.join(0)

            if process.is_alive():
                raise ReceiptExtractionError(
                    "PDF processing exceeded the time limit"
                ) from exc

            raise ReceiptExtractionError(
                "PDF worker returned no result"
            ) from exc

        if status == "error":
            raise ReceiptExtractionError(payload)

        if status != "success" or not isinstance(payload, dict):
            raise ReceiptExtractionError(
                "PDF worker returned an invalid result"
            )

        return payload

    finally:
        if process.pid is not None:
            if process.is_alive():
                process.terminate()
                process.join(2)

                if process.is_alive():
                    process.kill()

            process.join()

        result_queue.cancel_join_thread()
        result_queue.close()
