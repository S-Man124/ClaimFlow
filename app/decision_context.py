"""Decision version binding and explicit human acknowledgement.

The decision context binds a human decision to the verified
claim state presented for assessment.

This module does not persist or authorise final decisions.
"""

import re
from hmac import compare_digest

from app.baseline_integrity import (
    BaselineIntegrityError,
    record_fingerprint,
)

from app.decision_validation import DecisionConflictError

from app.correction_service import MAX_CORRECTION_LENGTH


# ============================================================
# 1. SUPPORTED HUMAN DECISIONS
# ============================================================

SUPPORTED_DECISIONS = frozenset({
    "approve",
    "reject",
})


# ============================================================
# 2. VALIDATE HUMAN DECISION INPUT
# ============================================================

def validate_decision_input(
    *,
    action,
    justification,
    expected_version,
    acknowledged_flags,
):
    """Validate explicit human decision input."""

    if (
        not isinstance(action, str)
        or action not in SUPPORTED_DECISIONS
    ):

        raise ValueError(
            "Unsupported final decision"
        )

    if not isinstance(justification, str):

        raise ValueError(
            "Decision justification is required"
        )

    justification = justification.strip()

    if not (
        1 <= len(justification) <= MAX_CORRECTION_LENGTH
    ):

        raise ValueError(
            "Invalid decision justification length"
        )

    if (
        not isinstance(expected_version, str)
        or re.fullmatch(
            r"[0-9a-f]{64}",
            expected_version,
        ) is None
    ):

        raise ValueError(
            "Invalid decision context version"
        )

    if not isinstance(acknowledged_flags, list):

        raise ValueError(
            "Explicit review acknowledgements are required"
        )

    if any(
        not isinstance(flag, str)
        or not flag
        or len(flag) > 512
        for flag in acknowledged_flags
    ):

        raise ValueError(
            "Invalid review acknowledgement"
        )

    if len(set(acknowledged_flags)) != len(
        acknowledged_flags
    ):

        raise ValueError(
            "Duplicate review acknowledgement"
        )

    return {
        "action": action,
        "justification": justification,
        "expected_version": expected_version,
        "acknowledged_flags": sorted(acknowledged_flags),
    }


# ============================================================
# 3. COLLECT REQUIRED HUMAN REVIEW FLAGS
# ============================================================

def collect_review_flags(
    *,
    verified_baseline,
    resolutions,
):
    """Preserve original and replacement review requirements."""

    flags = set()

    # Original financial findings requiring human assessment.

    for finding_id, finding in (
        verified_baseline["findings"].items()
    ):

        if finding.get("needs_human_review") is True:

            flags.add(
                f"original-human-review:{finding_id}"
            )

    # Original suspicious-document observations.

    for observation_id in (
        verified_baseline["security_observations"]
    ):

        flags.add(
            f"original-security:{observation_id}"
        )

    # Replacement evidence requiring human assessment.

    for finding_id, resolution in resolutions.items():

        if resolution.get("needs_human_review") is True:

            flags.add(
                f"replacement-human-review:{finding_id}"
            )

        if resolution.get("security_detected") is True:

            flags.add(
                f"replacement-security:{finding_id}"
            )

    return sorted(flags)


# ============================================================
# 4. BUILD VERIFIED DECISION CONTEXT
# ============================================================

def build_decision_context(
    *,
    verified_baseline,
    resolutions,
    action,
):
    """Bind a decision to the exact verified claim state."""

    if (
        not isinstance(action, str)
        or action not in SUPPORTED_DECISIONS
    ):

        raise ValueError(
            "Unsupported final decision"
        )

    required_flags = collect_review_flags(
        verified_baseline=verified_baseline,
        resolutions=resolutions,
    )

    # Include historical correction flags for both outcomes.

    history = verified_baseline.get("workflow_history", {})

    required_flags = sorted(
        set(required_flags)
        | set(history.get("required_flags", []))
    )

    baseline = verified_baseline["baseline"]

    context = {
        "schema_version": 1,
        "action": action,
        "claim_id": baseline["claim_id"],
        "participant_id": baseline["participant_id"],
        "dataset_sha256": baseline["dataset_sha256"],
        "baseline": baseline,
        "findings": verified_baseline["findings"],
        "security_observations": (
            verified_baseline["security_observations"]
        ),
        "resolutions": resolutions,
        "workflow_history": history,
        "required_flags": required_flags,
    }

    try:

        version = record_fingerprint(context)

    except BaselineIntegrityError:

        raise DecisionConflictError(
            "Unable to verify decision context"
        ) from None

    return {
        "version": version,
        "action": action,
        "claim_id": baseline["claim_id"],
        "participant_id": baseline["participant_id"],
        "required_flags": required_flags,
    }


# ============================================================
# 5. REJECT STALE OR INCOMPLETE HUMAN DECISIONS
# ============================================================

def verify_decision_acknowledgement(
    *,
    context,
    decision_input,
):
    """Require current claim version and exact acknowledgements."""

    if context["action"] != decision_input["action"]:

        raise DecisionConflictError(
            "Decision action does not match assessment"
        )

    if not compare_digest(
        context["version"],
        decision_input["expected_version"],
    ):

        raise DecisionConflictError(
            "Claim changed after assessment; review it again"
        )

    # Every required flag must be acknowledged explicitly.
    # Unknown or outdated acknowledgements are also rejected.

    if (
        context["required_flags"]
        != decision_input["acknowledged_flags"]
    ):

        raise DecisionConflictError(
            "Required human review acknowledgements are incomplete"
        )
