"""Authenticated human reviewer finding assessment.

Finding assessments never approve or reject an entire claim.

Original findings and participant correction history remain
preserved. Reviewer assessments are recorded separately.
"""

from uuid import UUID, uuid4

from google.cloud import firestore

from app.storage import get_db

from app.correction_service import (
    SUPPORTED_RULES,
    MAX_CORRECTION_LENGTH,
    CorrectionNotFoundError,
    CorrectionConflictError,
)

from app.security.identity import (
    AuthenticatedIdentity,
    validate_identifier,
)

from app.security.claim_ownership import ClaimOwnership

from app.security.authorisation import can_access_claim

from app.security.permissions import Action

from app.security.workflow_audit import (
    create_workflow_audit_event,
)


# ============================================================
# 1. REVIEWER STATE TRANSITIONS
# ============================================================


from app.review_context import (
    build_review_context,
    validate_review_version,
    verify_review_version,
)

from app.retained_evidence import (
    verify_retained_document,
)

from app.evidence_binary import (
    EvidenceIntegrityError,
)


REVIEW_TRANSITIONS = {
    "open": {
        "waive": "waived",
    },
    "correction_submitted": {
        "resolve": "resolved",
        "waive": "waived",
        "return": "open",
    },
}

REVIEW_ACTIONS = frozenset({
    "resolve",
    "waive",
    "return",
})


# ============================================================
# 2. VALIDATE REVIEWER INPUT
# ============================================================

def validate_review_input(action, justification):
    """Validate the requested action and human justification."""

    if (
        not isinstance(action, str)
        or action not in REVIEW_ACTIONS
    ):
        raise ValueError("Invalid reviewer action")

    if not isinstance(justification, str):
        raise ValueError("Invalid review justification")

    justification = justification.strip()

    if not 1 <= len(justification) <= MAX_CORRECTION_LENGTH:
        raise ValueError("Invalid review justification length")

    return justification


def valid_record_id(value):
    """Accept only canonical UUID4 record identifiers."""

    if not isinstance(value, str):
        return False

    try:
        identifier = UUID(value)

        return (
            identifier.version == 4
            and str(identifier) == value
        )

    except ValueError:
        return False


# ============================================================
# 3. FINANCIAL RESOLUTION SAFEGUARDS
# ============================================================

def replacement_rules_pass(correction):
    """Require verified replacement evidence for resolution.

    Human review remains mandatory even when all rules pass.
    """

    if not isinstance(correction, dict):
        return False

    if not valid_record_id(correction.get("evidence_id")):
        return False

    recheck = correction.get("recheck")

    if not isinstance(recheck, dict):
        return False

    results = recheck.get("rule_results")

    return (
        isinstance(results, dict)
        and set(results) == SUPPORTED_RULES
        and all(
            result == "pass"
            for result in results.values()
        )
        and recheck.get("all_rules_passed") is True
        and recheck.get("requires_reviewer_decision") is True
        and recheck.get("advisory_only") is True
    )


# ============================================================
# 4. ATOMIC REVIEWER ASSESSMENT
# ============================================================

def _review_finding_body(
    transaction,
    finding_ref,
    workflow_ref,
    corrections,
    evidence_collection,
    review_ref,
    audit_ref,
    review,
    audit_event,
    *,
    preview_only=False,
):
    """Validate and persist one human finding assessment."""

    # Read the finding and finalisation guard before writes.

    finding_snapshot = finding_ref.get(
        transaction=transaction
    )

    workflow_snapshot = workflow_ref.get(
        transaction=transaction
    )

    if not finding_snapshot.exists:
        raise CorrectionNotFoundError("Finding not found")

    finding = finding_snapshot.to_dict()

    for field in ("claim_id", "line_id", "rule_id"):

        if finding.get(field) != review[field]:
            raise CorrectionNotFoundError("Finding not found")

    if workflow_snapshot.exists:
        raise CorrectionConflictError("Claim already finalised")

    previous_state = finding.get("state", "open")

    new_state = REVIEW_TRANSITIONS.get(
        previous_state, {}
    ).get(review["action"])

    if new_state is None:
        raise CorrectionConflictError(
            "Invalid finding state transition"
        )

    correction = None
    correction_id = None
    evidence = None

    # Verify the current correction rather than trusting
    # identifiers or evidence supplied by the API client.

    if previous_state == "correction_submitted":

        correction_id = finding.get("correction_id")

        if not valid_record_id(correction_id):
            raise CorrectionConflictError(
                "Invalid correction reference"
            )

        snapshot = corrections.document(
            correction_id
        ).get(transaction=transaction)

        if not snapshot.exists:
            raise CorrectionConflictError(
                "Correction record unavailable"
            )

        correction = snapshot.to_dict()

        expected = {
            "correction_id": correction_id,
            "claim_id": review["claim_id"],
            "line_id": review["line_id"],
            "rule_id": review["rule_id"],
            "participant_id": review["participant_id"],
            "state": "correction_submitted",
        }

        if any(
            correction.get(key) != value
            for key, value in expected.items()
        ):
            raise CorrectionConflictError(
                "Correction identity mismatch"
            )

    # --------------------------------------------------------
    # Resolve only when the complete financial recheck passes.
    # --------------------------------------------------------

    if review["action"] == "resolve":

        if not replacement_rules_pass(correction):
            raise CorrectionConflictError(
                "Replacement evidence requires further correction"
            )

    # Bind all assessment actions to the active evidence,
    # including return and waiver assessments.

    if (
        correction is not None
        and correction.get("evidence_id") is not None
    ):

        evidence_id = correction["evidence_id"]

        if not valid_record_id(evidence_id):

            raise CorrectionConflictError(
                "Invalid replacement evidence reference"
            )

        evidence_ref = evidence_collection.document(
            evidence_id
        )

        evidence_snapshot = evidence_ref.get(
            transaction=transaction
        )

        if not evidence_snapshot.exists:
            raise CorrectionConflictError(
                "Replacement evidence unavailable"
            )

        evidence = evidence_snapshot.to_dict()

        expected_evidence = {
            "evidence_id": evidence_id,
            "correction_id": correction_id,
            "claim_id": review["claim_id"],
            "line_id": review["line_id"],
            "participant_id": review["participant_id"],
        }

        if any(
            evidence.get(key) != value
            for key, value in expected_evidence.items()
        ):
            raise CorrectionConflictError(
                "Replacement evidence identity mismatch"
            )

        if (
            evidence.get("recheck") != correction["recheck"]
            or not correction.get("document_sha256")
            or evidence.get("document_sha256")
            != correction["document_sha256"]
        ):
            raise CorrectionConflictError(
                "Replacement evidence metadata mismatch"
            )

        # Verify the retained binary PDF before resolving.
        # Return and waiver remain available for evidence
        # requiring further investigation.

        if review["action"] == "resolve":

            try:

                verify_retained_document(
                    transaction,
                    evidence_ref,
                    evidence,
                )

            except EvidenceIntegrityError:

                raise CorrectionConflictError(
                    "Replacement document integrity verification failed"
                ) from None

    # Construct the assessment from server-side records.
    # Never trust correction IDs or hashes from the client.

    assessment = build_review_context(
        finding=finding,
        correction=correction,
        evidence=evidence,
        reviewer_id=review["reviewer_id"],
        action=review["action"],
    )

    # Preview uses the same transactional validation logic,
    # but returns before any database writes.

    if preview_only:

        return {
            **assessment,
            "finding": finding,
            "correction": correction,
            "evidence": evidence,
            "proposed_state": new_state,
        }

    # Compare the version inside the transaction to prevent
    # stale assessments and concurrent correction changes.

    verify_review_version(
        context=assessment,
        expected_version=review.get("expected_version"),
    )

    # --------------------------------------------------------
    # Construct immutable assessment history.
    # --------------------------------------------------------

    # Copy records because Firestore may retry transactions.

    from copy import deepcopy

    result = deepcopy(review)

    # Store the verified assessment rather than retaining
    # an unverified client-supplied version field.

    result.pop("expected_version", None)

    result.update({
        "assessment_version": assessment["version"],
        "reviewed_evidence_id": assessment["evidence_id"],
        "reviewed_document_sha256": (
            assessment["document_sha256"]
        ),

        # Preserve the exact correction metadata examined
        # by the authenticated human reviewer.
        "reviewed_correction_sha256": (
            assessment["correction_sha256"]
        ),

        # Preserve the exact replacement evidence metadata
        # examined during this human assessment.
        "reviewed_evidence_metadata_sha256": (
            assessment["evidence_metadata_sha256"]
        ),
        "previous_state": previous_state,
        "new_state": new_state,
        "correction_id": correction_id,
        "original_needs_human_review": bool(
            finding.get("needs_human_review")
        ),
        "replacement_recheck": (
            deepcopy(correction.get("recheck"))
            if correction is not None
            else None
        ),
    })

    event = deepcopy(audit_event)

    event["details"].update({
        "assessment_version": assessment["version"],
        "reviewed_evidence_id": assessment["evidence_id"],
        "reviewed_document_sha256": (
            assessment["document_sha256"]
        ),

        # Preserve the exact correction metadata examined
        # by the authenticated human reviewer.
        "reviewed_correction_sha256": (
            assessment["correction_sha256"]
        ),

        # Preserve the exact replacement evidence metadata
        # examined during this human assessment.
        "reviewed_evidence_metadata_sha256": (
            assessment["evidence_metadata_sha256"]
        ),
        "previous_state": previous_state,
        "new_state": new_state,
        "correction_id": correction_id,
    })

    # --------------------------------------------------------
    # All database reads are complete.
    # Perform the atomic writes.
    # --------------------------------------------------------

    updates = {
        "state": new_state,
        "latest_review_id": result["review_id"],
        "updated_at": result["reviewed_at"],
    }

    if review["action"] == "return":

        # Remove only the active correction reference.
        # Historical correction and review records remain.

        updates["correction_id"] = firestore.DELETE_FIELD

    transaction.update(finding_ref, updates)

    transaction.create(review_ref, result)

    transaction.create(audit_ref, event)

    return result


_review_finding_transaction = firestore.transactional(
    _review_finding_body
)


# ============================================================
# 5. AUTHENTICATED PUBLIC REVIEWER SERVICE
# ============================================================

def review_finding(
    identity: AuthenticatedIdentity,
    *,
    ownership: ClaimOwnership,
    line_id: str,
    rule_id: str,
    action: str,
    justification: str,
    expected_version: str,
) -> dict:
    """Perform one authorised human finding assessment."""

    if (
        not isinstance(identity, AuthenticatedIdentity)
        or not isinstance(ownership, ClaimOwnership)
    ):
        raise PermissionError("Access denied")

    if not can_access_claim(
        identity,
        Action.REVIEW,
        owner_participant_id=ownership.participant_id,
    ):
        raise PermissionError("Access denied")

    claim_id = validate_identifier(
        ownership.claim_id,
        "claim_id",
    )

    if not ownership.contains_line(line_id):
        raise CorrectionNotFoundError("Finding not found")

    if (
        not isinstance(rule_id, str)
        or rule_id not in SUPPORTED_RULES
    ):
        raise ValueError("Unsupported review rule")

    justification = validate_review_input(
        action,
        justification,
    )

    expected_version = validate_review_version(
        expected_version
    )

    review_id = str(uuid4())

    audit_event = create_workflow_audit_event(
        identity,
        claim_id=claim_id,
        event_type="CLAIM_REVIEWED",
        details={
            "review_id": review_id,
            "line_id": line_id,
            "rule_id": rule_id,
            "review_action": action,
            "justification": justification,
        },
    )

    review = {
        "review_id": review_id,
        "claim_id": claim_id,
        "participant_id": ownership.participant_id,
        "line_id": line_id,
        "rule_id": rule_id,
        "reviewer_id": identity.actor_id,
        "action": action,
        "justification": justification,
        "reviewed_at": audit_event["timestamp"],
        "expected_version": expected_version,
    }

    db = get_db()

    return _review_finding_transaction(
        db.transaction(),
        db.collection("findings").document(
            f"{line_id}-{rule_id}"
        ),
        db.collection("claim_workflows").document(
            claim_id
        ),
        db.collection("corrections"),
        db.collection("replacement_evidence"),
        db.collection("finding_reviews").document(
            review_id
        ),
        db.collection("audit_events").document(
            audit_event["event_id"]
        ),
        review,
        audit_event,
    )



# ============================================================
# READ-ONLY HUMAN FINDING ASSESSMENT PREVIEW
# ============================================================

def preview_finding_review(
    identity: AuthenticatedIdentity,
    *,
    ownership: ClaimOwnership,
    line_id: str,
    rule_id: str,
    action: str,
) -> dict:
    """Return the current authorised finding assessment."""

    if (
        not isinstance(identity, AuthenticatedIdentity)
        or not isinstance(ownership, ClaimOwnership)
    ):

        raise PermissionError("Access denied")

    if not can_access_claim(
        identity,
        Action.REVIEW,
        owner_participant_id=ownership.participant_id,
    ):

        raise PermissionError("Access denied")

    claim_id = validate_identifier(
        ownership.claim_id,
        "claim_id",
    )

    if not ownership.contains_line(line_id):

        raise CorrectionNotFoundError("Finding not found")

    if (
        not isinstance(rule_id, str)
        or rule_id not in SUPPORTED_RULES
    ):

        raise ValueError("Unsupported review rule")

    if (
        not isinstance(action, str)
        or action not in REVIEW_ACTIONS
    ):

        raise ValueError("Unsupported review action")

    db = get_db()

    assessment_request = {
        "claim_id": claim_id,
        "participant_id": ownership.participant_id,
        "line_id": line_id,
        "rule_id": rule_id,
        "reviewer_id": identity.actor_id,
        "action": action,
    }

    # The preview does not generate review IDs, create audit
    # events or perform any database writes.

    return _review_finding_transaction(
        db.transaction(),
        db.collection("findings").document(
            f"{line_id}-{rule_id}"
        ),
        db.collection("claim_workflows").document(
            claim_id
        ),
        db.collection("corrections"),
        db.collection("replacement_evidence"),
        None,
        None,
        assessment_request,
        None,
        preview_only=True,
    )
