"""Regression tests for optional AI receipt processing controls."""

import pytest

from app.ai_config import (
    AI_RECEIPT_ENABLED_ENV,
    is_ai_receipt_enabled,
    can_process_receipt_with_ai,
)


# ============================================================
# SERVER CONFIGURATION TESTS
# ============================================================


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, False),
        ("false", False),
        ("true", True),
        ("TRUE", True),
        (" true ", True),
        ("invalid", False),
        ("1", False),
        ("yes", False),
        ("", False),
        ("   ", False),
    ],
)
def test_ai_receipt_server_configuration(
    monkeypatch,
    value,
    expected,
):
    """Only an explicit true value enables AI processing."""

    if value is None:
        monkeypatch.delenv(
            AI_RECEIPT_ENABLED_ENV,
            raising=False,
        )
    else:
        monkeypatch.setenv(
            AI_RECEIPT_ENABLED_ENV,
            value,
        )

    assert is_ai_receipt_enabled() is expected


# ============================================================
# DUAL AUTHORISATION TESTS
# ============================================================


@pytest.mark.parametrize(
    "value, authorised, expected",
    [
        (None, False, False),
        (None, True, False),
        ("false", True, False),
        ("true", False, False),
        ("true", True, True),
        ("TRUE", True, True),
        (" true ", True, True),
        ("invalid", True, False),
        ("1", True, False),
        ("", True, False),
        ("true", "true", False),
        ("true", 1, False),
        ("true", None, False),
        ("true", [], False),
    ],
)
def test_ai_receipt_dual_authorisation(
    monkeypatch,
    value,
    authorised,
    expected,
):
    """Require both server enablement and boolean authorisation."""

    if value is None:
        monkeypatch.delenv(
            AI_RECEIPT_ENABLED_ENV,
            raising=False,
        )
    else:
        monkeypatch.setenv(
            AI_RECEIPT_ENABLED_ENV,
            value,
        )

    assert can_process_receipt_with_ai(
        authorised=authorised,
    ) is expected


# ============================================================
# DEFAULT SECURITY BEHAVIOUR
# ============================================================


def test_ai_processing_requires_explicit_authorisation(
    monkeypatch,
):
    """Server enablement alone must never authorise AI processing."""

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    assert can_process_receipt_with_ai() is False


def test_ai_configuration_is_evaluated_at_runtime(
    monkeypatch,
):
    """Configuration changes must not require a module reload."""

    monkeypatch.delenv(
        AI_RECEIPT_ENABLED_ENV,
        raising=False,
    )

    assert is_ai_receipt_enabled() is False

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "true",
    )

    assert is_ai_receipt_enabled() is True

    monkeypatch.setenv(
        AI_RECEIPT_ENABLED_ENV,
        "false",
    )

    assert is_ai_receipt_enabled() is False

    assert can_process_receipt_with_ai(
        authorised=True,
    ) is False
