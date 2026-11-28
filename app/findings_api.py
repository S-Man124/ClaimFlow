"""Role-aware Findings API backed by Firestore."""

import logging

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.correction_service import (
    submit_correction,
    CorrectionConflictError,
    CorrectionNotFoundError,
    MAX_CORRECTION_LENGTH,
)

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse

from app.baseline_service import persist_dataset_baselines
from app.config import DATA_FILE
from app.packet import build_packet, load_claims, render_html

from app.security.api_identity import require_api_identity

from app.security.access_control import (
    require_claim_access,
    require_dataset_access,
)

from app.security.authorisation import can_access_claim

from app.security.claim_ownership import (
    OwnershipConfigurationError,
    load_claim_ownership,
)

from app.security.identity import AuthenticatedIdentity
from app.security.permissions import Action

from app.storage import list_by_claim, list_findings


from uuid import UUID

from fastapi import Request, Response
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request as MultipartRequest
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.storage import get_db

from app.evidence_correction_service import (
    submit_evidence_correction,
)

from app.evidence_binary import (
    reconstruct_document,
    EvidenceIntegrityError,
    MAX_CHUNKS,
)

from app.receipt_extraction import MAX_PDF_SIZE_BYTES

from app.security.access_control import require_action_access


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")

PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class CorrectionRequest(BaseModel):
    """Untrusted participant correction request.

    Actor identity, participant ownership and workflow state
    must never be supplied by the client.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    line_id: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$",
    )

    rule_id: Literal["R1", "R2", "R3"]

    explanation: str = Field(
        min_length=1,
        max_length=MAX_CORRECTION_LENGTH,
    )


# ============================================================
# 1. LOAD FINDINGS — REVIEWER ONLY
# ============================================================


@router.post("/findings/load")
def load_findings(
    identity: AuthenticatedIdentity = Depends(require_api_identity),
):
    """Run and store the synthetic validation pipeline."""

    require_dataset_access(identity, Action.LOAD_FINDINGS)

    if not DATA_FILE.is_file():
        raise HTTPException(
            status_code=503,
            detail="Synthetic demo dataset is unavailable",
        )

    # Reject invalid ownership data before processing or writing.
    try:
        load_claim_ownership(DATA_FILE)

    except OwnershipConfigurationError:
        raise HTTPException(
            status_code=503,
            detail="Claim ownership service unavailable",
        ) from None

    try:
        results = persist_dataset_baselines(DATA_FILE)

        # Expose only explicitly permitted numerical summaries.
        # Never return raw audit records or internal storage metadata.
        public_summary = {}

        for field in (
            "findings",
            "security_observations",
            "audit_events",
        ):
            count = results.get(field)

            # Reject malformed storage responses.
            # bool is deliberately excluded despite being an int subclass.
            if type(count) is not int or count < 0:
                raise ValueError("Invalid storage summary")

            public_summary[field] = count

        # Preserve the existing numerical response contract while
        # explicitly communicating the audit visibility restriction.
        public_summary["audit_event_count"] = public_summary["audit_events"]
        public_summary["audit_visible"] = False

        return JSONResponse(
            content=jsonable_encoder(public_summary),
            headers=PRIVATE_HEADERS,
        )

    except Exception:
        logger.exception("ClaimFlow pipeline execution failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to process findings",
        ) from None


# ============================================================
# 2. VIEW FINDINGS — OWNERSHIP AND ROLE ENFORCED
# ============================================================


@router.get("/findings")
def get_findings(
    claim_id: str | None = None,
    identity: AuthenticatedIdentity = Depends(require_api_identity),
):
    """Return only findings permitted for the authenticated user."""

    ownership = None

    if claim_id is None:

        # Submitters cannot retrieve an unrestricted dataset.
        require_dataset_access(identity, Action.VIEW)

    else:

        # Empty, malformed, unknown and foreign claims are
        # rejected before accessing Firestore.
        ownership = require_claim_access(
            identity,
            Action.VIEW,
            workbook_path=DATA_FILE,
            claim_id=claim_id,
        )

    try:
        findings = list_findings(claim_id)

        # Defence in depth: validate returned records against
        # the authorised claim and its trusted expense lines.
        if ownership is not None:

            findings = [
                finding
                for finding in findings
                if (
                    finding.get("claim_id") == ownership.claim_id
                    and ownership.contains_line(
                        finding.get("line_id")
                    )
                )
            ]

        return JSONResponse(
            content=jsonable_encoder({"findings": findings}),
            headers=PRIVATE_HEADERS,
        )

    except Exception:
        logger.exception("ClaimFlow findings retrieval failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve findings",
        ) from None


# ============================================================
# 3. CLAIM PACKET — OWNERSHIP AND AUDIT VISIBILITY
# ============================================================


@router.get("/claims/{claim_id}/packet")
def claim_packet(
    claim_id: str,
    fmt: str = Query("html", pattern="^(html|json)$"),
    identity: AuthenticatedIdentity = Depends(require_api_identity),
):
    """Build an authorised claim packet."""

    ownership = require_claim_access(
        identity,
        Action.VIEW,
        workbook_path=DATA_FILE,
        claim_id=claim_id,
    )

    # Raw audit records are available only to administrators.
    audit_visible = can_access_claim(
        identity,
        Action.VIEW_AUDIT,
        owner_participant_id=ownership.participant_id,
    )

    try:
        claims = load_claims(DATA_FILE)

        # Verify that the packet data agrees with the trusted
        # ownership registry before reading stored records.
        claim = claims.get(claim_id)

        if (
            claim is None
            or claim.get("participant_id")
            != ownership.participant_id
            or frozenset(
                line["line_id"]
                for line in claim["lines"]
            ) != ownership.line_ids
            or len(claim["lines"]) != len(ownership.line_ids)
        ):
            raise HTTPException(
                status_code=503,
                detail="Claim data unavailable",
            )

    except HTTPException:
        raise

    except Exception:
        logger.exception("ClaimFlow dataset loading failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to load claim data",
        ) from None

    try:

        # Prevent records associated with other claims from
        # appearing in the authorised packet.
        def scoped_records(collection):
            return [
                record
                for record in list_by_claim(
                    collection,
                    claim_id,
                )
                if record.get("claim_id") == claim_id
            ]

        findings = [
            finding
            for finding in list_findings(claim_id)
            if (
                finding.get("claim_id") == claim_id
                and ownership.contains_line(
                    finding.get("line_id")
                )
            )
        ]

        security = [
            observation
            for observation in scoped_records(
                "security_observations"
            )
            if ownership.contains_line(
                observation.get("line_id")
            )
        ]

        # Do not query the audit collection for unauthorised
        # identities. Hiding records after retrieval is not enough.
        audit = (
            scoped_records("audit_events")
            if audit_visible
            else []
        )

        packet = build_packet(
            claim_id,
            {claim_id: claim},
            findings,
            security,
            audit,
            scoped_records("corrections"),
            scoped_records("decisions"),
        )

        # Apply consistent workflow readiness before
        # producing either JSON or printable HTML.
        from app.packet_readiness import apply_packet_readiness

        packet = apply_packet_readiness(
            packet,
            ownership,
        )

        packet["audit_visible"] = audit_visible

        if not audit_visible:
            packet.pop("audit_events", None)

        if fmt == "json":
            return JSONResponse(
                content=jsonable_encoder(packet),
                headers=PRIVATE_HEADERS,
            )

        return HTMLResponse(
            render_html(packet),
            headers={
                **PRIVATE_HEADERS,
                "Content-Security-Policy":
                    "default-src 'none'; style-src 'unsafe-inline'",
            },
        )

    except HTTPException:
        raise

    except Exception:
        logger.exception("ClaimFlow packet generation failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to generate reviewer packet",
        ) from None

# ============================================================
# 4. PARTICIPANT CORRECTIONS — OWN CLAIM ONLY
# ============================================================


@router.post(
    "/claims/{claim_id}/corrections",
    status_code=201,
)
def create_participant_correction(
    claim_id: str,
    payload: CorrectionRequest,
    identity: AuthenticatedIdentity = Depends(require_api_identity),
):
    """Submit a correction without modifying original evidence."""

    # Authenticate and authorise before any database operation.
    # Ownership comes from trusted server-side workbook data.

    ownership = require_claim_access(
        identity,
        Action.CORRECT,
        workbook_path=DATA_FILE,
        claim_id=claim_id,
        line_id=payload.line_id,
    )

    try:

        correction = submit_correction(
            identity,
            ownership=ownership,
            line_id=payload.line_id,
            rule_id=payload.rule_id,
            explanation=payload.explanation,
        )

        # Explicit response allowlist.
        # Never expose raw audit records or internal metadata.

        public_result = {
            field: correction[field]
            for field in (
                "correction_id",
                "claim_id",
                "line_id",
                "rule_id",
                "state",
            )
        }

        return JSONResponse(
            status_code=201,
            content=jsonable_encoder(public_result),
            headers=PRIVATE_HEADERS,
        )

    except CorrectionNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Finding not found",
            headers=PRIVATE_HEADERS,
        ) from None

    except CorrectionConflictError:

        raise HTTPException(
            status_code=409,
            detail="Correction cannot be submitted in the current state",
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
            detail="Invalid correction data",
            headers=PRIVATE_HEADERS,
        ) from None

    except Exception:

        # Do not include participant explanations or credentials
        # in application logs or public error responses.

        logger.error("ClaimFlow correction persistence failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to submit correction",
            headers=PRIVATE_HEADERS,
        ) from None


# ============================================================
# 5. AUTHENTICATED REPLACEMENT EVIDENCE
# ============================================================

# Allow limited multipart overhead in addition to the PDF.
MAX_EVIDENCE_REQUEST_BYTES = MAX_PDF_SIZE_BYTES + 64 * 1024


def evidence_error(status_code, detail):
    """Return a private error without exposing internal data."""

    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers=PRIVATE_HEADERS,
    )


def valid_evidence_identifier(value):
    """Accept only canonical UUID4 evidence identifiers."""

    if not isinstance(value, str):
        return False

    try:
        identifier = UUID(value)

        return (
            identifier.version == 4
            and str(identifier) == value
        )

    except (ValueError, TypeError):
        return False


async def bounded_multipart_request(request):
    """Read a bounded request before multipart parsing."""

    content_type = request.headers.get("content-type", "")

    if content_type.split(";")[0].strip().lower() != (
        "multipart/form-data"
    ):
        raise evidence_error(
            415,
            "Multipart form data required",
        )

    body = bytearray()

    # Enforce the actual received size rather than trusting
    # the client-supplied Content-Length header.

    async for chunk in request.stream():

        if len(body) + len(chunk) > MAX_EVIDENCE_REQUEST_BYTES:

            raise evidence_error(
                413,
                "Replacement upload exceeds size limit",
            )

        body.extend(chunk)

    payload = bytes(body)

    delivered = False

    async def receive():

        nonlocal delivered

        if delivered:
            return {
                "type": "http.request",
                "body": b"",
                "more_body": False,
            }

        delivered = True

        return {
            "type": "http.request",
            "body": payload,
            "more_body": False,
        }

    return MultipartRequest(
        request.scope,
        receive=receive,
    )


@router.post(
    "/claims/{claim_id}/corrections/evidence",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": [
                            "line_id",
                            "rule_id",
                            "explanation",
                            "file",
                        ],
                        "additionalProperties": False,
                        "properties": {
                            "line_id": {"type": "string"},
                            "rule_id": {
                                "type": "string",
                                "enum": ["R1", "R2", "R3"],
                            },
                            "explanation": {
                                "type": "string",
                                "maxLength": MAX_CORRECTION_LENGTH,
                            },
                            "file": {
                                "type": "string",
                                "format": "binary",
                            },
                        },
                    },
                },
            },
        },
    },
)
async def upload_replacement_evidence(
    claim_id: str,
    request: Request,
    identity: AuthenticatedIdentity = Depends(
        require_api_identity
    ),
):
    """Submit a replacement receipt for an owned claim."""

    try:

        # Authenticate and authorise before consuming the body.

        require_action_access(identity, Action.UPLOAD)

        ownership = await run_in_threadpool(
            require_claim_access,
            identity,
            Action.CORRECT,
            workbook_path=DATA_FILE,
            claim_id=claim_id,
        )

        multipart = await bounded_multipart_request(request)

        # Reject duplicate fields and unexpected parameters.
        # The context manager closes all temporary upload files.

        async with multipart.form(
            max_files=1,
            max_fields=3,
            max_part_size=8192,
        ) as form:

            items = list(form.multi_items())

            expected_fields = {
                "line_id",
                "rule_id",
                "explanation",
                "file",
            }

            if (
                len(items) != 4
                or {key for key, _ in items}
                != expected_fields
            ):

                raise evidence_error(
                    422,
                    "Invalid replacement upload fields",
                )

            payload = CorrectionRequest.model_validate({
                "line_id": form["line_id"],
                "rule_id": form["rule_id"],
                "explanation": form["explanation"],
            })

            if not ownership.contains_line(payload.line_id):

                raise evidence_error(
                    404,
                    "Claim not found",
                )

            file = form["file"]

            if not isinstance(file, UploadFile):

                raise evidence_error(
                    422,
                    "Replacement PDF required",
                )

            # Read at most the permitted document size plus
            # one byte, allowing reliable oversize detection.

            document_bytes = await file.read(
                MAX_PDF_SIZE_BYTES + 1
            )

            if len(document_bytes) > MAX_PDF_SIZE_BYTES:

                raise evidence_error(
                    413,
                    "PDF exceeds the 5 MB size limit",
                )

            if not document_bytes:

                raise evidence_error(
                    422,
                    "Replacement PDF required",
                )

            # Run blocking PDF and Firestore operations
            # outside the asynchronous event loop.

            correction = await run_in_threadpool(
                submit_evidence_correction,
                identity,
                ownership=ownership,
                workbook_path=DATA_FILE,
                line_id=payload.line_id,
                rule_id=payload.rule_id,
                explanation=payload.explanation,
                filename=file.filename,
                document_bytes=document_bytes,
            )

        # Return only explicitly approved response fields.
        # Do not return raw evidence, credentials or audit data.

        public_result = {
            field: correction[field]
            for field in (
                "correction_id",
                "evidence_id",
                "claim_id",
                "line_id",
                "rule_id",
                "state",
                "needs_human_review",
                "requires_reviewer_decision",
            )
        }

        public_result["rule_results"] = {
            rule: correction["recheck"]["rule_results"][rule]
            for rule in ("R1", "R2", "R3")
        }

        public_result["security_detected"] = (
            correction["recheck"]["security_detected"]
        )

        return JSONResponse(
            status_code=201,
            content=jsonable_encoder(public_result),
            headers=PRIVATE_HEADERS,
        )

    except HTTPException as exc:

        # Preserve explicitly controlled application errors.
        raise evidence_error(
            exc.status_code,
            exc.detail,
        ) from None

    except StarletteHTTPException as exc:

        # Starlette's multipart parser raises its base HTTP
        # exception when field, file or parsing limits fail.
        # Return a controlled client error without exposing
        # parser internals or user-supplied document data.
        if exc.status_code == 400:
            raise evidence_error(
                400,
                "Invalid multipart upload",
            ) from None

        # Unexpected framework errors remain server errors.
        logger.error(
            "ClaimFlow multipart processing failed"
        )

        raise evidence_error(
            500,
            "Unable to process replacement upload",
        ) from None

    except CorrectionNotFoundError:

        raise evidence_error(
            404,
            "Finding not found",
        ) from None

    except CorrectionConflictError:

        raise evidence_error(
            409,
            "Correction cannot be submitted in the current state",
        ) from None

    except PermissionError:

        raise evidence_error(
            403,
            "Access denied",
        ) from None

    except (ValidationError, ValueError):

        raise evidence_error(
            422,
            "Invalid replacement correction data",
        ) from None

    except Exception:

        logger.error("ClaimFlow replacement upload failed")

        raise evidence_error(
            500,
            "Unable to submit replacement evidence",
        ) from None


# ============================================================
# 6. AUTHORISED BINARY EVIDENCE RETRIEVAL
# ============================================================

@router.get(
    "/claims/{claim_id}/evidence/{evidence_id}",
    responses={
        200: {
            "content": {
                "application/pdf": {
                    "schema": {
                        "type": "string",
                        "format": "binary",
                    },
                },
            },
            "description": "Verified replacement receipt",
        },
    },
    response_class=Response,
)
def download_replacement_evidence(
    claim_id: str,
    evidence_id: str,
    identity: AuthenticatedIdentity = Depends(
        require_api_identity
    ),
):
    """Retrieve verified evidence for an authorised claim."""

    try:

        ownership = require_claim_access(
            identity,
            Action.VIEW,
            workbook_path=DATA_FILE,
            claim_id=claim_id,
        )

        if not valid_evidence_identifier(evidence_id):

            raise evidence_error(
                404,
                "Evidence not found",
            )

        db = get_db()

        reference = (
            db.collection("replacement_evidence")
            .document(evidence_id)
        )

        snapshot = reference.get()

        if not snapshot.exists:

            raise evidence_error(
                404,
                "Evidence not found",
            )

        evidence = snapshot.to_dict()

        # Verify ownership before retrieving binary chunks.

        if (
            evidence.get("evidence_id") != evidence_id
            or evidence.get("claim_id") != claim_id
            or evidence.get("participant_id")
            != ownership.participant_id
            or not ownership.contains_line(
                evidence.get("line_id")
            )
        ):

            raise evidence_error(
                404,
                "Evidence not found",
            )

        correction_id = evidence.get("correction_id")

        if not valid_evidence_identifier(correction_id):

            raise EvidenceIntegrityError(
                "Invalid correction identifier"
            )

        correction_snapshot = (
            db.collection("corrections")
            .document(correction_id)
            .get()
        )

        if not correction_snapshot.exists:

            raise EvidenceIntegrityError(
                "Associated correction missing"
            )

        correction = correction_snapshot.to_dict()

        # Verify the evidence against its independently
        # persisted correction record.

        for field in (
            "correction_id",
            "evidence_id",
            "claim_id",
            "line_id",
            "participant_id",
            "document_sha256",
            "document_file",
        ):

            if (
                field not in correction
                or field not in evidence
                or correction[field] != evidence[field]
            ):

                raise EvidenceIntegrityError(
                    "Evidence association mismatch"
                )

        expected_size = evidence.get("document_size_bytes")

        expected_count = evidence.get("chunk_count")

        if (
            type(expected_size) is not int
            or not 1 <= expected_size <= MAX_PDF_SIZE_BYTES
            or type(expected_count) is not int
            or not 1 <= expected_count <= MAX_CHUNKS
        ):

            raise EvidenceIntegrityError(
                "Invalid evidence metadata"
            )

        # Bound the number of documents retrieved, including
        # one extra record to detect unexpected chunks.

        chunks = [
            item.to_dict()
            for item in reference.collection("chunks")
            .limit(MAX_CHUNKS + 1)
            .stream()
        ]

        document = reconstruct_document(
            chunks,
            expected_sha256=evidence["document_sha256"],
            expected_size=expected_size,
            expected_chunk_count=expected_count,
        )

        if not document.startswith(b"%PDF-"):

            raise EvidenceIntegrityError(
                "Invalid retained PDF signature"
            )

        # Use a server-generated filename. Never interpolate
        # an untrusted original filename into HTTP headers.

        return Response(
            content=document,
            media_type="application/pdf",
            headers={
                **PRIVATE_HEADERS,
                "Content-Disposition": (
                    f'attachment; filename="receipt-{evidence_id}.pdf"'
                ),
                "Content-Security-Policy": "default-src 'none'",
            },
        )

    except HTTPException as exc:

        raise evidence_error(
            exc.status_code,
            exc.detail,
        ) from None

    except EvidenceIntegrityError:

        logger.error("ClaimFlow evidence integrity check failed")

        raise evidence_error(
            500,
            "Evidence integrity verification failed",
        ) from None

    except Exception:

        logger.error("ClaimFlow evidence retrieval failed")

        raise evidence_error(
            500,
            "Unable to retrieve replacement evidence",
        ) from None


# ============================================================
# HUMAN REVIEW AND FINAL DECISION WORKFLOW
# ============================================================

from app.workflow_api import router as workflow_router

router.include_router(workflow_router)
