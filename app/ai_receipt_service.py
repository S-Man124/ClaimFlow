"""Orchestrate authorised AI receipt evidence extraction."""

import logging
import os

from app.ai_config import (
    can_process_receipt_with_ai,
    is_ai_receipt_enabled,
)
from app.ai_receipt_extraction import extract_receipt_evidence
from app.ai_telemetry import ReliabilityTelemetry


logger = logging.getLogger(__name__)


def inspect_receipt_with_ai(
    document_text: str,
    *,
    authorised: bool = False,
) -> dict:
    """Run optional AI extraction without overriding security controls."""

    # --------------------------------------------------------
    # 1. Enforce server-side configuration.
    # --------------------------------------------------------

    if not is_ai_receipt_enabled():
        return {
            "status": "disabled",
            "extraction": None,
            "needs_human_review": authorised is True,
            "review_reasons": (
                ["ai_processing_disabled"]
                if authorised is True else []
            ),
            "advisory_only": True,
            "telemetry": None,
        }

    # --------------------------------------------------------
    # 2. Require explicit authorisation for external processing.
    # --------------------------------------------------------

    if not can_process_receipt_with_ai(
        authorised=authorised,
    ):
        return {
            "status": "not_authorised",
            "extraction": None,
            "needs_human_review": False,
            "review_reasons": [],
            "advisory_only": True,
            "telemetry": None,
        }

    # --------------------------------------------------------
    # 3. Create isolated telemetry for this operation.
    # --------------------------------------------------------

    primary_model = (
        os.getenv("GEMINI_MODEL")
        or "gemini-3.5-flash-lite"
    )

    telemetry = ReliabilityTelemetry(
        primary_model=primary_model,
    )

    # --------------------------------------------------------
    # 4. Execute resilient AI receipt extraction.
    # --------------------------------------------------------

    try:
        result = extract_receipt_evidence(
            document_text,
            model=primary_model,
            telemetry=telemetry,
        )

        # Never expose unfinished reliability telemetry.
        if telemetry.outcome == "pending":
            telemetry.finish(
                outcome=(
                    "unavailable" if telemetry.attempts
                    else "not_attempted"
                ),
            )

        # Only a successful, independently validated result
        # may avoid additional AI-related review escalation.
        needs_review = (
            result.get("status") != "success"
            or result.get("needs_human_review") is not False
        )

        return {
            **result,
            "needs_human_review": needs_review,
            "advisory_only": True,
            "telemetry": telemetry.to_dict(),
        }

    except Exception as exc:

        # Never expose receipt contents, credentials,
        # or raw provider exception messages.
        logger.warning(
            "AI receipt integration failed: %s",
            type(exc).__name__,
        )

        if telemetry.outcome == "pending":
            telemetry.finish(outcome="unavailable")

        return {
            "status": "unavailable",
            "extraction": None,
            "needs_human_review": True,
            "review_reasons": [
                "ai_integration_failure",
            ],
            "advisory_only": True,
            "telemetry": telemetry.to_dict(),
        }
