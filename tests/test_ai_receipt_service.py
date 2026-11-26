"""Regression tests for the AI receipt orchestration service."""

from unittest.mock import patch

import pytest

from app.ai_config import AI_RECEIPT_ENABLED_ENV
from app.ai_receipt_service import inspect_receipt_with_ai


# ============================================================
# SYNTHETIC TEST EVIDENCE
# ============================================================

DOCUMENT_TEXT = (
    "Total Amount: ZAR 250.00\n"
    "Purchase Date: 20 October 2026"
)

EXTRACTION_TARGET = (
    "app.ai_receipt_service.extract_receipt_evidence"
)


@pytest.fixture
def successful_result():
    """Return fresh synthetic AI evidence for each test."""

    return {
        "status": "success",
        "extraction": {
            "receipt_total": "250.00",
            "currency": "ZAR",
            "receipt_date": "2026-10-20",
            "amount_evidence": "Total Amount: ZAR 250.00",
            "date_evidence": "Purchase Date: 20 October 2026",
            "uncertain_fields": [],
        },
        "needs_human_review": False,
        "review_reasons": [],
        "advisory_only": True,
    }


# ============================================================
# AUTHORISATION AND PRIVACY
# ============================================================


@pytest.mark.parametrize(
    "configuration, authorised, expected_status",
    [
        (None, True, "disabled"),
        ("false", True, "disabled"),
        ("invalid", True, "disabled"),
        ("true", False, "not_authorised"),
        ("true", "true", "not_authorised"),
        ("true", 1, "not_authorised"),
    ],
)
def test_unauthorised_processing_never_calls_ai(
    monkeypatch,
    configuration,
    authorised,
    expected_status,
):
    """Blocked requests must never reach the extraction engine."""

    if configuration is None:
        monkeypatch.delenv(
            AI_RECEIPT_ENABLED_ENV,
            raising=False,
        )
    else:
        monkeypatch.setenv(
            AI_RECEIPT_ENABLED_ENV,
            configuration,
        )

    with patch(EXTRACTION_TARGET) as extract:

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=authorised,
        )

        extract.assert_not_called()

    assert result["status"] == expected_status
    assert result["extraction"] is None
    assert result["telemetry"] is None
    assert result["advisory_only"] is True


# ============================================================
# AUTHORISED EXTRACTION
# ============================================================


def test_authorised_receipt_extraction(
    monkeypatch,
    successful_result,
):
    """Preserve verified evidence and original currency."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    with patch(
        EXTRACTION_TARGET,
        return_value=successful_result,
    ) as extract:

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

        extract.assert_called_once()

        assert extract.call_args.args[0] == DOCUMENT_TEXT
        assert extract.call_args.kwargs["telemetry"] is not None

    assert result["status"] == "success"
    assert result["extraction"]["receipt_total"] == "250.00"
    assert result["extraction"]["currency"] == "ZAR"
    assert result["extraction"]["receipt_date"] == "2026-10-20"
    assert result["needs_human_review"] is False
    assert result["advisory_only"] is True
    assert result["telemetry"] is not None


# ============================================================
# HUMAN REVIEW SAFEGUARDS
# ============================================================


@pytest.mark.parametrize(
    "status",
    [
        "needs_review",
        "unavailable",
        "invalid_input",
        "invalid_model_output",
        "unexpected_status",
    ],
)
def test_unsuccessful_ai_results_require_human_review(
    monkeypatch,
    status,
):
    """Unsuccessful extraction must fail safely."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    with patch(
        EXTRACTION_TARGET,
        return_value={
            "status": status,
            "extraction": None,
            "needs_human_review": False,
            "review_reasons": [],
        },
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["needs_human_review"] is True
    assert result["advisory_only"] is True


def test_existing_ai_review_flag_is_preserved(
    monkeypatch,
    successful_result,
):
    """Successful extraction must not clear review warnings."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    successful_result["needs_human_review"] = True
    successful_result["review_reasons"] = [
        "suspicious_document_instruction",
    ]

    with patch(
        EXTRACTION_TARGET,
        return_value=successful_result,
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["needs_human_review"] is True
    assert (
        "suspicious_document_instruction"
        in result["review_reasons"]
    )


# ============================================================
# EXCEPTION HANDLING AND SAFE LOGGING
# ============================================================


def test_unexpected_ai_exception_is_handled_safely(
    monkeypatch,
    caplog,
):
    """Never expose sensitive provider exception messages."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    sensitive_message = "PRIVATE_PROVIDER_ERROR_DETAILS"

    with patch(
        EXTRACTION_TARGET,
        side_effect=RuntimeError(sensitive_message),
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["status"] == "unavailable"
    assert result["extraction"] is None
    assert result["needs_human_review"] is True
    assert result["advisory_only"] is True
    assert "ai_integration_failure" in result["review_reasons"]
    assert sensitive_message not in str(result)
    assert sensitive_message not in caplog.text


# ============================================================
# ADVISORY-ONLY ENFORCEMENT
# ============================================================


def test_ai_results_are_always_advisory(
    monkeypatch,
    successful_result,
):
    """AI must never acquire claim decision authority."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    successful_result["advisory_only"] = False

    with patch(
        EXTRACTION_TARGET,
        return_value=successful_result,
    ):

        result = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert result["advisory_only"] is True


# ============================================================
# TELEMETRY ISOLATION
# ============================================================


def test_each_ai_operation_has_independent_telemetry(
    monkeypatch,
    successful_result,
):
    """Separate requests must not share telemetry records."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    with patch(
        EXTRACTION_TARGET,
        return_value=successful_result,
    ):

        first = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

        second = inspect_receipt_with_ai(
            DOCUMENT_TEXT,
            authorised=True,
        )

    assert (
        first["telemetry"]["request_id"]
        != second["telemetry"]["request_id"]
    )
