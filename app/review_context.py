"""Versioned human finding assessments.

Bind a reviewer assessment to the current finding,
active correction and retained evidence metadata.

This module does not grant permissions, persist reviews
or make final financial decisions.
"""

import re

from hmac import compare_digest

from app.baseline_integrity import (
    BaselineIntegrityError,
    record_fingerprint,
)

from app.correction_service import (
    CorrectionConflictError,
)


# ============================================================
# 1. SUPPORTED ASSESSMENT ACTIONS
# ============================================================

SUPPORTED_REVIEW_ACTIONS = frozenset({
    "resolve",
    "waive",
    "return",
})


# ============================================================
# 2. VALIDATE THE CLIENT-SUPPLIED ASSESSMENT VERSION
# ============================================================

def validate_review_version(version):
    """Require a canonical SHA-256 assessment version."""

    if (
        not isinstance(version, str)
        or re.fullmatch(r"[0-9a-f]{64}", version) is None
    ):

        raise ValueError("Invalid finding assessment version")

    return version


# ============================================================
# 3. CONSTRUCT A DETERMINISTIC ASSESSMENT CONTEXT
# ============================================================

def build_review_context(
    *,
    finding,
    correction,
    evidence,
    reviewer_id,
    action,
):
    """Fingerprint the exact records being assessed."""

    if not isinstance(finding, dict):

        raise CorrectionConflictError(
            "Invalid finding assessment record"
        )

    if correction is not None and not isinstance(
        correction, dict
    ):

        raise CorrectionConflictError(
            "Invalid correction assessment record"
        )

    if evidence is not None and not isinstance(
        evidence, dict
    ):

        raise CorrectionConflictError(
            "Invalid evidence assessment record"
        )

    if (
        not isinstance(action, str)
        or action not in SUPPORTED_REVIEW_ACTIONS
    ):

        raise ValueError("Unsupported finding assessment action")

    if (
        not isinstance(reviewer_id, str)
        or not reviewer_id.strip()
    ):

        raise ValueError("Invalid reviewer identity")

    # Evidence must belong to the active correction.
    # Never accept a document hash supplied independently
    # by an API client.

    if evidence is not None:

        if correction is None:

            raise CorrectionConflictError(
                "Evidence has no active correction"
            )

        if (
            evidence.get("correction_id")
            != correction.get("correction_id")
            or evidence.get("evidence_id")
            != correction.get("evidence_id")
            or evidence.get("document_sha256")
            != correction.get("document_sha256")
        ):

            raise CorrectionConflictError(
                "Assessment evidence reference mismatch"
            )

        document_sha256 = evidence.get("document_sha256")

        if (
            not isinstance(document_sha256, str)
            or re.fullmatch(
                r"[0-9a-f]{64}",
                document_sha256,
            ) is None
        ):

            raise CorrectionConflictError(
                "Invalid assessment document fingerprint"
            )

    else:

        document_sha256 = None

    # Include complete records rather than selected fields.
    # Changes to explanations, state, evidence or recheck
    # results must invalidate an earlier assessment.

    payload = {
        "schema_version": 1,
        "reviewer_id": reviewer_id,
        "action": action,
        "finding": finding,
        "correction": correction,
        "evidence": evidence,
    }

    try:

        version = record_fingerprint(payload)

        # Bind the complete correction record to the
        # authenticated human assessment.
        correction_sha256 = (
            record_fingerprint(correction)
            if correction is not None
            else None
        )

        # Bind the complete retained evidence metadata.
        # The original PDF fingerprint remains separate.
        evidence_metadata_sha256 = (
            record_fingerprint(evidence)
            if evidence is not None
            else None
        )

    except BaselineIntegrityError:

        raise CorrectionConflictError(
            "Unable to fingerprint finding assessment"
        ) from None

    return {
        "schema_version": 1,
        "version": version,
        "reviewer_id": reviewer_id,
        "action": action,
        "claim_id": finding.get("claim_id"),
        "line_id": finding.get("line_id"),
        "rule_id": finding.get("rule_id"),
        "state": finding.get("state", "open"),
        "correction_id": (
            correction.get("correction_id")
            if correction is not None
            else None
        ),
        "evidence_id": (
            evidence.get("evidence_id")
            if evidence is not None
            else None
        ),
        "document_sha256": document_sha256,

        # Server-generated metadata integrity bindings.
        "correction_sha256": correction_sha256,
        "evidence_metadata_sha256": (
            evidence_metadata_sha256
        ),
    }


# ============================================================
# 4. REJECT STALE ASSESSMENTS
# ============================================================

def verify_review_version(
    *,
    context,
    expected_version,
):
    """Require the current assessment to match the preview."""

    expected_version = validate_review_version(
        expected_version
    )

    current_version = context.get("version")

    if (
        not isinstance(current_version, str)
        or not compare_digest(
            current_version,
            expected_version,
        )
    ):

        raise CorrectionConflictError(
            "Finding assessment changed; refresh before reviewing"
        )
