"""Regression tests for transactional replacement evidence."""

from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from app.correction_service import (
    CorrectionConflictError,
    CorrectionNotFoundError,
)

from app.evidence_correction_service import (
    _persist_evidence_body,
)


# ============================================================
# 1. SYNTHETIC TRANSACTION FIXTURE
# ============================================================

@pytest.fixture
def scenario():

    transaction = MagicMock()

    finding_ref = MagicMock()

    correction_ref = MagicMock()

    audit_ref = MagicMock()

    decision_ref = MagicMock()

    evidence_ref = MagicMock()

    finding_ref.get.return_value.exists = True

    finding_ref.get.return_value.to_dict.return_value = {
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "state": "open",
        "needs_human_review": False,
    }

    decision_ref.get.return_value.exists = False

    correction = {
        "correction_id": "synthetic-correction",
        "evidence_id": "synthetic-evidence",
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "state": "correction_submitted",
        "submitted_at": "2026-11-28T00:00:00Z",
    }

    audit_event = {
        "event_id": "synthetic-audit",
        "event_type": "CORRECTION_SUBMITTED",
    }

    evidence_record = {
        "needs_human_review": False,
        "recheck": {
            "rule_results": {
                "R1": "pass",
                "R2": "pass",
                "R3": "pass",
            },
            "needs_human_review": False,
            "review_reasons": [],
            "requires_reviewer_decision": True,
        },
    }

    chunks = [
        {
            "index": 0,
            "size_bytes": 3,
            "data": b"abc",
        },
    ]

    return {
        "transaction": transaction,
        "finding_ref": finding_ref,
        "correction_ref": correction_ref,
        "audit_ref": audit_ref,
        "decision_ref": decision_ref,
        "evidence_ref": evidence_ref,
        "line_finding_refs": [finding_ref],
        "correction": correction,
        "audit_event": audit_event,
        "evidence_record": evidence_record,
        "chunks": chunks,
    }


# ============================================================
# 2. SUCCESSFUL TRANSACTION WRITE PLAN
# ============================================================

def test_atomic_write_plan(scenario):

    result = _persist_evidence_body(**scenario)

    transaction = scenario["transaction"]

    assert result["state"] == "correction_submitted"

    assert result["needs_human_review"] is False

    assert result["recheck"]["requires_reviewer_decision"]

    # Correction, audit, evidence metadata and one chunk.

    assert transaction.create.call_count == 4

    transaction.update.assert_called_once()

    update = transaction.update.call_args.args[1]

    assert update["state"] == "correction_submitted"

    assert "needs_human_review" not in update

    transaction.create.assert_any_call(
        scenario["correction_ref"],
        result,
    )

    transaction.create.assert_any_call(
        scenario["audit_ref"],
        scenario["audit_event"],
    )

    # Binary data must remain outside the correction record.

    assert "data" not in result

    assert "chunks" not in result


# ============================================================
# 3. ORIGINAL HUMAN-REVIEW REQUIREMENTS
# ============================================================

def test_preserve_original_human_review(scenario):

    finding = (
        scenario["finding_ref"]
        .get.return_value.to_dict.return_value
    )

    finding["needs_human_review"] = True

    result = _persist_evidence_body(**scenario)

    assert result["needs_human_review"] is True

    assert result["recheck"]["needs_human_review"] is True

    assert (
        "original_human_review_required"
        in result["recheck"]["review_reasons"]
    )


def test_preserve_other_line_finding_review(scenario):

    other = MagicMock()

    other.get.return_value.exists = True

    other.get.return_value.to_dict.return_value = {
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R3",
        "needs_human_review": True,
    }

    scenario["line_finding_refs"].append(other)

    result = _persist_evidence_body(**scenario)

    assert result["needs_human_review"] is True


def test_transaction_retry_does_not_mutate_input(scenario):

    finding = (
        scenario["finding_ref"]
        .get.return_value.to_dict.return_value
    )

    finding["needs_human_review"] = True

    original = deepcopy(scenario["evidence_record"])

    first = _persist_evidence_body(**scenario)

    second = _persist_evidence_body(**scenario)

    assert first == second

    assert scenario["evidence_record"] == original

    assert first["recheck"]["review_reasons"].count(
        "original_human_review_required"
    ) == 1


# ============================================================
# 4. BLOCK INVALID WORKFLOW TRANSITIONS
# ============================================================

@pytest.mark.parametrize(
    "state",
    [
        "correction_submitted",
        "resolved",
        "waived",
        "unknown",
        None,
    ],
)
def test_invalid_finding_state(scenario, state):

    finding = (
        scenario["finding_ref"]
        .get.return_value.to_dict.return_value
    )

    finding["state"] = state

    with pytest.raises(CorrectionConflictError):

        _persist_evidence_body(**scenario)

    scenario["transaction"].create.assert_not_called()

    scenario["transaction"].update.assert_not_called()


def test_finalised_claim(scenario):

    scenario["decision_ref"].get.return_value.exists = True

    with pytest.raises(CorrectionConflictError):

        _persist_evidence_body(**scenario)

    scenario["transaction"].create.assert_not_called()

    scenario["transaction"].update.assert_not_called()


def test_missing_finding(scenario):

    scenario["finding_ref"].get.return_value.exists = False

    with pytest.raises(CorrectionNotFoundError):

        _persist_evidence_body(**scenario)

    scenario["transaction"].create.assert_not_called()

    scenario["transaction"].update.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_id", "C06"),
        ("line_id", "C06-L1"),
        ("rule_id", "R3"),
    ],
)
def test_finding_identity_mismatch(scenario, field, value):

    finding = (
        scenario["finding_ref"]
        .get.return_value.to_dict.return_value
    )

    finding[field] = value

    with pytest.raises(CorrectionNotFoundError):

        _persist_evidence_body(**scenario)

    scenario["transaction"].create.assert_not_called()

    scenario["transaction"].update.assert_not_called()
