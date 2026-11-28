"""Secure human review and final decision API.

This module exposes the validated workflow services without
allowing clients to control actor identity, ownership,
financial outcomes or internal workflow state.
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from pydantic import BaseModel, ConfigDict, Field

from app.config import DATA_FILE

from app.correction_service import (
    CorrectionConflictError,
    CorrectionNotFoundError,
    MAX_CORRECTION_LENGTH,
)

from app.decision_validation import DecisionConflictError

from app.reviewer_service import (
    preview_finding_review,
    review_finding,
)

from app.decision_service import (
    preview_decision,
    finalise_decision,
)

from app.security.api_identity import require_api_identity
from app.security.access_control import require_claim_access
from app.security.identity import AuthenticatedIdentity
from app.security.permissions import Action


logger = logging.getLogger(__name__)

# The parent findings router supplies the /api/v1 prefix.

router = APIRouter(tags=["Human Workflow"])

PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


# ============================================================
# 1. STRICT REQUEST VALIDATION
# ============================================================

class WorkflowRequest(BaseModel):
    """Reject unexpected and incorrectly typed client fields."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


Identifier = Annotated[
    str,
    Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$",
    ),
]

AssessmentVersion = Annotated[
    str,
    Field(
        min_length=64,
        max_length=64,
        pattern=r"^[a-f0-9]{64}$",
    ),
]

Justification = Annotated[
    str,
    Field(
        min_length=1,
        max_length=MAX_CORRECTION_LENGTH,
    ),
]

Acknowledgement = Annotated[
    str,
    Field(
        min_length=1,
        max_length=512,
    ),
]


class ReviewPreviewRequest(WorkflowRequest):
    """Request a read-only human finding assessment."""

    line_id: Identifier

    rule_id: Literal["R1", "R2", "R3"]

    action: Literal["resolve", "waive", "return"]


class ReviewSubmitRequest(ReviewPreviewRequest):
    """Submit a human review bound to a previous assessment."""

    justification: Justification

    expected_version: AssessmentVersion


class DecisionPreviewRequest(WorkflowRequest):
    """Request a read-only final decision assessment."""

    action: Literal["approve", "reject"]


class DecisionSubmitRequest(DecisionPreviewRequest):
    """Submit an explicitly authorised final human decision."""

    justification: Justification

    expected_version: AssessmentVersion

    acknowledged_flags: list[Acknowledgement]


# ============================================================
# 2. RESPONSE SECURITY
# ============================================================

def select_fields(record, fields):
    """Expose only explicitly approved response fields."""

    if record is None:
        return None

    return {
        field: record[field]
        for field in fields
        if field in record
    }


def public_recheck(record):
    """Expose financial recheck results without raw AI output."""

    return select_fields(
        record,
        (
            "rule_results",
            "all_rules_passed",
            "needs_human_review",
            "security_detected",
            "requires_reviewer_decision",
            "advisory_only",
            "review_reasons",
        ),
    )


def public_review_preview(result):
    """Return the assessment and necessary reviewer evidence."""

    response = select_fields(
        result,
        (
            "schema_version",
            "version",
            "reviewer_id",
            "action",
            "claim_id",
            "line_id",
            "rule_id",
            "state",
            "proposed_state",
            "correction_id",
            "evidence_id",
            "document_sha256",
            "correction_sha256",
            "evidence_metadata_sha256",
        ),
    )

    response["finding"] = select_fields(
        result.get("finding"),
        (
            "claim_id",
            "line_id",
            "rule_id",
            "error_type",
            "explanation",
            "document_file",
            "state",
            "needs_human_review",
            "owner",
        ),
    )

    correction = result.get("correction")

    response["correction"] = select_fields(
        correction,
        (
            "correction_id",
            "evidence_id",
            "explanation",
            "document_file",
            "document_sha256",
            "submitted_at",
            "state",
        ),
    )

    if correction is not None:

        response["correction"]["recheck"] = public_recheck(
            correction.get("recheck")
        )

    evidence = result.get("evidence")

    response["evidence"] = select_fields(
        evidence,
        (
            "evidence_id",
            "document_file",
            "document_sha256",
            "document_size_bytes",
            "submitted_at",
        ),
    )

    return response


def public_resolutions(resolutions):
    """Expose verified resolution summaries, not raw records."""

    return {
        identifier: select_fields(
            record,
            (
                "line_id",
                "rule_id",
                "correction_id",
                "review_id",
                "evidence_id",
                "reviewer_id",
                "document_sha256",
                "assessment_version",
                "reviewed_evidence_id",
                "reviewed_document_sha256",
                "reviewed_correction_sha256",
                "reviewed_evidence_metadata_sha256",
                "needs_human_review",
                "security_detected",
            ),
        )
        for identifier, record in resolutions.items()
    }


def public_decision_preview(result):
    """Expose decision context and required acknowledgements."""

    response = select_fields(
        result,
        (
            "version",
            "action",
            "claim_id",
            "participant_id",
            "required_flags",
            "finding_states",
        ),
    )

    response["resolutions"] = public_resolutions(
        result["resolutions"]
    )

    response["security_observations"] = {
        identifier: select_fields(
            record,
            (
                "claim_id",
                "line_id",
                "rule_id",
                "document_file",
                "observation_type",
                "needs_human_review",
            ),
        )
        for identifier, record
        in result["security_observations"].items()
    }

    return response


def workflow_response(operation, serializer, status_code):
    """Apply consistent response and exception handling."""

    try:

        result = operation()

        return JSONResponse(
            status_code=status_code,
            content=jsonable_encoder(serializer(result)),
            headers=PRIVATE_HEADERS,
        )

    except CorrectionNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Finding not found",
            headers=PRIVATE_HEADERS,
        ) from None

    except (CorrectionConflictError, DecisionConflictError):

        raise HTTPException(
            status_code=409,
            detail=(
                "Workflow assessment is unavailable, stale "
                "or incompatible with the current state"
            ),
            headers=PRIVATE_HEADERS,
        ) from None

    except PermissionError:

        raise HTTPException(
            status_code=403,
            detail="Access denied",
            headers=PRIVATE_HEADERS,
        ) from None

    except ValueError:

        raise HTTPException(
            status_code=422,
            detail="Invalid workflow data",
            headers=PRIVATE_HEADERS,
        ) from None

    except Exception:

        # Never log raw evidence, credentials or explanations.

        logger.error("ClaimFlow workflow operation failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to complete workflow operation",
            headers=PRIVATE_HEADERS,
        ) from None


# ============================================================
# 3. HUMAN REVIEW PREVIEW
# ============================================================

@router.post("/claims/{claim_id}/reviews/preview")
def preview_review_endpoint(
    claim_id: str,
    payload: ReviewPreviewRequest,
    identity: AuthenticatedIdentity = Depends(
        require_api_identity
    ),
):
    """Obtain an authorised, read-only review assessment."""

    ownership = require_claim_access(
        identity,
        Action.REVIEW,
        workbook_path=DATA_FILE,
        claim_id=claim_id,
        line_id=payload.line_id,
    )

    return workflow_response(
        lambda: preview_finding_review(
            identity,
            ownership=ownership,
            line_id=payload.line_id,
            rule_id=payload.rule_id,
            action=payload.action,
        ),
        public_review_preview,
        200,
    )


# ============================================================
# 4. VERSIONED HUMAN REVIEW SUBMISSION
# ============================================================

@router.post(
    "/claims/{claim_id}/reviews",
    status_code=201,
)
def submit_review_endpoint(
    claim_id: str,
    payload: ReviewSubmitRequest,
    identity: AuthenticatedIdentity = Depends(
        require_api_identity
    ),
):
    """Persist an explicitly authorised human finding review."""

    ownership = require_claim_access(
        identity,
        Action.REVIEW,
        workbook_path=DATA_FILE,
        claim_id=claim_id,
        line_id=payload.line_id,
    )

    return workflow_response(
        lambda: review_finding(
            identity,
            ownership=ownership,
            line_id=payload.line_id,
            rule_id=payload.rule_id,
            action=payload.action,
            justification=payload.justification,
            expected_version=payload.expected_version,
        ),
        lambda result: select_fields(
            result,
            (
                "review_id",
                "claim_id",
                "line_id",
                "rule_id",
                "reviewer_id",
                "action",
                "justification",
                "reviewed_at",
                "previous_state",
                "new_state",
                "correction_id",
                "assessment_version",
                "reviewed_evidence_id",
                "reviewed_document_sha256",
                "reviewed_correction_sha256",
                "reviewed_evidence_metadata_sha256",
            ),
        ),
        201,
    )


# ============================================================
# 5. FINAL DECISION PREVIEW
# ============================================================

@router.post("/claims/{claim_id}/decisions/preview")
def preview_decision_endpoint(
    claim_id: str,
    payload: DecisionPreviewRequest,
    identity: AuthenticatedIdentity = Depends(
        require_api_identity
    ),
):
    """Obtain a read-only final decision assessment."""

    permission = (
        Action.APPROVE
        if payload.action == "approve"
        else Action.REJECT
    )

    ownership = require_claim_access(
        identity,
        permission,
        workbook_path=DATA_FILE,
        claim_id=claim_id,
    )

    return workflow_response(
        lambda: preview_decision(
            identity,
            ownership=ownership,
            workbook_path=DATA_FILE,
            action=payload.action,
        ),
        public_decision_preview,
        200,
    )


# ============================================================
# 6. FINAL HUMAN DECISION
# ============================================================

@router.post(
    "/claims/{claim_id}/decisions",
    status_code=201,
)
def finalise_decision_endpoint(
    claim_id: str,
    payload: DecisionSubmitRequest,
    identity: AuthenticatedIdentity = Depends(
        require_api_identity
    ),
):
    """Finalise a claim through explicit human authority."""

    permission = (
        Action.APPROVE
        if payload.action == "approve"
        else Action.REJECT
    )

    ownership = require_claim_access(
        identity,
        permission,
        workbook_path=DATA_FILE,
        claim_id=claim_id,
    )

    return workflow_response(
        lambda: finalise_decision(
            identity,
            ownership=ownership,
            workbook_path=DATA_FILE,
            action=payload.action,
            justification=payload.justification,
            expected_version=payload.expected_version,
            acknowledged_flags=payload.acknowledged_flags,
        ),
        lambda result: select_fields(
            result,
            (
                "decision_id",
                "claim_id",
                "participant_id",
                "reviewer_id",
                "action",
                "outcome",
                "justification",
                "decided_at",
                "assessment_version",
                "acknowledged_flags",
                "finding_states",
                "human_decision",
                "finalised",
            ),
        ),
        201,
    )
