"""Configuration and authorisation for optional AI processing."""

import os


# External receipt processing is disabled by default.
AI_RECEIPT_ENABLED_ENV = "CLAIMFLOW_AI_RECEIPT_ENABLED"


def is_ai_receipt_enabled() -> bool:
    """Check whether server-side AI receipt processing is enabled."""

    value = os.getenv(
        AI_RECEIPT_ENABLED_ENV,
        "false",
    )

    # Fail closed when configuration is missing or invalid.
    return value.strip().lower() == "true"


def can_process_receipt_with_ai(
    *,
    authorised: bool = False,
) -> bool:
    """Require server enablement and explicit request authorisation."""

    # Both conditions must be satisfied before receipt
    # content can be transmitted to an external AI service.
    return (
        authorised is True
        and is_ai_receipt_enabled()
    )
