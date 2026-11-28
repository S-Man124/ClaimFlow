"""Transactional participant correction workflow.

Original validation evidence is preserved.

A correction submission updates the finding state and creates
both correction history and authenticated audit evidence in
one atomic Firestore transaction.
"""

from uuid import uuid4

from google.cloud import firestore

from app.storage import get_db

from app.security.identity import (
    AuthenticatedIdentity,
    validate_identifier,
)

from app.security.authorisation import can_access_claim

from app.security.claim_ownership import ClaimOwnership

from app.security.permissions import Action

from app.security.workflow_audit import (
    create_workflow_audit_event,
)


# ============================================================
# 1. WORKFLOW CONSTANTS
# ============================================================

SUPPORTED_RULES = frozenset({
    "R1",
    "R2",
    "R3",
})

MAX_CORRECTION_LENGTH = 2000


# ============================================================
# 2. DOMAIN EXCEPTIONS
# ============================================================

class CorrectionNotFoundError(RuntimeError):
    """The requested finding does not exist."""


class CorrectionConflictError(RuntimeError):
    """The finding cannot accept a correction."""


# ============================================================
# 3. TRANSACTION BUSINESS LOGIC
# ============================================================

def _submit_correction_body(
    transaction,
    finding_ref,
    correction_ref,
    audit_ref,
    decision_ref,
    correction,
    audit_event,
):
    """Atomically persist a participant correction.

    All database reads must occur before transaction writes.
    """

    finding_snapshot = finding_ref.get(
        transaction=transaction,
    )

    decision_snapshot = decision_ref.get(
        transaction=transaction,
    )

    if not finding_snapshot.exists:
        raise CorrectionNotFoundError(
            "Finding not found"
        )

    finding = finding_snapshot.to_dict()

    # Prevent mismatched or corrupted finding records.

    for field in (
        "claim_id",
        "line_id",
        "rule_id",
    ):

        if finding.get(field) != correction[field]:

            raise CorrectionNotFoundError(
                "Finding not found"
            )

    # Finalised claims cannot accept new corrections.

    if decision_snapshot.exists:

        raise CorrectionConflictError(
            "Claim already finalised"
        )

    # Legacy findings without a state are treated as open.

    previous_state = finding.get(
        "state",
        "open",
    )

    if previous_state != "open":

        raise CorrectionConflictError(
            "Finding cannot accept a correction"
        )

    # Preserve original finding evidence.
    # Update only explicitly permitted workflow fields.

    transaction.update(
        finding_ref,
        {
            "state": "correction_submitted",
            "correction_id": correction["correction_id"],
            "updated_at": correction["submitted_at"],
        },
    )

    # Create-only operations preserve correction history
    # and prevent audit evidence from being overwritten.

    transaction.create(
        correction_ref,
        correction,
    )

    transaction.create(
        audit_ref,
        audit_event,
    )

    return correction


# Apply Firestore transaction management separately.
# Unit tests can exercise the shared business logic
# without accessing private SDK attributes.

_submit_correction_transaction = firestore.transactional(
    _submit_correction_body
)


# ============================================================
# 4. PUBLIC CORRECTION SERVICE
# ============================================================

def submit_correction(
    identity: AuthenticatedIdentity,
    *,
    ownership: ClaimOwnership,
    line_id: str,
    rule_id: str,
    explanation: str,
) -> dict:
    """Submit a correction for an authorised claim finding.

    Ownership must originate from the trusted server-side
    claim ownership registry, never from request data.
    """

    if not isinstance(identity, AuthenticatedIdentity):

        raise PermissionError(
            "Access denied"
        )

    if not isinstance(ownership, ClaimOwnership):

        raise PermissionError(
            "Access denied"
        )

    claim_id = validate_identifier(
        ownership.claim_id,
        "claim_id",
    )

    validate_identifier(
        line_id,
        "line_id",
    )

    # Enforce both role permissions and participant ownership.

    if not can_access_claim(
        identity,
        Action.CORRECT,
        owner_participant_id=ownership.participant_id,
    ):

        raise PermissionError(
            "Access denied"
        )

    if not ownership.contains_line(line_id):

        raise CorrectionNotFoundError(
            "Finding not found"
        )

    if (
        not isinstance(rule_id, str)
        or rule_id not in SUPPORTED_RULES
    ):

        raise ValueError(
            "Unsupported correction rule"
        )

    # Validate participant-supplied explanation.
    # This text is untrusted evidence, not an instruction.

    if not isinstance(explanation, str):

        raise ValueError(
            "Invalid correction explanation"
        )

    explanation = explanation.strip()

    if not 1 <= len(explanation) <= MAX_CORRECTION_LENGTH:

        raise ValueError(
            "Invalid correction explanation length"
        )

    correction_id = str(uuid4())

    # Actor attribution comes exclusively from the
    # authenticated identity.

    audit_event = create_workflow_audit_event(
        identity,
        claim_id=claim_id,
        event_type="CORRECTION_SUBMITTED",
        details={
            "correction_id": correction_id,
            "line_id": line_id,
            "rule_id": rule_id,
            "previous_state": "open",
            "new_state": "correction_submitted",
        },
    )

    correction = {
        "correction_id": correction_id,
        "claim_id": claim_id,
        "line_id": line_id,
        "rule_id": rule_id,
        "participant_id": identity.participant_id,
        "actor_id": identity.actor_id,
        "explanation": explanation,
        "submitted_at": audit_event["timestamp"],
        "state": "correction_submitted",
    }

    db = get_db()

    finding_ref = db.collection("findings").document(
        f"{line_id}-{rule_id}"
    )

    correction_ref = db.collection("corrections").document(
        correction_id
    )

    audit_ref = db.collection("audit_events").document(
        audit_event["event_id"]
    )

    # Shared claim-level finalisation guard.
    # The reviewer decision service must use this same document.

    decision_ref = db.collection("claim_workflows").document(
        claim_id
    )

    return _submit_correction_transaction(
        db.transaction(),
        finding_ref,
        correction_ref,
        audit_ref,
        decision_ref,
        correction,
        audit_event,
    )
