"""Regression tests for transactional finding preservation."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.storage import _create_finding_if_missing_body


BASELINE = {
    "claim_id": "C05",
    "line_id": "C05-L1",
    "rule_id": "R2",
    "error_type": "amount_mismatch",
    "document_file": "original-receipt.pdf",
    "needs_human_review": False,
}


# ============================================================
# 1. NEW FINDING CREATION
# ============================================================

@pytest.mark.parametrize(
    "incoming_state",
    [
        None,
        "open",
        "correction_submitted",
        "resolved",
        "waived",
    ],
)
def test_new_finding_always_starts_open(incoming_state):

    transaction = Mock()
    reference = Mock()

    reference.get.return_value.exists = False

    finding = deepcopy(BASELINE)

    if incoming_state is not None:
        finding["state"] = incoming_state

    original = deepcopy(finding)

    # Test the transaction body independently of the
    # Firestore transaction retry wrapper.

    created = _create_finding_if_missing_body(
        transaction,
        reference,
        finding,
    )

    assert created is True

    reference.get.assert_called_once_with(
        transaction=transaction,
    )

    expected = dict(BASELINE, state="open")

    transaction.create.assert_called_once_with(
        reference,
        expected,
    )

    transaction.set.assert_not_called()
    transaction.update.assert_not_called()

    assert finding == original


# ============================================================
# 2. EXISTING WORKFLOW STATE PRESERVATION
# ============================================================

@pytest.mark.parametrize(
    "state",
    [
        "open",
        "correction_submitted",
        "resolved",
        "waived",
    ],
)
def test_existing_finding_is_preserved(state):

    transaction = Mock()
    reference = Mock()

    existing = dict(
        BASELINE,
        state=state,
        correction_id="CORRECTION-001",
        reviewer_reason="Synthetic reviewer evidence",
    )

    reference.get.return_value.exists = True

    reference.get.return_value.to_dict.return_value = (
        existing
    )

    incoming = dict(
        BASELINE,
        state="open",
        document_file="replacement.pdf",
    )

    created = _create_finding_if_missing_body(
        transaction,
        reference,
        incoming,
    )

    assert created is False

    transaction.create.assert_not_called()
    transaction.set.assert_not_called()
    transaction.update.assert_not_called()
    transaction.delete.assert_not_called()

    assert existing["state"] == state
    assert existing["document_file"] == "original-receipt.pdf"


# ============================================================
# 3. FINDING IDENTITY COLLISION PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "field",
    ["claim_id", "line_id", "rule_id"],
)
def test_finding_identity_conflict_is_rejected(field):

    transaction = Mock()
    reference = Mock()

    existing = dict(BASELINE)

    existing[field] = "different-identifier"

    reference.get.return_value.exists = True

    reference.get.return_value.to_dict.return_value = (
        existing
    )

    with pytest.raises(
        ValueError,
        match="Finding identity conflict",
    ):

        _create_finding_if_missing_body(
            transaction,
            reference,
            BASELINE,
        )

    transaction.create.assert_not_called()
    transaction.set.assert_not_called()
    transaction.update.assert_not_called()
