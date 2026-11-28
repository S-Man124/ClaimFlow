"""Security and integration tests for the human workflow API.

Authentication and claim ownership validation are real.
Transactional services are mocked to isolate the HTTP boundary.
"""

import hashlib
import json

from copy import deepcopy
from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

from app.main import app

from app.correction_service import (
    CorrectionConflictError,
    CorrectionNotFoundError,
)

from app.decision_validation import DecisionConflictError


# ============================================================
# 1. SYNTHETIC AUTHENTICATION CREDENTIALS
# ============================================================

OWNER_TOKEN = "1" * 64
OTHER_TOKEN = "2" * 64
REVIEWER_TOKEN = "3" * 64
ADMIN_TOKEN = "4" * 64
UNKNOWN_TOKEN = "5" * 64

VERSION = "a" * 64

BASE_URL = "/api/v1/claims/C05"

REVIEW_PREVIEW = {
    "line_id": "C05-L1",
    "rule_id": "R2",
    "action": "resolve",
}

REVIEW_SUBMIT = {
    **REVIEW_PREVIEW,
    "justification": "Verified replacement receipt",
    "expected_version": VERSION,
}

DECISION_PREVIEW = {
    "action": "approve",
}

DECISION_SUBMIT = {
    **DECISION_PREVIEW,
    "justification": "Verified financial evidence",
    "expected_version": VERSION,
    "acknowledged_flags": [],
}


# Endpoint contracts used by parameterised tests.

OPERATIONS = [
    (
        "/reviews/preview",
        REVIEW_PREVIEW,
        "preview_finding_review",
    ),
    (
        "/reviews",
        REVIEW_SUBMIT,
        "review_finding",
    ),
    (
        "/decisions/preview",
        DECISION_PREVIEW,
        "preview_decision",
    ),
    (
        "/decisions",
        DECISION_SUBMIT,
        "finalise_decision",
    ),
]


# ============================================================
# 2. REAL AUTHENTICATION TEST FIXTURE
# ============================================================

@pytest.fixture
def client(monkeypatch):
    """Configure synthetic identities without real credentials."""

    registry = []

    for actor, role, token, participant in (
        ("owner", "submitter", OWNER_TOKEN, "P-1005"),
        ("other", "submitter", OTHER_TOKEN, "P-1006"),
        ("reviewer", "reviewer", REVIEWER_TOKEN, None),
        ("admin", "admin", ADMIN_TOKEN, None),
    ):

        record = {
            "actor_id": actor,
            "role": role,
            "token_digest": hashlib.sha256(
                token.encode("ascii")
            ).hexdigest(),
        }

        if participant is not None:

            record["participant_id"] = participant

        registry.append(record)

    monkeypatch.setenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        json.dumps(registry),
    )

    monkeypatch.setenv(
        "CLAIMFLOW_SESSION_SECRET",
        "e" * 64,
    )

    monkeypatch.setenv(
        "CLAIMFLOW_ALLOW_LOCAL_HTTP",
        "true",
    )

    with TestClient(app) as test_client:

        yield test_client


def headers(token):
    """Construct the established API authentication header."""

    if token is None:

        return {}

    return {"X-API-Key": token}


def assert_private(response):
    """Prevent caching of sensitive workflow responses."""

    assert response.headers["cache-control"] == "no-store"

    assert (
        response.headers["x-content-type-options"]
        == "nosniff"
    )


# ============================================================
# 3. AUTHENTICATION AND ROLE ENFORCEMENT
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    OPERATIONS,
)
@pytest.mark.parametrize(
    "token,expected_status",
    [
        (None, 401),
        (UNKNOWN_TOKEN, 401),
        (OWNER_TOKEN, 403),
        (OTHER_TOKEN, 403),
        (ADMIN_TOKEN, 403),
    ],
)
def test_workflow_rejects_unauthorised_identity(
    client,
    suffix,
    payload,
    service,
    token,
    expected_status,
):
    """Only authenticated reviewers may execute workflows."""

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(token),
            json=payload,
        )

        assert response.status_code == expected_status

        operation.assert_not_called()


# ============================================================
# 4. CLAIM AND LINE OWNERSHIP
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    OPERATIONS,
)
def test_workflow_rejects_unknown_claim(
    client,
    suffix,
    payload,
    service,
):
    """Unknown claims must not reach transactional services."""

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            "/api/v1/claims/UNKNOWN-CLAIM" + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=payload,
        )

        assert response.status_code == 404

        operation.assert_not_called()


@pytest.mark.parametrize(
    "suffix,payload,service",
    OPERATIONS[:2],
)
def test_review_rejects_foreign_line(
    client,
    suffix,
    payload,
    service,
):
    """A line from another claim cannot be reviewed."""

    request = {
        **payload,
        "line_id": "C06-L1",
    }

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=request,
        )

        assert response.status_code == 404

        operation.assert_not_called()


# ============================================================
# 5. CLIENT-CONTROLLED TRUSTED FIELDS
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    OPERATIONS,
)
@pytest.mark.parametrize(
    "field,value",
    [
        ("reviewer_id", "forged-reviewer"),
        ("participant_id", "forged-participant"),
        ("claim_id", "C06"),
        ("state", "resolved"),
        ("outcome", "approved"),
        ("human_decision", True),
        ("finalised", True),
    ],
)
def test_workflow_rejects_trusted_client_fields(
    client,
    suffix,
    payload,
    service,
    field,
    value,
):
    """Clients cannot override server-controlled authority."""

    request = {
        **payload,
        field: value,
    }

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=request,
        )

        assert response.status_code == 422

        operation.assert_not_called()


# ============================================================
# 6. MANDATORY ASSESSMENT VERSIONS
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    [OPERATIONS[1], OPERATIONS[3]],
)
@pytest.mark.parametrize(
    "version",
    [
        None,
        "",
        "invalid",
        "A" * 64,
        123,
        "a" * 63,
        "a" * 65,
    ],
)
def test_workflow_rejects_invalid_version(
    client,
    suffix,
    payload,
    service,
    version,
):
    """Mutation requests require valid SHA-256 versions."""

    request = {
        **payload,
        "expected_version": version,
    }

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=request,
        )

        assert response.status_code == 422

        operation.assert_not_called()


# ============================================================
# 7. REQUIRED REQUEST FIELDS
# ============================================================

MISSING_FIELD_CASES = [
    (suffix, payload, service, field)
    for suffix, payload, service in OPERATIONS
    for field in payload
]


@pytest.mark.parametrize(
    "suffix,payload,service,field",
    MISSING_FIELD_CASES,
)
def test_workflow_rejects_missing_fields(
    client,
    suffix,
    payload,
    service,
    field,
):
    """Every declared workflow field must be supplied."""

    request = deepcopy(payload)

    request.pop(field)

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=request,
        )

        assert response.status_code == 422

        operation.assert_not_called()


# ============================================================
# 8. INVALID WORKFLOW ACTIONS
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    OPERATIONS,
)
def test_workflow_rejects_invalid_action(
    client,
    suffix,
    payload,
    service,
):
    """Automatic approval is not a permitted workflow action."""

    request = {
        **payload,
        "action": "auto_approve",
    }

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=request,
        )

        assert response.status_code == 422

        operation.assert_not_called()


# ============================================================
# 9. SAFE SERVICE ERROR HANDLING
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    OPERATIONS,
)
@pytest.mark.parametrize(
    "error,expected_status",
    [
        (CorrectionNotFoundError, 404),
        (CorrectionConflictError, 409),
        (DecisionConflictError, 409),
        (PermissionError, 403),
        (ValueError, 422),
        (RuntimeError, 500),
    ],
)
def test_workflow_returns_safe_service_errors(
    client,
    suffix,
    payload,
    service,
    error,
    expected_status,
):
    """Internal errors must not disclose sensitive details."""

    with patch(
        f"app.workflow_api.{service}",
        side_effect=error("PRIVATE_INTERNAL_DETAIL"),
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json=payload,
        )

        assert response.status_code == expected_status

        assert "PRIVATE_INTERNAL_DETAIL" not in response.text

        assert_private(response)

        operation.assert_called_once()


# ============================================================
# 10. SUCCESSFUL REVIEW PREVIEW
# ============================================================

def test_successful_review_preview(client):
    """Return necessary assessment data without private records."""

    result = {
        "schema_version": 1,
        "version": VERSION,
        "reviewer_id": "reviewer",
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "action": "resolve",
        "state": "correction_submitted",
        "proposed_state": "resolved",
        "correction_id": "correction-1",
        "evidence_id": "evidence-1",
        "document_sha256": "b" * 64,
        "finding": {
            "claim_id": "C05",
            "line_id": "C05-L1",
            "rule_id": "R2",
            "explanation": "Receipt amount mismatch",
            "needs_human_review": True,
            "internal_data": "PRIVATE_FINDING",
        },
        "correction": {
            "correction_id": "correction-1",
            "explanation": "Corrected receipt supplied",
            "recheck": {
                "rule_results": {
                    "R1": "pass",
                    "R2": "pass",
                    "R3": "pass",
                },
                "all_rules_passed": True,
                "requires_reviewer_decision": True,
                "advisory_only": True,
                "raw_ai_output": "PRIVATE_AI",
            },
            "internal_data": "PRIVATE_CORRECTION",
        },
        "evidence": {
            "evidence_id": "evidence-1",
            "document_file": "replacement.pdf",
            "document_sha256": "b" * 64,
            "document_size_bytes": 1024,
            "document_bytes": "PRIVATE_BINARY",
            "raw_document_text": "PRIVATE_DOCUMENT",
        },
        "audit_events": ["PRIVATE_AUDIT"],
    }

    with patch(
        "app.workflow_api.preview_finding_review",
        return_value=result,
    ) as operation:

        response = client.post(
            BASE_URL + "/reviews/preview",
            headers=headers(REVIEWER_TOKEN),
            json=REVIEW_PREVIEW,
        )

        assert response.status_code == 200

        assert_private(response)

        body = response.json()

        assert body["version"] == VERSION

        assert body["proposed_state"] == "resolved"

        assert body["finding"]["needs_human_review"] is True

        assert body["correction"]["recheck"][
            "requires_reviewer_decision"
        ] is True

        assert body["evidence"]["document_file"] == (
            "replacement.pdf"
        )

        assert "PRIVATE_" not in response.text

        operation.assert_called_once()

        args, kwargs = operation.call_args

        # Identity and ownership must originate from the server.

        assert args[0].actor_id == "reviewer"

        assert kwargs["ownership"].claim_id == "C05"

        assert kwargs["ownership"].participant_id == "P-1005"

        assert kwargs["line_id"] == "C05-L1"

        assert kwargs["rule_id"] == "R2"

        assert kwargs["action"] == "resolve"


# ============================================================
# 11. REVIEW WITHOUT REPLACEMENT EVIDENCE
# ============================================================

def test_review_preview_without_evidence(client):
    """An open finding may be assessed without a correction."""

    result = {
        "version": VERSION,
        "action": "waive",
        "claim_id": "C05",
        "state": "open",
        "proposed_state": "waived",
        "finding": {
            "rule_id": "R2",
            "state": "open",
        },
        "correction": None,
        "evidence": None,
    }

    with patch(
        "app.workflow_api.preview_finding_review",
        return_value=result,
    ) as operation:

        response = client.post(
            BASE_URL + "/reviews/preview",
            headers=headers(REVIEWER_TOKEN),
            json={
                **REVIEW_PREVIEW,
                "action": "waive",
            },
        )

        assert response.status_code == 200

        body = response.json()

        assert body["correction"] is None

        assert body["evidence"] is None

        assert body["proposed_state"] == "waived"

        assert_private(response)

        assert operation.call_args.kwargs["action"] == "waive"


# ============================================================
# 12. SUCCESSFUL VERSIONED HUMAN REVIEW
# ============================================================

@pytest.mark.parametrize(
    "action,new_state",
    [
        ("resolve", "resolved"),
        ("waive", "waived"),
        ("return", "open"),
    ],
)
def test_successful_review_submission(
    client,
    action,
    new_state,
):
    """Preserve the human action and exact assessment version."""

    result = {
        "review_id": "review-1",
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "reviewer_id": "reviewer",
        "action": action,
        "previous_state": "correction_submitted",
        "new_state": new_state,
        "assessment_version": VERSION,
        "reviewed_evidence_id": "evidence-1",
        "reviewed_document_sha256": "b" * 64,

        # Server-generated metadata integrity bindings.
        "reviewed_correction_sha256": "d" * 64,
        "reviewed_evidence_metadata_sha256": "e" * 64,
        "audit_events": ["PRIVATE_AUDIT"],
        "internal_record": "PRIVATE_RECORD",
    }

    with patch(
        "app.workflow_api.review_finding",
        return_value=result,
    ) as operation:

        response = client.post(
            BASE_URL + "/reviews",
            headers=headers(REVIEWER_TOKEN),
            json={
                **REVIEW_SUBMIT,
                "action": action,
            },
        )

        assert response.status_code == 201

        assert_private(response)

        body = response.json()

        assert body["review_id"] == "review-1"

        assert body["reviewer_id"] == "reviewer"

        assert body["new_state"] == new_state

        assert body["assessment_version"] == VERSION

        # Verify all evidence integrity bindings survive
        # the authorised response serialization.

        assert body["reviewed_evidence_id"] == (
            result["reviewed_evidence_id"]
        )

        assert body["reviewed_document_sha256"] == (
            result["reviewed_document_sha256"]
        )

        assert body["reviewed_correction_sha256"] == (
            result["reviewed_correction_sha256"]
        )

        assert body["reviewed_evidence_metadata_sha256"] == (
            result["reviewed_evidence_metadata_sha256"]
        )

        assert "PRIVATE_" not in response.text

        operation.assert_called_once()

        args, kwargs = operation.call_args

        assert args[0].actor_id == "reviewer"

        assert kwargs["ownership"].claim_id == "C05"

        assert kwargs["expected_version"] == VERSION

        assert kwargs["action"] == action

        assert kwargs["justification"] == (
            REVIEW_SUBMIT["justification"]
        )


# ============================================================
# 13. SUCCESSFUL FINAL DECISION PREVIEW
# ============================================================

@pytest.mark.parametrize("action", ["approve", "reject"])
def test_successful_decision_preview(client, action):
    """Expose verified context and required security flags."""

    flags = [
        "original-human-review:C05-L1-R2",
    ]

    result = {
        "version": VERSION,
        "action": action,
        "claim_id": "C05",
        "participant_id": "P-1005",
        "required_flags": flags,
        "finding_states": {
            "C05-L1-R2": "resolved",
        },
        "resolutions": {
            "C05-L1-R2": {
                "line_id": "C05-L1",
                "rule_id": "R2",
                "review_id": "review-1",
                "evidence_id": "evidence-1",
                "document_sha256": "b" * 64,
                "assessment_version": VERSION,
                "needs_human_review": True,
                "internal_record": "PRIVATE_RESOLUTION",
            },
        },
        "security_observations": {
            "observation-1": {
                "rule_id": "R7",
                "line_id": "C05-L1",
                "needs_human_review": True,
                "raw_document_text": "PRIVATE_DOCUMENT",
            },
        },
        "workflow_history": {
            "internal_records": "PRIVATE_HISTORY",
        },
        "audit_events": ["PRIVATE_AUDIT"],
    }

    with patch(
        "app.workflow_api.preview_decision",
        return_value=result,
    ) as operation:

        response = client.post(
            BASE_URL + "/decisions/preview",
            headers=headers(REVIEWER_TOKEN),
            json={"action": action},
        )

        assert response.status_code == 200

        assert_private(response)

        body = response.json()

        assert body["version"] == VERSION

        assert body["action"] == action

        assert body["required_flags"] == flags

        assert body["finding_states"]["C05-L1-R2"] == (
            "resolved"
        )

        assert body["resolutions"]["C05-L1-R2"][
            "needs_human_review"
        ] is True

        assert body["security_observations"][
            "observation-1"
        ]["rule_id"] == "R7"

        assert "PRIVATE_" not in response.text

        operation.assert_called_once()

        args, kwargs = operation.call_args

        assert args[0].actor_id == "reviewer"

        assert kwargs["ownership"].claim_id == "C05"

        assert kwargs["action"] == action


# ============================================================
# 14. SUCCESSFUL HUMAN APPROVAL AND REJECTION
# ============================================================

@pytest.mark.parametrize(
    "action,outcome",
    [
        ("approve", "approved"),
        ("reject", "rejected"),
    ],
)
def test_successful_final_decision(
    client,
    action,
    outcome,
):
    """Forward the exact human decision and acknowledgements."""

    flags = [
        "original-human-review:C05-L1-R2",
    ]

    result = {
        "decision_id": "decision-1",
        "claim_id": "C05",
        "participant_id": "P-1005",
        "reviewer_id": "reviewer",
        "action": action,
        "outcome": outcome,
        "assessment_version": VERSION,
        "acknowledged_flags": flags,
        "human_decision": True,
        "finalised": True,
        "workflow_history": "PRIVATE_HISTORY",
        "audit_events": ["PRIVATE_AUDIT"],
    }

    with patch(
        "app.workflow_api.finalise_decision",
        return_value=result,
    ) as operation:

        response = client.post(
            BASE_URL + "/decisions",
            headers=headers(REVIEWER_TOKEN),
            json={
                **DECISION_SUBMIT,
                "action": action,
                "acknowledged_flags": flags,
            },
        )

        assert response.status_code == 201

        assert_private(response)

        body = response.json()

        assert body["decision_id"] == "decision-1"

        assert body["reviewer_id"] == "reviewer"

        assert body["outcome"] == outcome

        assert body["human_decision"] is True

        assert body["finalised"] is True

        assert body["assessment_version"] == VERSION

        assert body["acknowledged_flags"] == flags

        assert "PRIVATE_" not in response.text

        operation.assert_called_once()

        args, kwargs = operation.call_args

        assert args[0].actor_id == "reviewer"

        assert kwargs["ownership"].claim_id == "C05"

        assert kwargs["action"] == action

        assert kwargs["expected_version"] == VERSION

        assert kwargs["acknowledged_flags"] == flags

        assert kwargs["justification"] == (
            DECISION_SUBMIT["justification"]
        )


# ============================================================
# 15. INVALID SECURITY ACKNOWLEDGEMENT TYPES
# ============================================================

@pytest.mark.parametrize(
    "flags",
    [
        None,
        "security-flag",
        True,
        123,
        [123],
        [None],
        [""],
        ["a" * 513],
        {"flag": True},
    ],
)
def test_invalid_acknowledgement_types(client, flags):
    """Reject malformed acknowledgements before service calls."""

    with patch(
        "app.workflow_api.finalise_decision"
    ) as operation:

        response = client.post(
            BASE_URL + "/decisions",
            headers=headers(REVIEWER_TOKEN),
            json={
                **DECISION_SUBMIT,
                "acknowledged_flags": flags,
            },
        )

        assert response.status_code == 422

        operation.assert_not_called()


# ============================================================
# 16. INVALID HUMAN JUSTIFICATION
# ============================================================

@pytest.mark.parametrize(
    "suffix,payload,service",
    [OPERATIONS[1], OPERATIONS[3]],
)
@pytest.mark.parametrize(
    "justification",
    [
        None,
        "",
        123,
        True,
        "a" * 2001,
    ],
)
def test_invalid_justification(
    client,
    suffix,
    payload,
    service,
    justification,
):
    """Reject invalid human decision explanations."""

    with patch(
        f"app.workflow_api.{service}"
    ) as operation:

        response = client.post(
            BASE_URL + suffix,
            headers=headers(REVIEWER_TOKEN),
            json={
                **payload,
                "justification": justification,
            },
        )

        assert response.status_code == 422

        operation.assert_not_called()
