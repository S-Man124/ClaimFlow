"""Regression tests for post-resolution metadata integrity.

A valid human resolution must remain bound to the exact
correction and replacement evidence metadata originally
examined by the authenticated reviewer.
"""

from copy import deepcopy
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app import decision_evidence
from app.baseline_integrity import record_fingerprint
from app.decision_validation import DecisionConflictError


# ============================================================
# 1. CONSTRUCT A VALID SYNTHETIC HUMAN RESOLUTION
# ============================================================

@pytest.fixture
def resolved_context(monkeypatch):

    correction_id = str(uuid4())
    evidence_id = str(uuid4())
    review_id = str(uuid4())

    reviewed_at = "2026-11-28T09:00:00+00:00"

    common = {
        "claim_id": "C05",
        "participant_id": "P-1005",
        "line_id": "C05-L1",
    }

    # All replacement financial rules must pass.
    recheck = {
        "rule_results": {
            "R1": "pass",
            "R2": "pass",
            "R3": "pass",
        },
        "all_rules_passed": True,
        "requires_reviewer_decision": True,
        "advisory_only": True,
        "needs_human_review": False,
        "security_detected": False,
    }

    finding = {
        **common,
        "rule_id": "R2",
        "state": "resolved",
        "correction_id": correction_id,
        "latest_review_id": review_id,
        "needs_human_review": False,
        "updated_at": reviewed_at,
    }

    correction = {
        **common,
        "correction_id": correction_id,
        "evidence_id": evidence_id,
        "rule_id": "R2",
        "state": "correction_submitted",
        "explanation": "Corrected receipt submitted",
        "document_file": "synthetic_receipt.pdf",
        "document_sha256": "a" * 64,
        "recheck": deepcopy(recheck),
    }

    evidence = {
        **common,
        "evidence_id": evidence_id,
        "correction_id": correction_id,
        "document_file": correction["document_file"],
        "document_sha256": correction["document_sha256"],
        "document_size_bytes": 1500,
        "recheck": deepcopy(recheck),
    }

    review = {
        **common,
        "review_id": review_id,
        "correction_id": correction_id,
        "rule_id": "R2",
        "action": "resolve",
        "previous_state": "correction_submitted",
        "new_state": "resolved",
        "original_needs_human_review": False,
        "replacement_recheck": deepcopy(recheck),
        "reviewer_id": "test-reviewer",
        "reviewed_at": reviewed_at,
        "justification": "Replacement evidence verified",
        "assessment_version": "b" * 64,
        "reviewed_evidence_id": evidence_id,
        "reviewed_document_sha256": (
            evidence["document_sha256"]
        ),

        # Calculate actual fingerprints from the
        # synthetic records, rather than inventing hashes.
        "reviewed_correction_sha256": (
            record_fingerprint(correction)
        ),
        "reviewed_evidence_metadata_sha256": (
            record_fingerprint(evidence)
        ),
    }

    records = {
        "Resolved correction": correction,
        "Human resolution assessment": review,
        "Replacement evidence": evidence,
    }

    def read_record(
        transaction,
        reference,
        *,
        description,
    ):
        return deepcopy(records[description])

    monkeypatch.setattr(
        decision_evidence,
        "read_required_record",
        read_record,
    )

    # Isolate metadata verification from binary PDF
    # reconstruction. Real PDF verification is covered
    # separately by live Firestore acceptance tests.
    pdf_verifier = MagicMock()

    monkeypatch.setattr(
        decision_evidence,
        "verify_retained_pdf",
        pdf_verifier,
    )

    return {
        "finding": finding,
        "correction": correction,
        "evidence": evidence,
        "review": review,
        "transaction": MagicMock(),
        "db": MagicMock(),
        "pdf_verifier": pdf_verifier,
    }


# ============================================================
# 2. EXECUTE THE ACTUAL APPROVAL EVIDENCE VERIFIER
# ============================================================

def verify(context):

    return decision_evidence.verify_resolved_finding(
        context["transaction"],
        context["db"],
        finding=context["finding"],
        claim_id="C05",
        participant_id="P-1005",
    )


def assert_no_writes(context):

    transaction = context["transaction"]

    for operation in (
        "create",
        "set",
        "update",
        "delete",
        "commit",
    ):
        getattr(
            transaction,
            operation,
        ).assert_not_called()


# ============================================================
# 3. VERIFY THE VALID RESOLUTION CONTROL CASE
# ============================================================

def test_valid_metadata_bindings(resolved_context):

    ctx = resolved_context

    result = verify(ctx)

    assert result["reviewed_correction_sha256"] == (
        record_fingerprint(ctx["correction"])
    )

    assert result["reviewed_evidence_metadata_sha256"] == (
        record_fingerprint(ctx["evidence"])
    )

    assert result["correction_sha256"] == (
        result["reviewed_correction_sha256"]
    )

    assert result["evidence_metadata_sha256"] == (
        result["reviewed_evidence_metadata_sha256"]
    )

    ctx["pdf_verifier"].assert_called_once()

    assert_no_writes(ctx)


# ============================================================
# 4. REJECT METADATA CHANGES AFTER HUMAN RESOLUTION
# ============================================================

@pytest.mark.parametrize(
    "record, field, value",
    [
        (
            "correction",
            "explanation",
            "Modified after human resolution",
        ),
        (
            "correction",
            "synthetic_metadata_revision",
            2,
        ),
        (
            "evidence",
            "document_size_bytes",
            1600,
        ),
        (
            "evidence",
            "synthetic_metadata_revision",
            2,
        ),
    ],
)
def test_post_resolution_metadata_mutation(
    resolved_context,
    record,
    field,
    value,
):

    ctx = resolved_context

    # Confirm that the original resolution is valid.
    verify(ctx)

    original = deepcopy(ctx[record])

    original_pdf_hash = ctx["evidence"]["document_sha256"]

    # Modify metadata without changing the PDF hash.
    ctx[record][field] = value

    assert ctx["evidence"]["document_sha256"] == (
        original_pdf_hash
    )

    with pytest.raises(
        DecisionConflictError,
        match="Reviewed metadata integrity",
    ):
        verify(ctx)

    assert_no_writes(ctx)

    # Restore the original synthetic record.
    ctx[record].clear()
    ctx[record].update(original)

    # Original verified metadata must remain acceptable.
    verify(ctx)


# ============================================================
# 5. REJECT MISSING OR MODIFIED HUMAN REVIEW BINDINGS
# ============================================================

@pytest.mark.parametrize(
    "field",
    [
        "reviewed_correction_sha256",
        "reviewed_evidence_metadata_sha256",
    ],
)
@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "modified",
        "null",
        "malformed",
    ],
)
def test_invalid_human_metadata_binding(
    resolved_context,
    field,
    mutation,
):

    ctx = resolved_context

    verify(ctx)

    if mutation == "missing":

        ctx["review"].pop(field)

    elif mutation == "modified":

        ctx["review"][field] = "f" * 64

    elif mutation == "null":

        ctx["review"][field] = None

    else:

        ctx["review"][field] = "invalid-fingerprint"

    with pytest.raises(
        DecisionConflictError,
        match="Reviewed metadata integrity",
    ):
        verify(ctx)

    assert_no_writes(ctx)
