"""Permanent regression tests for final human decisions."""

from copy import deepcopy
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from app.baseline_integrity import record_fingerprint

from app.decision_context import (
    validate_decision_input,
    build_decision_context,
    verify_decision_acknowledgement,
)

from app.decision_validation import DecisionConflictError

from app.decision_history import (
    collect_history_flags,
    build_history_summary,
    verify_resolution_audits,
)

from app.decision_service import (
    require_decision_access,
    verify_not_finalised,
    _preview_decision_body,
    _finalise_decision_body,
)


# ============================================================
# 1. SHARED SYNTHETIC TEST FIXTURES
# ============================================================

@pytest.fixture
def verified():

    return {
        "baseline": {
            "claim_id": "C10",
            "participant_id": "P-1010",
            "dataset_sha256": "a" * 64,
        },
        "findings": {
            "C10-L1-R2": {
                "state": "resolved",
                "needs_human_review": True,
            },
        },
        "security_observations": {
            "C10-S1": {
                "needs_human_review": True,
            },
        },
        "workflow_history": {
            "fingerprints": {},
            "required_flags": [
                "historical-security:test-correction",
            ],
        },
    }


@pytest.fixture
def resolutions():

    return {
        "C10-L1-R2": {
            "needs_human_review": True,
            "security_detected": True,
            "document_sha256": "b" * 64,
        },
    }


@pytest.fixture
def valid_input():

    return {
        "action": "approve",
        "justification": "Verified supporting evidence",
        "expected_version": "a" * 64,
        "acknowledged_flags": [],
    }


def assert_no_writes(transaction):

    transaction.create.assert_not_called()
    transaction.update.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


# ============================================================
# 2. STRICT HUMAN DECISION INPUT VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "field,value",
    [
        ("action", "automatic"),
        ("action", "APPROVE"),
        ("action", None),
        ("action", []),
        ("justification", ""),
        ("justification", "   "),
        ("justification", None),
        ("justification", 123),
        ("justification", "x" * 2001),
        ("expected_version", None),
        ("expected_version", "a" * 63),
        ("expected_version", "g" * 64),
        ("expected_version", "A" * 64),
        ("acknowledged_flags", None),
        ("acknowledged_flags", "flag"),
        ("acknowledged_flags", {}),
        ("acknowledged_flags", [None]),
        ("acknowledged_flags", [""]),
        ("acknowledged_flags", ["x" * 513]),
        ("acknowledged_flags", ["flag", "flag"]),
    ],
)
def test_invalid_decision_input(valid_input, field, value):

    valid_input[field] = value

    with pytest.raises(ValueError):

        validate_decision_input(**valid_input)


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_valid_decision_input(valid_input, action):

    valid_input["action"] = action

    valid_input["justification"] = "  Human assessment  "

    valid_input["acknowledged_flags"] = ["z", "a"]

    result = validate_decision_input(**valid_input)

    assert result["action"] == action
    assert result["justification"] == "Human assessment"
    assert result["acknowledged_flags"] == ["a", "z"]

    # Caller-owned input must remain unchanged.

    assert valid_input["acknowledged_flags"] == ["z", "a"]


# ============================================================
# 3. DECISION CONTEXT AND ACKNOWLEDGEMENT
# ============================================================

def test_all_review_flags_preserved(verified, resolutions):

    context = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action="approve",
    )

    assert context["required_flags"] == sorted([
        "original-human-review:C10-L1-R2",
        "original-security:C10-S1",
        "replacement-human-review:C10-L1-R2",
        "replacement-security:C10-L1-R2",
        "historical-security:test-correction",
    ])

    assert len(context["version"]) == 64


def test_rejection_preserves_historical_flags(verified):

    context = build_decision_context(
        verified_baseline=verified,
        resolutions={},
        action="reject",
    )

    assert context["required_flags"] == sorted([
        "original-human-review:C10-L1-R2",
        "original-security:C10-S1",
        "historical-security:test-correction",
    ])


@pytest.mark.parametrize(
    "change",
    [
        "finding",
        "security",
        "evidence",
        "history",
        "dataset",
        "action",
    ],
)
def test_changed_context_invalidates_version(
    verified,
    resolutions,
    change,
):

    original = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action="approve",
    )

    action = "approve"

    if change == "finding":

        verified["findings"]["C10-L1-R2"]["state"] = "open"

    elif change == "security":

        verified["security_observations"].clear()

    elif change == "evidence":

        resolutions["C10-L1-R2"]["document_sha256"] = "c" * 64

    elif change == "history":

        verified["workflow_history"]["fingerprints"] = {
            "corrections": {"example": "d" * 64},
        }

    elif change == "dataset":

        verified["baseline"]["dataset_sha256"] = "e" * 64

    elif change == "action":

        action = "reject"

    updated = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action=action,
    )

    assert original["version"] != updated["version"]


@pytest.mark.parametrize(
    "change",
    [
        "missing_flag",
        "extra_flag",
        "wrong_version",
        "wrong_action",
    ],
)
def test_invalid_acknowledgement(
    verified,
    resolutions,
    change,
):

    context = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action="approve",
    )

    decision = validate_decision_input(
        action="approve",
        justification="Human assessment",
        expected_version=context["version"],
        acknowledged_flags=context["required_flags"],
    )

    if change == "missing_flag":

        decision["acknowledged_flags"].pop()

    elif change == "extra_flag":

        decision["acknowledged_flags"].append("unknown")

    elif change == "wrong_version":

        decision["expected_version"] = "0" * 64

    elif change == "wrong_action":

        decision["action"] = "reject"

    with pytest.raises(DecisionConflictError):

        verify_decision_acknowledgement(
            context=context,
            decision_input=decision,
        )


# ============================================================
# 4. HISTORICAL SECURITY FLAG PRESERVATION
# ============================================================

def test_historical_correction_flags():

    history = {
        "corrections": {
            "explanation-only": {
                "explanation": "Additional information",
            },
            "replacement": {
                "evidence_id": "document",
                "recheck": {
                    "needs_human_review": True,
                    "security_detected": True,
                },
            },
        },
    }

    assert collect_history_flags(history) == [
        "historical-human-review:replacement",
        "historical-security:replacement",
    ]


@pytest.mark.parametrize(
    "correction",
    [
        {"evidence_id": "document"},
        {"recheck": []},
        {"recheck": "invalid"},
        {"recheck": {}},
        {
            "recheck": {
                "needs_human_review": 1,
                "security_detected": False,
            },
        },
        {
            "recheck": {
                "needs_human_review": False,
                "security_detected": "false",
            },
        },
    ],
)
def test_invalid_historical_review_indicators(correction):

    with pytest.raises(DecisionConflictError):

        collect_history_flags({
            "corrections": {"test": correction},
        })


def test_history_fingerprint_changes():

    history = {
        "corrections": {
            "test": {"explanation": "Original explanation"},
        },
    }

    first = build_history_summary(history)

    history["corrections"]["test"]["explanation"] = (
        "Modified explanation"
    )

    second = build_history_summary(history)

    assert first != second


# ============================================================
# 5. HUMAN RESOLUTION AUDIT VALIDATION
# ============================================================

@pytest.fixture
def resolution_audit():

    resolution = {
        "review_id": "review-1",
        "line_id": "C10-L1",
        "rule_id": "R2",
        "correction_id": "correction-1",

        # Synthetic assessment binding values.
        # These tests validate audit consistency rather
        # than actual retained PDF reconstruction.

        "assessment_version": "a" * 64,
        "reviewed_evidence_id": "evidence-1",
        "reviewed_document_sha256": "b" * 64,

        # Synthetic fingerprints for isolated audit
        # consistency tests, not retained PDF validation.
        "reviewed_correction_sha256": "d" * 64,
        "reviewed_evidence_metadata_sha256": "e" * 64,
    }

    review = {
        "reviewer_id": "reviewer",
        "reviewed_at": "2026-11-28T08:00:00+00:00",
        "justification": "Verified evidence",
        "assessment_version": resolution[
            "assessment_version"
        ],
        "reviewed_evidence_id": resolution[
            "reviewed_evidence_id"
        ],
        "reviewed_document_sha256": resolution[
            "reviewed_document_sha256"
        ],
        "reviewed_correction_sha256": resolution[
            "reviewed_correction_sha256"
        ],
        "reviewed_evidence_metadata_sha256": resolution[
            "reviewed_evidence_metadata_sha256"
        ],
    }

    event = {
        "event_type": "CLAIM_REVIEWED",
        "actor_id": review["reviewer_id"],
        "actor_role": "reviewer",
        "timestamp": review["reviewed_at"],
        "details": {
            **resolution,
            "review_action": "resolve",
            "previous_state": "correction_submitted",
            "new_state": "resolved",
            "justification": review["justification"],
        },
    }

    history = {
        "finding_reviews": {"review-1": review},
        "audit_events": {"event-1": event},
    }

    return history, {"C10-L1-R2": resolution}


def test_matching_resolution_audit(resolution_audit):

    history, resolutions = resolution_audit

    verify_resolution_audits(history, resolutions)


@pytest.mark.parametrize(
    "change",
    [
        "missing_review",
        "missing_audit",
        "duplicate_audit",
        "actor",
        "timestamp",
        "role",
        "correction",
        "action",
        "justification",
    ],
)
def test_invalid_resolution_audit(resolution_audit, change):

    history, resolutions = resolution_audit

    event = history["audit_events"]["event-1"]

    if change == "missing_review":

        history["finding_reviews"].clear()

    elif change == "missing_audit":

        history["audit_events"].clear()

    elif change == "duplicate_audit":

        history["audit_events"]["event-2"] = deepcopy(event)

    elif change == "actor":

        event["actor_id"] = "other-reviewer"

    elif change == "timestamp":

        event["timestamp"] = "invalid"

    elif change == "role":

        event["actor_role"] = "admin"

    else:

        field = {
            "correction": "correction_id",
            "action": "review_action",
            "justification": "justification",
        }[change]

        event["details"][field] = "modified"

    with pytest.raises(DecisionConflictError):

        verify_resolution_audits(history, resolutions)


# ============================================================
# 6. FINALISATION GUARD VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "guard_exists,decision_exists",
    [
        (True, False),
        (False, True),
        (True, True),
    ],
)
def test_previous_decision_blocks_finalisation(
    guard_exists,
    decision_exists,
):

    transaction = Mock()

    db = Mock()

    guard_ref = db.collection.return_value.document.return_value

    guard_ref.get.return_value.exists = guard_exists

    query = (
        db.collection.return_value.where.return_value
        .limit.return_value
    )

    query.stream.return_value = (
        [Mock()] if decision_exists else []
    )

    with pytest.raises(DecisionConflictError):

        verify_not_finalised(transaction, db, "C10")

    assert_no_writes(transaction)


def test_unfinalised_claim_guard():

    transaction = Mock()

    db = Mock()

    guard_ref = db.collection.return_value.document.return_value

    guard_ref.get.return_value.exists = False

    (
        db.collection.return_value.where.return_value
        .limit.return_value.stream.return_value
    ) = []

    assert verify_not_finalised(
        transaction,
        db,
        "C10",
    ) is guard_ref

    assert_no_writes(transaction)


# ============================================================
# 7. READ-ONLY PREVIEW AND ATOMIC DECISION PERSISTENCE
# ============================================================

@pytest.mark.parametrize("action", ["approve", "reject"])
def test_preview_never_writes(verified, resolutions, action):

    transaction = Mock()

    db = Mock()

    context = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action=action,
    )

    with (
        patch("app.decision_service.verify_not_finalised"),
        patch(
            "app.decision_service.build_current_assessment",
            return_value=(context, verified, resolutions),
        ),
    ):

        result = _preview_decision_body(
            transaction,
            db,
            {"claim_id": "C10"},
            "a" * 64,
            action,
        )

    assert result["version"] == context["version"]
    assert result["action"] == action

    assert_no_writes(transaction)


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_atomic_final_decision(verified, resolutions, action):

    transaction = Mock()

    db = Mock()

    guard_ref = Mock()

    decision_ref = Mock()

    audit_ref = Mock()

    collections = {
        "decisions": Mock(),
        "audit_events": Mock(),
    }

    collections["decisions"].document.return_value = decision_ref

    collections["audit_events"].document.return_value = audit_ref

    db.collection.side_effect = collections.__getitem__

    context = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action=action,
    )

    decision_input = validate_decision_input(
        action=action,
        justification="Verified human assessment",
        expected_version=context["version"],
        acknowledged_flags=context["required_flags"],
    )

    decision_id = str(uuid4())

    audit_event = {
        "event_id": str(uuid4()),
        "timestamp": "2026-11-28T08:00:00+00:00",
        "actor_id": "reviewer",
    }

    with (
        patch(
            "app.decision_service.verify_not_finalised",
            return_value=guard_ref,
        ),
        patch(
            "app.decision_service.build_current_assessment",
            return_value=(context, verified, resolutions),
        ),
    ):

        result = _finalise_decision_body(
            transaction,
            db,
            {
                "claim_id": "C10",
                "participant_id": "P-1010",
            },
            "a" * 64,
            decision_input,
            decision_id,
            "reviewer",
            audit_event,
        )

    expected_outcome = (
        "approved" if action == "approve" else "rejected"
    )

    assert result["outcome"] == expected_outcome
    assert result["human_decision"] is True
    assert result["finalised"] is True
    assert result["reviewer_id"] == "reviewer"
    assert result["decision_id"] == decision_id
    assert result["assessment_version"] == context["version"]

    # Exactly three records must be scheduled for creation.

    assert transaction.create.call_count == 3

    calls = transaction.create.call_args_list

    assert calls[0].args == (decision_ref, result)

    assert calls[1].args[0] is guard_ref

    guard = calls[1].args[1]

    assert guard["decision_id"] == decision_id
    assert guard["outcome"] == expected_outcome
    assert guard["decision_sha256"] == record_fingerprint(result)

    assert calls[2].args == (audit_ref, audit_event)

    transaction.update.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


@pytest.mark.parametrize(
    "failure",
    ["finalised", "invalid_baseline", "stale_version", "missing_flags"],
)
def test_failed_decision_never_writes(
    verified,
    resolutions,
    failure,
):

    transaction = Mock()

    db = Mock()

    context = build_decision_context(
        verified_baseline=verified,
        resolutions=resolutions,
        action="approve",
    )

    decision_input = validate_decision_input(
        action="approve",
        justification="Human assessment",
        expected_version=context["version"],
        acknowledged_flags=context["required_flags"],
    )

    if failure == "stale_version":

        decision_input["expected_version"] = "0" * 64

    elif failure == "missing_flags":

        decision_input["acknowledged_flags"] = []

    with (
        patch(
            "app.decision_service.verify_not_finalised",
            return_value=Mock(),
        ) as guard,
        patch(
            "app.decision_service.build_current_assessment",
            return_value=(context, verified, resolutions),
        ) as assessment,
    ):

        if failure == "finalised":

            guard.side_effect = DecisionConflictError(
                "Already finalised"
            )

        elif failure == "invalid_baseline":

            assessment.side_effect = DecisionConflictError(
                "Invalid baseline"
            )

        with pytest.raises(DecisionConflictError):

            _finalise_decision_body(
                transaction,
                db,
                {
                    "claim_id": "C10",
                    "participant_id": "P-1010",
                },
                "a" * 64,
                decision_input,
                str(uuid4()),
                "reviewer",
                {
                    "event_id": str(uuid4()),
                    "timestamp": "2026-11-28T08:00:00+00:00",
                },
            )

    assert_no_writes(transaction)


# ============================================================
# 8. INVALID IDENTITY AND OWNERSHIP PROTECTION
# ============================================================

@pytest.mark.parametrize("action", ["approve", "reject"])
def test_unauthenticated_decision_denied(action):

    with pytest.raises(PermissionError):

        require_decision_access(
            None,
            None,
            action,
        )


# ============================================================
# 9. AUTHORITATIVE AUDIT ROLE PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "authoritative_role",
    [None, "admin", "submitter"],
)
def test_nested_role_cannot_authorise_resolution(
    resolution_audit,
    authoritative_role,
):

    history, resolutions = resolution_audit

    event = history["audit_events"]["event-1"]

    if authoritative_role is None:

        event.pop("actor_role", None)

    else:

        event["actor_role"] = authoritative_role

    # Nested metadata must never override the authenticated role.

    event["details"]["actor_role"] = "reviewer"

    with pytest.raises(DecisionConflictError):

        verify_resolution_audits(history, resolutions)


def test_actual_workflow_audit_factory_contract(
    resolution_audit,
):

    from app.security.identity import AuthenticatedIdentity
    from app.security.permissions import Role
    from app.security.workflow_audit import (
        create_workflow_audit_event,
    )

    history, resolutions = resolution_audit

    review = history["finding_reviews"]["review-1"]

    identity = AuthenticatedIdentity(
        actor_id=review["reviewer_id"],
        role=Role("reviewer"),
    )

    details = deepcopy(
        history["audit_events"]["event-1"]["details"]
    )

    event = create_workflow_audit_event(
        identity,
        claim_id="C10",
        event_type="CLAIM_REVIEWED",
        details=details,
    )

    review["reviewed_at"] = event["timestamp"]

    history["audit_events"] = {
        event["event_id"]: event,
    }

    assert event["actor_role"] == "reviewer"

    assert "actor_role" not in event["details"]

    verify_resolution_audits(history, resolutions)


# ============================================================
# 10. AUTHENTICATED DECISION ROLE REGRESSION
# ============================================================

@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize(
    "role",
    ["reviewer", "admin", "submitter"],
)
def test_authenticated_decision_permissions(action, role):

    from app.security.identity import AuthenticatedIdentity
    from app.security.permissions import Role
    from app.security.claim_ownership import ClaimOwnership

    ownership = ClaimOwnership(
        claim_id="C01",
        participant_id="P-1001",
        line_ids=frozenset({"C01-L1"}),
    )

    identity = AuthenticatedIdentity(
        actor_id=f"test-{role}",
        role=Role(role),
        participant_id=(
            "P-1001" if role == "submitter" else None
        ),
    )

    if role == "reviewer":

        require_decision_access(
            identity,
            ownership,
            action,
        )

    else:

        with pytest.raises(PermissionError):

            require_decision_access(
                identity,
                ownership,
                action,
            )



# ============================================================
# VERSIONED HUMAN ASSESSMENT AUDIT SECURITY
# ============================================================

@pytest.mark.parametrize(
    "field",
    [
        "assessment_version",
        "reviewed_evidence_id",
        "reviewed_document_sha256",
        "reviewed_correction_sha256",
        "reviewed_evidence_metadata_sha256",
    ],
)
@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "modified",
    ],
)
def test_review_assessment_audit_binding(
    resolution_audit,
    field,
    mutation,
):
    """Reject missing or modified human assessment bindings."""

    history, resolutions = resolution_audit

    event = history["audit_events"]["event-1"]

    details = event["details"]

    # Confirm the original fixture is valid before
    # introducing the deliberate integrity violation.

    verify_resolution_audits(
        history,
        resolutions,
    )

    if mutation == "missing":

        details.pop(field)

    else:

        details[field] = "c" * 64

    # An inconsistent human audit must never support
    # final claim approval.

    with pytest.raises(DecisionConflictError):

        verify_resolution_audits(
            history,
            resolutions,
        )
