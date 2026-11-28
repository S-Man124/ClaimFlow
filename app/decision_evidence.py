"""Financial resolution and evidence safeguards for final approval.

All database reads execute within the caller's transaction.

These functions never approve claims or modify workflow records.
"""

from app.decision_validation import (
    DecisionConflictError,
    read_required_record,
)

from app.reviewer_service import (
    valid_record_id,
    replacement_rules_pass,
    validate_review_input,
)

from app.evidence_binary import (
    EvidenceIntegrityError,
    MAX_CHUNKS,
    reconstruct_document,
)

from app.baseline_integrity import (
    record_fingerprint,
    BaselineIntegrityError,
)

from app.security.identity import validate_identifier


# ============================================================
# 1. VERIFY STORED RECORD IDENTITIES
# ============================================================

def require_matching_fields(record, expected, description):
    """Reject missing or mismatched record fields."""

    for field, value in expected.items():

        if (
            field not in record
            or type(record[field]) is not type(value)
            or record[field] != value
        ):

            raise DecisionConflictError(
                f"{description} identity or metadata mismatch"
            )


# ============================================================
# 2. VERIFY RETAINED REPLACEMENT PDF
# ============================================================

def verify_retained_pdf(
    transaction,
    evidence_ref,
    evidence,
):
    """Verify retained evidence for a final claim decision."""

    from app.retained_evidence import (
        verify_retained_document,
    )

    try:

        verify_retained_document(
            transaction,
            evidence_ref,
            evidence,
        )

    except EvidenceIntegrityError:

        raise DecisionConflictError(
            "Replacement document integrity verification failed"
        ) from None


# ============================================================
# 3. VERIFY HUMAN FINANCIAL RESOLUTION
# ============================================================

from app.review_context import validate_review_version


def verify_resolved_finding(
    transaction,
    db,
    *,
    finding,
    claim_id,
    participant_id,
):
    """Verify the complete resolution chain for one finding."""

    # Conservative MVP policy:
    # No approval with open, submitted or waived findings.

    if finding.get("state") != "resolved":

        raise DecisionConflictError(
            "All financial findings must be resolved before approval"
        )

    correction_id = finding.get("correction_id")

    review_id = finding.get("latest_review_id")

    if not (
        valid_record_id(correction_id)
        and valid_record_id(review_id)
    ):

        raise DecisionConflictError(
            "Invalid financial resolution references"
        )

    common_fields = {
        "claim_id": claim_id,
        "participant_id": participant_id,
        "line_id": finding["line_id"],
    }

    # --------------------------------------------------------
    # Verify the active participant correction.
    # --------------------------------------------------------

    correction = read_required_record(
        transaction,
        db.collection("corrections").document(correction_id),
        description="Resolved correction",
    )

    require_matching_fields(
        correction,
        {
            **common_fields,
            "correction_id": correction_id,
            "rule_id": finding["rule_id"],
            "state": "correction_submitted",
        },
        "Correction",
    )

    if not replacement_rules_pass(correction):

        raise DecisionConflictError(
            "Replacement financial recheck is incomplete"
        )

    recheck = correction["recheck"]

    # Security and human review indicators must be explicit.

    for field in (
        "needs_human_review",
        "security_detected",
    ):

        if type(recheck.get(field)) is not bool:

            raise DecisionConflictError(
                "Invalid replacement review indicators"
            )

    # --------------------------------------------------------
    # Verify the human assessment of the active correction.
    # --------------------------------------------------------

    review = read_required_record(
        transaction,
        db.collection("finding_reviews").document(review_id),
        description="Human resolution assessment",
    )

    require_matching_fields(
        review,
        {
            **common_fields,
            "review_id": review_id,
            "correction_id": correction_id,
            "rule_id": finding["rule_id"],
            "action": "resolve",
            "previous_state": "correction_submitted",
            "new_state": "resolved",
            "original_needs_human_review": (
                finding["needs_human_review"]
            ),
            "replacement_recheck": recheck,
        },
        "Human assessment",
    )

    try:

        validate_identifier(
            review.get("reviewer_id"),
            "reviewer_id",
        )

        validate_review_input(
            "resolve",
            review.get("justification"),
        )

    except (ValueError, TypeError):

        raise DecisionConflictError(
            "Invalid human assessment attribution"
        ) from None

    if (
        not isinstance(review.get("reviewed_at"), str)
        or not review["reviewed_at"]
        or finding.get("updated_at") != review["reviewed_at"]
    ):

        raise DecisionConflictError(
            "Human assessment version mismatch"
        )

    # --------------------------------------------------------
    # Verify the replacement evidence metadata and binary PDF.
    # --------------------------------------------------------

    evidence_id = correction["evidence_id"]

    evidence_ref = db.collection(
        "replacement_evidence"
    ).document(evidence_id)

    evidence = read_required_record(
        transaction,
        evidence_ref,
        description="Replacement evidence",
    )

    require_matching_fields(
        evidence,
        {
            **common_fields,
            "evidence_id": evidence_id,
            "correction_id": correction_id,
            "document_sha256": correction.get(
                "document_sha256"
            ),
            "document_file": correction.get(
                "document_file"
            ),
            "recheck": recheck,
        },
        "Replacement evidence",
    )

    # Require the human assessment to reference the exact
    # replacement evidence currently retained by ClaimFlow.

    require_matching_fields(
        review,
        {
            "reviewed_evidence_id": evidence_id,
            "reviewed_document_sha256": evidence[
                "document_sha256"
            ],
        },
        "Reviewed evidence",
    )

    # Legacy or incomplete human assessments must not
    # silently bypass the versioned review requirement.

    try:

        assessment_version = validate_review_version(
            review.get("assessment_version")
        )

    except ValueError:

        raise DecisionConflictError(
            "Invalid human review assessment version"
        ) from None

    verify_retained_pdf(
        transaction,
        evidence_ref,
        evidence,
    )

    # --------------------------------------------------------
    # Return a verified resolution summary.
    # Fingerprints bind the final decision to these records.
    # --------------------------------------------------------

    try:

        # ====================================================
        # VERIFY ORIGINAL HUMAN REVIEW METADATA BINDINGS
        # ====================================================
        #
        # Recalculate fingerprints from the current records.
        #
        # These must match the complete records assessed
        # during the original authenticated human resolution.
        #
        # A matching PDF hash alone is insufficient because
        # metadata can change without changing the PDF bytes.

        correction_sha256 = record_fingerprint(correction)

        evidence_metadata_sha256 = record_fingerprint(
            evidence
        )

        # Missing, malformed or modified fingerprint bindings
        # must prevent final approval.

        require_matching_fields(
            review,
            {
                "reviewed_correction_sha256": (
                    correction_sha256
                ),
                "reviewed_evidence_metadata_sha256": (
                    evidence_metadata_sha256
                ),
            },
            "Reviewed metadata integrity",
        )

        return {
            "line_id": finding["line_id"],
            "rule_id": finding["rule_id"],
            "correction_id": correction_id,
            "review_id": review_id,
            "evidence_id": evidence_id,
            "reviewer_id": review["reviewer_id"],
            "assessment_version": assessment_version,
            "reviewed_evidence_id": review[
                "reviewed_evidence_id"
            ],
            "reviewed_document_sha256": review[
                "reviewed_document_sha256"
            ],
            "document_sha256": evidence["document_sha256"],
            # Preserve the verified human review bindings.
            "reviewed_correction_sha256": (
                correction_sha256
            ),
            "reviewed_evidence_metadata_sha256": (
                evidence_metadata_sha256
            ),

            # Preserve the current verified record fingerprint.
            "correction_sha256": correction_sha256,
            "review_sha256": record_fingerprint(review),
            "evidence_metadata_sha256": (
                evidence_metadata_sha256
            ),
            "needs_human_review": (
                finding["needs_human_review"]
                or recheck["needs_human_review"]
                or recheck["security_detected"]
            ),
            "security_detected": recheck["security_detected"],
        }

    except BaselineIntegrityError:

        raise DecisionConflictError(
            "Invalid resolution record fingerprint"
        ) from None


# ============================================================
# 4. VERIFY ALL FINANCIAL FINDINGS FOR APPROVAL
# ============================================================

def verify_approval_evidence(
    transaction,
    db,
    *,
    verified_baseline,
    claim_id,
    participant_id,
):
    """Require complete financial resolution before approval."""

    findings = verified_baseline["findings"]

    # Reject unresolved findings before expensive binary reads.

    if any(
        finding.get("state") != "resolved"
        for finding in findings.values()
    ):

        raise DecisionConflictError(
            "Claim contains unresolved or waived financial findings"
        )

    resolutions = {}

    for finding_id, finding in sorted(findings.items()):

        resolutions[finding_id] = verify_resolved_finding(
            transaction,
            db,
            finding=finding,
            claim_id=claim_id,
            participant_id=participant_id,
        )

    return resolutions
