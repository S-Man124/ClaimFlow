"""Atomic persistence of participant replacement receipt evidence."""

from io import BytesIO
from uuid import uuid4

from google.cloud import firestore

from app.storage import get_db

from app.security.identity import AuthenticatedIdentity

from app.security.claim_ownership import ClaimOwnership

from app.security.permissions import Action

from app.security.authorisation import can_access_claim

from app.security.workflow_audit import create_workflow_audit_event

from app.correction_context import load_correction_context

from app.correction_service import (
    SUPPORTED_RULES,
    MAX_CORRECTION_LENGTH,
    CorrectionNotFoundError,
    _submit_correction_body,
)

from app.replacement_receipt import process_replacement_receipt

from app.evidence_binary import prepare_document_chunks

from app.receipt_extraction import MAX_PDF_SIZE_BYTES


# ============================================================
# 1. ATOMIC EVIDENCE TRANSACTION
# ============================================================

def _persist_evidence_body(
    transaction,
    finding_ref,
    correction_ref,
    audit_ref,
    decision_ref,
    evidence_ref,
    line_finding_refs,
    correction,
    audit_event,
    evidence_record,
    chunks,
):
    """Commit all correction evidence in one transaction."""

    # Read existing findings before performing any writes.
    # Preserve original human-review requirements across
    # all financial findings associated with this line.

    original_review = False

    for reference in line_finding_refs:

        snapshot = reference.get(
            transaction=transaction
        )

        if snapshot.exists:

            finding = snapshot.to_dict()

            if (
                finding.get("claim_id")
                != correction["claim_id"]
                or finding.get("line_id")
                != correction["line_id"]
            ):

                raise CorrectionNotFoundError(
                    "Finding identity mismatch"
                )

            original_review = (
                original_review
                or bool(finding.get("needs_human_review"))
            )

    # Copy nested structures because Firestore may retry
    # the transaction following a concurrent modification.

    from copy import deepcopy

    correction = deepcopy(correction)

    evidence_record = deepcopy(evidence_record)

    if original_review:

        evidence_record["needs_human_review"] = True

        recheck = evidence_record["recheck"]

        recheck["needs_human_review"] = True

        reasons = recheck["review_reasons"]

        if "original_human_review_required" not in reasons:

            reasons.append(
                "original_human_review_required"
            )

    correction["needs_human_review"] = (
        evidence_record["needs_human_review"]
    )

    correction["recheck"] = evidence_record["recheck"]

    # Reuse existing correction safeguards:
    # - Finding identity validation
    # - Open-state requirement
    # - Finalised claim protection
    # - Create-only correction and audit records

    result = _submit_correction_body(
        transaction,
        finding_ref,
        correction_ref,
        audit_ref,
        decision_ref,
        correction,
        audit_event,
    )

    # Evidence metadata and binary chunks are stored
    # separately from ordinary claim packet records.

    transaction.create(
        evidence_ref,
        evidence_record,
    )

    for chunk in chunks:

        chunk_ref = (
            evidence_ref.collection("chunks")
            .document(f"{chunk['index']:04d}")
        )

        transaction.create(
            chunk_ref,
            chunk,
        )

    return result


_persist_evidence_transaction = firestore.transactional(
    _persist_evidence_body
)


# ============================================================
# 2. AUTHENTICATED CORRECTION SUBMISSION
# ============================================================

def submit_evidence_correction(
    identity: AuthenticatedIdentity,
    *,
    ownership: ClaimOwnership,
    workbook_path,
    line_id: str,
    rule_id: str,
    explanation: str,
    filename: str,
    document_bytes: bytes,
) -> dict:
    """Process and retain a participant's replacement PDF.

    Ownership and identity must originate from trusted
    server-side authentication and authorisation.

    This service never approves claims or resolves findings.
    """

    # --------------------------------------------------------
    # Validate identity, permissions and correction parameters.
    # --------------------------------------------------------

    if (
        not isinstance(identity, AuthenticatedIdentity)
        or not isinstance(ownership, ClaimOwnership)
    ):

        raise PermissionError("Access denied")

    for action in (Action.CORRECT, Action.UPLOAD):

        if not can_access_claim(
            identity,
            action,
            owner_participant_id=ownership.participant_id,
        ):

            raise PermissionError("Access denied")

    if not ownership.contains_line(line_id):

        raise CorrectionNotFoundError(
            "Claim line not found"
        )

    if (
        not isinstance(rule_id, str)
        or rule_id not in SUPPORTED_RULES
    ):

        raise ValueError("Unsupported correction rule")

    if not isinstance(explanation, str):

        raise ValueError("Invalid correction explanation")

    explanation = explanation.strip()

    if not 1 <= len(explanation) <= MAX_CORRECTION_LENGTH:

        raise ValueError("Invalid correction explanation")

    if (
        type(document_bytes) is not bytes
        or not 1 <= len(document_bytes) <= MAX_PDF_SIZE_BYTES
    ):

        raise ValueError("Invalid replacement document")

    # --------------------------------------------------------
    # Load trusted financial context and process the exact PDF.
    # --------------------------------------------------------

    context = load_correction_context(
        workbook_path,
        ownership=ownership,
        line_id=line_id,
    )

    processed = process_replacement_receipt(
        filename=filename,
        file_stream=BytesIO(document_bytes),
        claimed_amount=context.claimed_amount,
        claim_currency=context.claim_currency,
        programme_start=context.programme_start,
        programme_end=context.programme_end,
    )

    chunks = prepare_document_chunks(
        document_bytes,
        expected_sha256=processed["document_sha256"],
        expected_size=processed["document_size_bytes"],
    )

    # --------------------------------------------------------
    # Prepare immutable identifiers and authenticated audit.
    # --------------------------------------------------------

    correction_id = str(uuid4())

    evidence_id = str(uuid4())

    audit_event = create_workflow_audit_event(
        identity,
        claim_id=context.claim_id,
        event_type="CORRECTION_SUBMITTED",
        details={
            "correction_id": correction_id,
            "evidence_id": evidence_id,
            "line_id": line_id,
            "rule_id": rule_id,
            "previous_state": "open",
            "new_state": "correction_submitted",
            "document_sha256": processed["document_sha256"],
            "security_detected": processed["recheck"][
                "security_detected"
            ],
        },
    )

    correction = {
        "correction_id": correction_id,
        "evidence_id": evidence_id,
        "claim_id": context.claim_id,
        "line_id": line_id,
        "rule_id": rule_id,
        "participant_id": identity.participant_id,
        "actor_id": identity.actor_id,
        "explanation": explanation,
        "submitted_at": audit_event["timestamp"],
        "state": "correction_submitted",
        "document_file": processed["document_file"],
        "document_sha256": processed["document_sha256"],
        "requires_reviewer_decision": True,
    }

    evidence_record = {
        **processed,
        "evidence_id": evidence_id,
        "correction_id": correction_id,
        "claim_id": context.claim_id,
        "line_id": line_id,
        "participant_id": context.participant_id,
        "chunk_count": len(chunks),
        "submitted_at": audit_event["timestamp"],
    }

    # --------------------------------------------------------
    # Commit the correction, evidence and audit atomically.
    # --------------------------------------------------------

    db = get_db()

    findings = db.collection("findings")

    finding_ref = findings.document(
        f"{line_id}-{rule_id}"
    )

    line_finding_refs = [
        findings.document(f"{line_id}-{rule}")
        for rule in sorted(SUPPORTED_RULES)
    ]

    return _persist_evidence_transaction(
        db.transaction(),
        finding_ref,
        db.collection("corrections").document(correction_id),
        db.collection("audit_events").document(
            audit_event["event_id"]
        ),
        db.collection("claim_workflows").document(
            context.claim_id
        ),
        db.collection("replacement_evidence").document(
            evidence_id
        ),
        line_finding_refs,
        correction,
        audit_event,
        evidence_record,
        chunks,
    )
