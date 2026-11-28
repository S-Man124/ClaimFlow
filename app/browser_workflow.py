"""Secure browser access to ClaimFlow's human workflow.

Browser requests authenticate using signed session cookies.
Every POST request requires a session-bound CSRF token.

Existing API endpoint functions are reused so that browser
and API clients share the same authorisation, validation,
transactional services and response filtering.

No API credentials are exposed to frontend JavaScript.
"""

from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Header,
    Request,
)

from app.security.identity import AuthenticatedIdentity

from app.security.browser_session import (
    require_reviewer_session,
    verify_csrf_token,
)

from app.workflow_api import (
    ReviewPreviewRequest,
    ReviewSubmitRequest,
    DecisionPreviewRequest,
    DecisionSubmitRequest,
    preview_review_endpoint,
    submit_review_endpoint,
    preview_decision_endpoint,
    finalise_decision_endpoint,
)


# ============================================================
# 1. BROWSER WORKFLOW ROUTER
# ============================================================

router = APIRouter(
    prefix="/dashboard/workflow",
    tags=["Browser Workflow"],
    include_in_schema=False,
)


# ============================================================
# 2. SESSION AND CSRF SECURITY
# ============================================================

def require_workflow_session(
    request: Request,
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(require_reviewer_session),
    ],
    csrf_token: Annotated[
        str,
        Header(alias="X-CSRF-Token"),
    ] = "",
) -> AuthenticatedIdentity:
    """Authenticate a reviewer and validate CSRF protection.

    Reject missing or duplicate CSRF headers before invoking
    any workflow service.

    The authenticated identity is derived exclusively from
    the signed browser session, never from the request body.
    """

    supplied_headers = request.headers.getlist(
        "X-CSRF-Token"
    )

    if len(supplied_headers) != 1:

        # An empty token must fail existing CSRF validation.
        verify_csrf_token(request, "")

    verify_csrf_token(request, csrf_token)

    return identity


WorkflowIdentity = Annotated[
    AuthenticatedIdentity,
    Depends(require_workflow_session),
]


# ============================================================
# 3. HUMAN FINDING REVIEW PREVIEW
# ============================================================

@router.post(
    "/claims/{claim_id}/reviews/preview",
    status_code=200,
)
def browser_review_preview(
    claim_id: str,
    payload: ReviewPreviewRequest,
    identity: WorkflowIdentity,
):
    """Obtain a read-only, version-bound finding assessment."""

    return preview_review_endpoint(
        claim_id=claim_id,
        payload=payload,
        identity=identity,
    )


# ============================================================
# 4. HUMAN FINDING REVIEW SUBMISSION
# ============================================================

@router.post(
    "/claims/{claim_id}/reviews",
    status_code=201,
)
def browser_review_submit(
    claim_id: str,
    payload: ReviewSubmitRequest,
    identity: WorkflowIdentity,
):
    """Resolve, waive or return a finding as a human reviewer.

    The existing workflow service verifies the assessment
    version again inside its Firestore transaction.
    """

    return submit_review_endpoint(
        claim_id=claim_id,
        payload=payload,
        identity=identity,
    )


# ============================================================
# 5. FINAL HUMAN DECISION PREVIEW
# ============================================================

@router.post(
    "/claims/{claim_id}/decisions/preview",
    status_code=200,
)
def browser_decision_preview(
    claim_id: str,
    payload: DecisionPreviewRequest,
    identity: WorkflowIdentity,
):
    """Retrieve a verified final decision assessment.

    Required human-review and security acknowledgements
    are returned by the existing decision service.
    """

    return preview_decision_endpoint(
        claim_id=claim_id,
        payload=payload,
        identity=identity,
    )


# ============================================================
# 6. FINAL HUMAN DECISION SUBMISSION
# ============================================================

@router.post(
    "/claims/{claim_id}/decisions",
    status_code=201,
)
def browser_decision_submit(
    claim_id: str,
    payload: DecisionSubmitRequest,
    identity: WorkflowIdentity,
):
    """Submit an explicit human approval or rejection.

    The existing transactional service enforces:

    - Reviewer permissions.
    - Verified claim ownership.
    - Assessment version consistency.
    - Mandatory security acknowledgements.
    - Evidence integrity.
    - Duplicate decision protection.
    - Atomic decision and audit persistence.
    """

    return finalise_decision_endpoint(
        claim_id=claim_id,
        payload=payload,
        identity=identity,
    )


# ============================================================
# 7. AUTHENTICATED WORKFLOW DATA RETRIEVAL
# ============================================================

import json

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder

from app.config import DATA_FILE
from app.storage import get_db

from app.security.permissions import Action

from app.security.access_control import (
    require_dataset_access,
    require_claim_access,
)

from app.security.claim_ownership import (
    load_claim_ownership,
    OwnershipConfigurationError,
)

from app.findings_api import (
    claim_packet,
    download_replacement_evidence,
    load_findings,
)

from app.workflow_api import (
    select_fields,
    public_recheck,
)


ReviewerIdentity = Annotated[
    AuthenticatedIdentity,
    Depends(require_reviewer_session),
]


BROWSER_PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


def private_json(content):
    """Return private reviewer data without browser caching."""

    return JSONResponse(
        content=jsonable_encoder(content),
        headers=BROWSER_PRIVATE_HEADERS,
    )


# ============================================================
# 8. CLAIM SELECTION
# ============================================================

@router.get("/claims")
def browser_claims(identity: ReviewerIdentity):
    """Return the trusted synthetic claim selection list.

    Claim identifiers originate from the workbook ownership
    registry rather than from client-controlled input.
    """

    require_dataset_access(identity, Action.VIEW)

    try:

        ownership_registry = load_claim_ownership(
            DATA_FILE
        )

        claims = [
            {
                "claim_id": ownership.claim_id,
                "participant_id": ownership.participant_id,
                "line_count": len(ownership.line_ids),
            }
            for _, ownership in sorted(
                ownership_registry.items()
            )
        ]

    except OwnershipConfigurationError:

        raise HTTPException(
            status_code=503,
            detail="Claim ownership service unavailable",
            headers=BROWSER_PRIVATE_HEADERS,
        ) from None

    except Exception:

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve claims",
            headers=BROWSER_PRIVATE_HEADERS,
        ) from None

    return private_json({"claims": claims})


# ============================================================
# 9. EXPLICIT BASELINE INITIALISATION
# ============================================================

@router.post("/findings/load")
def browser_load_findings(identity: WorkflowIdentity):
    """Initialise verified claim baselines.

    This is an explicit authenticated POST operation.
    Existing workflow states and final decisions are
    preserved by the validated baseline service.
    """

    return load_findings(identity=identity)


# ============================================================
# 10. RESTRICTED REVIEWER PACKET SERIALISATION
# ============================================================

def browser_public_packet(packet):
    """Expose only fields needed by the reviewer interface.

    Do not expose raw audit events, internal storage
    fingerprints, document bytes or raw AI responses.
    """

    result = select_fields(
        packet,
        (
            "claim_id",
            "participant_id",
            "program",
            "total_claimed_usd",
            "status",
            "generated_at",
            "notice",
        ),
    )

    result["audit_visible"] = False

    result["lines"] = [
        select_fields(
            line,
            (
                "line_id",
                "category",
                "claimed",
                "expense_date",
                "document_file",
                "receipt_total",
                "receipt_date",
                "result",
                "original_result",
                "current_result",
                "resolved_finding_count",
                "unresolved_finding_count",
            ),
        )
        for line in packet.get("lines", [])
    ]

    finding_fields = (
        "claim_id",
        "line_id",
        "rule_id",
        "error_type",
        "explanation",
        "owner",
        "state",
        "document_file",
        "needs_human_review",
        "correction_id",
        "latest_review_id",
        "updated_at",
    )

    for field in (
        "findings",
        "unresolved_findings",
    ):

        result[field] = [
            select_fields(finding, finding_fields)
            for finding in packet.get(field, [])
        ]

    result["corrections"] = []

    for correction in packet.get("corrections", []):

        public_correction = select_fields(
            correction,
            (
                "correction_id",
                "evidence_id",
                "claim_id",
                "line_id",
                "rule_id",
                "explanation",
                "document_file",
                "document_sha256",
                "submitted_at",
                "state",
                "requires_reviewer_decision",
            ),
        )

        public_correction["recheck"] = public_recheck(
            correction.get("recheck")
        )

        result["corrections"].append(
            public_correction
        )

    result["decisions"] = [
        select_fields(
            decision,
            (
                "decision_id",
                "claim_id",
                "reviewer_id",
                "action",
                "outcome",
                "justification",
                "decided_at",
                "acknowledged_flags",
                "human_decision",
                "finalised",
            ),
        )
        for decision in packet.get("decisions", [])
    ]

    result["security_flags"] = [
        select_fields(
            observation,
            (
                "claim_id",
                "line_id",
                "rule_id",
                "document_file",
                "observation_type",
                "needs_human_review",
            ),
        )
        for observation in packet.get(
            "security_flags", []
        )
    ]

    return result


# ============================================================
# 11. CURRENT PERSISTED CLAIM PACKET
# ============================================================

@router.get("/claims/{claim_id}/packet")
def browser_claim_packet(
    claim_id: str,
    identity: ReviewerIdentity,
):
    """Retrieve current persisted claim workflow information.

    A missing baseline must never be presented as a clean
    or approval-ready claim.
    """

    try:

        # The API endpoint independently verifies ownership
        # and applies shared workflow readiness checks.
        response = claim_packet(
            claim_id=claim_id,
            fmt="json",
            identity=identity,
        )

        packet = json.loads(response.body)

        # Retain the restricted browser response contract.
        result = browser_public_packet(packet)

        # Copy only the explicit public readiness fields.
        for field in (
            "baseline_ready",
            "finalised",
            "workflow_enabled",
            "status",
        ):
            result[field] = packet[field]

        return private_json(result)

    except HTTPException:

        raise

    except Exception:

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve claim workflow",
            headers=BROWSER_PRIVATE_HEADERS,
        ) from None


# ============================================================
# 12. AUTHENTICATED REPLACEMENT PDF DOWNLOAD
# ============================================================

@router.get(
    "/claims/{claim_id}/evidence/{evidence_id}"
)
def browser_download_evidence(
    claim_id: str,
    evidence_id: str,
    identity: ReviewerIdentity,
):
    """Download verified replacement evidence.

    Reuse existing ownership checks, PDF reconstruction,
    SHA-256 integrity verification and attachment headers.
    """

    return download_replacement_evidence(
        claim_id=claim_id,
        evidence_id=evidence_id,
        identity=identity,
    )
