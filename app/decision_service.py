"""Authorised human claim decisions.

Final decisions, workflow locks and audit events are
persisted atomically using Firestore transactions.

AI output is advisory and cannot authorise a decision.
"""

from uuid import uuid4

from google.cloud import firestore

from app.storage import get_db

from app.baseline_inventory import build_baseline_inventory

from app.baseline_integrity import record_fingerprint

from app.decision_validation import (
    DecisionConflictError,
    verify_completed_baseline,
)

from app.decision_evidence import verify_approval_evidence

from app.decision_history import (
    read_claim_history,
    verify_resolution_audits,
    build_history_summary,
)

from app.decision_context import (
    SUPPORTED_DECISIONS,
    validate_decision_input,
    build_decision_context,
    verify_decision_acknowledgement,
)

from app.security.identity import AuthenticatedIdentity

from app.security.claim_ownership import ClaimOwnership

from app.security.authorisation import can_access_claim

from app.security.permissions import Action

from app.security.workflow_audit import (
    create_workflow_audit_event,
)


# ============================================================
# 1. HUMAN DECISION AUTHORISATION
# ============================================================

def require_decision_access(identity, ownership, action):
    """Only an authorised human reviewer may decide a claim."""

    if not isinstance(identity, AuthenticatedIdentity):

        raise PermissionError(
            "Authenticated identity required"
        )

    if not isinstance(ownership, ClaimOwnership):

        raise PermissionError(
            "Trusted claim ownership required"
        )

    if (
        not isinstance(action, str)
        or action not in SUPPORTED_DECISIONS
    ):

        raise ValueError(
            "Unsupported final decision"
        )

    permission = (
        Action.APPROVE
        if action == "approve"
        else Action.REJECT
    )

    if not can_access_claim(
        identity,
        permission,
        owner_participant_id=ownership.participant_id,
    ):

        raise PermissionError(
            "Final decision permission denied"
        )


# ============================================================
# 2. LOAD TRUSTED CLAIM INVENTORY
# ============================================================

def load_decision_inventory(workbook_path, ownership):
    """Load trusted claim data independently of client input."""

    inventory = build_baseline_inventory(workbook_path)

    claim = inventory["claims"].get(ownership.claim_id)

    if claim is None:

        raise DecisionConflictError(
            "Trusted claim is unavailable"
        )

    if (
        claim["participant_id"] != ownership.participant_id
        or frozenset(claim["line_ids"]) != ownership.line_ids
    ):

        raise DecisionConflictError(
            "Trusted claim ownership has changed"
        )

    return claim, inventory["dataset_sha256"]


# ============================================================
# 3. CHECK FOR PREVIOUS FINAL DECISIONS
# ============================================================

def verify_not_finalised(transaction, db, claim_id):
    """Prevent duplicate or inconsistent final decisions."""

    guard_ref = db.collection(
        "claim_workflows"
    ).document(claim_id)

    guard = guard_ref.get(transaction=transaction)

    if guard.exists:

        raise DecisionConflictError(
            "Claim has already been finalised"
        )

    # Also detect historical decisions without a workflow lock.

    from google.cloud.firestore_v1.base_query import (
        FieldFilter,
    )

    existing = list(
        db.collection("decisions")
        .where(
            filter=FieldFilter(
                "claim_id",
                "==",
                claim_id,
            )
        )
        .limit(1)
        .stream(transaction=transaction)
    )

    if existing:

        raise DecisionConflictError(
            "Existing final decision requires reconciliation"
        )

    return guard_ref


# ============================================================
# 4. BUILD CURRENT VERIFIED ASSESSMENT
# ============================================================

def build_current_assessment(
    transaction,
    db,
    *,
    claim,
    dataset_sha256,
    action,
):
    """Read and validate the current claim state."""

    verified = verify_completed_baseline(
        transaction,
        db,
        claim=claim,
        dataset_sha256=dataset_sha256,
    )

    resolutions = {}

    if action == "approve":

        # Approval requires every financial finding to have
        # a verified human resolution and valid retained PDF.

        resolutions = verify_approval_evidence(
            transaction,
            db,
            verified_baseline=verified,
            claim_id=claim["claim_id"],
            participant_id=claim["participant_id"],
        )

    # Rejection does not require successful financial correction.
    # Preserve current finding and security states in its context.

    # Bind both approval and rejection to current history.

    history = read_claim_history(
        transaction,
        db,
        claim=claim,
    )

    if action == "approve":

        verify_resolution_audits(
            history,
            resolutions,
        )

    verified["workflow_history"] = build_history_summary(
        history
    )

    context = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action=action,
    )

    return context, verified, resolutions


# ============================================================
# 5. READ-ONLY DECISION PREVIEW
# ============================================================

def _preview_decision_body(
    transaction,
    db,
    claim,
    dataset_sha256,
    action,
):
    """Generate the assessment version without writing records."""

    verify_not_finalised(
        transaction,
        db,
        claim["claim_id"],
    )

    context, verified, resolutions = build_current_assessment(
        transaction,
        db,
        claim=claim,
        dataset_sha256=dataset_sha256,
        action=action,
    )

    return {
        **context,
        "finding_states": {
            identifier: record["state"]
            for identifier, record
            in verified["findings"].items()
        },
        "resolutions": resolutions,
        "security_observations": (
            verified["security_observations"]
        ),
    }


_preview_decision_transaction = firestore.transactional(
    _preview_decision_body
)


def preview_decision(
    identity,
    *,
    ownership,
    workbook_path,
    action,
):
    """Return a current assessment to an authorised reviewer."""

    require_decision_access(
        identity,
        ownership,
        action,
    )

    claim, dataset_sha256 = load_decision_inventory(
        workbook_path,
        ownership,
    )

    db = get_db()

    return _preview_decision_transaction(
        db.transaction(),
        db,
        claim,
        dataset_sha256,
        action,
    )


# ============================================================
# 6. ATOMIC FINAL DECISION TRANSACTION
# ============================================================

def _finalise_decision_body(
    transaction,
    db,
    claim,
    dataset_sha256,
    decision_input,
    decision_id,
    reviewer_id,
    audit_event,
):
    """Persist a final human decision only after validation."""

    claim_id = claim["claim_id"]

    # All reads must occur before scheduling any writes.

    guard_ref = verify_not_finalised(
        transaction,
        db,
        claim_id,
    )

    context, verified, resolutions = build_current_assessment(
        transaction,
        db,
        claim=claim,
        dataset_sha256=dataset_sha256,
        action=decision_input["action"],
    )

    # Reject stale versions and incomplete acknowledgements.

    verify_decision_acknowledgement(
        context=context,
        decision_input=decision_input,
    )

    outcome = (
        "approved"
        if decision_input["action"] == "approve"
        else "rejected"
    )

    finding_states = {
        identifier: record["state"]
        for identifier, record
        in verified["findings"].items()
    }

    # Preserve the verified decision context and human authority.

    decision = {
        "schema_version": 1,
        "decision_id": decision_id,
        "claim_id": claim_id,
        "participant_id": claim["participant_id"],
        "reviewer_id": reviewer_id,
        "action": decision_input["action"],
        "outcome": outcome,
        "justification": decision_input["justification"],
        "decided_at": audit_event["timestamp"],
        "dataset_sha256": dataset_sha256,
        "assessment_version": context["version"],
        "acknowledged_flags": (
            decision_input["acknowledged_flags"]
        ),
        "finding_states": finding_states,
        "resolutions": resolutions,
        "workflow_history": verified["workflow_history"],
        "security_observation_ids": sorted(
            verified["security_observations"]
        ),
        "human_decision": True,
        "finalised": True,
    }

    # Bind the workflow lock to the final decision record.

    guard = {
        "schema_version": 1,
        "claim_id": claim_id,
        "decision_id": decision_id,
        "outcome": outcome,
        "finalised": True,
        "finalised_at": decision["decided_at"],
        "decision_sha256": record_fingerprint(decision),
    }

    # --------------------------------------------------------
    # Schedule all three writes atomically.
    # create() prevents overwriting existing records.
    # --------------------------------------------------------

    transaction.create(
        db.collection("decisions").document(decision_id),
        decision,
    )

    transaction.create(
        guard_ref,
        guard,
    )

    transaction.create(
        db.collection("audit_events").document(
            audit_event["event_id"]
        ),
        audit_event,
    )

    return decision


_finalise_decision_transaction = firestore.transactional(
    _finalise_decision_body
)


# ============================================================
# 7. PUBLIC HUMAN DECISION SERVICE
# ============================================================

def finalise_decision(
    identity,
    *,
    ownership,
    workbook_path,
    action,
    justification,
    expected_version,
    acknowledged_flags,
):
    """Finalise a claim through an authorised human decision."""

    require_decision_access(
        identity,
        ownership,
        action,
    )

    decision_input = validate_decision_input(
        action=action,
        justification=justification,
        expected_version=expected_version,
        acknowledged_flags=acknowledged_flags,
    )

    claim, dataset_sha256 = load_decision_inventory(
        workbook_path,
        ownership,
    )

    # Generate stable identifiers before the transaction.
    # Firestore retries must not create new logical decisions.

    decision_id = str(uuid4())

    event_type = (
        "CLAIM_APPROVED"
        if action == "approve"
        else "CLAIM_REJECTED"
    )

    audit_event = create_workflow_audit_event(
        identity,
        claim_id=ownership.claim_id,
        event_type=event_type,
        details={
            "decision_id": decision_id,
            "decision_action": action,
            "justification": decision_input["justification"],
            "assessment_version": expected_version,
            "acknowledged_flags": (
                decision_input["acknowledged_flags"]
            ),
        },
    )

    db = get_db()

    return _finalise_decision_transaction(
        db.transaction(),
        db,
        claim,
        dataset_sha256,
        decision_input,
        decision_id,
        identity.actor_id,
        audit_event,
    )
