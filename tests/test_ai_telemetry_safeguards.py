"""Regression tests for telemetry finalisation and review safeguards."""

from unittest.mock import patch

import pytest

from app.ai_config import AI_RECEIPT_ENABLED_ENV
from app.ai_receipt_extraction import extract_receipt_evidence
from app.ai_receipt_service import inspect_receipt_with_ai
from app.ai_telemetry import ReliabilityTelemetry


# ============================================================
# SYNTHETIC TEST CONFIGURATION
# ============================================================

PRIMARY_MODEL = "gemini-3.5-flash-lite"

DOCUMENT_TEXT = (
    "Total Amount: ZAR 250.00\n"
    "Purchase Date: 20 October 2026"
)

CLIENT_TARGET = (
    "app.ai_receipt_extraction.genai.Client"
)

EXTRACTION_TARGET = (
    "app.ai_receipt_service.extract_receipt_evidence"
)


@pytest.fixture
def telemetry():
    """Create an independent telemetry collector for each test."""

    return ReliabilityTelemetry(
        primary_model=PRIMARY_MODEL,
    )


def assert_not_attempted(metrics):
    """Verify that no provider attempt was recorded."""

    assert metrics["outcome"] == "not_attempted"
    assert metrics["attempt_count"] == 0
    assert metrics["retry_count"] == 0
    assert metrics["successful_model"] is None
    assert metrics["total_latency_seconds"] is not None
    assert metrics["total_latency_seconds"] >= 0
    assert metrics["recovered"] is False


# ============================================================
# EARLY EXTRACTION TERMINATION
# ============================================================


@pytest.mark.parametrize(
    "document_text",
    ["", "   ", None],
)
def test_invalid_document_finalises_telemetry(
    telemetry,
    document_text,
):
    """Invalid documents must terminate without contacting Gemini."""

    with patch(CLIENT_TARGET) as client:

        result = extract_receipt_evidence(
            document_text,
            telemetry=telemetry,
        )

        client.assert_not_called()

    assert result["status"] == "invalid_input"
    assert result["needs_human_review"] is True

    assert_not_attempted(telemetry.to_dict())


def test_missing_credentials_finalise_telemetry(
    monkeypatch,
    telemetry,
):
    """Missing credentials must not leave telemetry pending."""

    monkeypatch.delenv(
        "GEMINI_API_KEY",
        raising=False,
    )

    with patch(CLIENT_TARGET) as client:

        result = extract_receipt_evidence(
            DOCUMENT_TEXT,
            telemetry=telemetry,
        )

        client.assert_not_called()

    assert result["status"] == "unavailable"
    assert result["needs_human_review"] is True

    assert_not_attempted(telemetry.to_dict())


def test_client_initialisation_failure_finalises_telemetry(
    telemetry,
):
    """Client construction failures must terminate safely."""

    with patch(
        CLIENT_TARGET,
        side_effect=RuntimeError(
            "Synthetic client initialisation failure"
        ),
    ) as client:

        result = extract_receipt_evidence(
            DOCUMENT_TEXT,
            api_key="synthetic-test-key",
            telemetry=telemetry,
        )

        client.assert_called_once()

    assert result["status"] == "unavailable"
    assert result["needs_human_review"] is True

    assert_not_attempted(telemetry.to_dict())


# ============================================================
# DISABLED AI PROCESSING
# ============================================================


@pytest.mark.parametrize(
    "authorised, expected_review",
    [
        (False, False),
        (True, True),
    ],
)
def test_disabled_ai_review_behaviour(
    monkeypatch,
    authorised,
    expected_review,
):
    """Distinguish optional local inspection from requested AI."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "false",
    )

    with patch(EXTRACTION_TARGET) as extract:

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=authorised,
        )

        extract.assert_not_called()

    assert result["status"] == "disabled"
    assert result["extraction"] is None
    assert result["telemetry"] is None
    assert result["needs_human_review"] is expected_review

    if authorised:
        assert (
            "ai_processing_disabled"
            in result["review_reasons"]
        )
    else:
        assert result["review_reasons"] == []


# ============================================================
# DEFENSIVE TELEMETRY FINALISATION
# ============================================================


def test_orchestration_finalises_pending_telemetry(
    monkeypatch,
):
    """The orchestration boundary must never return pending metrics."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    with patch(
        EXTRACTION_TARGET,
        return_value={
            "status": "unavailable",
            "extraction": None,
            "needs_human_review": True,
            "review_reasons": ["ai_unavailable"],
        },
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["needs_human_review"] is True
    assert_not_attempted(result["telemetry"])


# ============================================================
# TRANSPORT AND EVIDENCE VALIDATION SEPARATION
# ============================================================


@pytest.mark.parametrize(
    "transport_outcome, evidence_status",
    [
        ("success", "needs_review"),
        ("budget_exhausted", "unavailable"),
        ("unavailable", "unavailable"),
    ],
)
def test_completed_transport_outcomes_are_preserved(
    monkeypatch,
    transport_outcome,
    evidence_status,
):
    """Evidence validation must not rewrite transport history."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    def simulated_extraction(document_text, **kwargs):
        metrics = kwargs["telemetry"]

        metrics.record_attempt(
            model=PRIMARY_MODEL,
            outcome=(
                "success"
                if transport_outcome == "success"
                else "failed"
            ),
            latency_seconds=0.1,
        )

        metrics.finish(
            outcome=transport_outcome,
            successful_model=(
                PRIMARY_MODEL
                if transport_outcome == "success"
                else None
            ),
        )

        return {
            "status": evidence_status,
            "extraction": None,
            "needs_human_review": True,
            "review_reasons": ["synthetic_review_warning"],
        }

    with patch(
        EXTRACTION_TARGET,
        side_effect=simulated_extraction,
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["status"] == evidence_status
    assert result["needs_human_review"] is True
    assert result["advisory_only"] is True

    metrics = result["telemetry"]

    assert metrics["outcome"] == transport_outcome
    assert metrics["attempt_count"] == 1
    assert metrics["total_latency_seconds"] is not None


def test_exception_preserves_successful_transport(
    monkeypatch,
):
    """A later integration failure must preserve transport success."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    def simulated_extraction(document_text, **kwargs):
        metrics = kwargs["telemetry"]

        metrics.record_attempt(
            model=PRIMARY_MODEL,
            outcome="success",
            latency_seconds=0.1,
        )

        metrics.finish(
            outcome="success",
            successful_model=PRIMARY_MODEL,
        )

        raise RuntimeError(
            "Synthetic post-transport integration failure"
        )

    with patch(
        EXTRACTION_TARGET,
        side_effect=simulated_extraction,
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["status"] == "unavailable"
    assert result["needs_human_review"] is True
    assert result["extraction"] is None
    assert result["advisory_only"] is True

    assert "ai_integration_failure" in result["review_reasons"]

    metrics = result["telemetry"]

    assert metrics["outcome"] == "success"
    assert metrics["successful_model"] == PRIMARY_MODEL
    assert metrics["attempt_count"] == 1
