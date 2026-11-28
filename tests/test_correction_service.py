"""Regression tests for participant correction transactions."""

from unittest.mock import Mock, patch

import pytest

from app.correction_service import (
    submit_correction,
    _submit_correction_body,
    CorrectionConflictError,
    CorrectionNotFoundError,
)

from app.security.identity import AuthenticatedIdentity

from app.security.claim_ownership import ClaimOwnership

from app.security.permissions import Role


# ============================================================
# 1. SYNTHETIC CLAIM OWNERSHIP
# ============================================================

OWNER = AuthenticatedIdentity(
    actor_id="participant-one",
    role=Role.SUBMITTER,
    participant_id="P-1005",
)

OTHER_PARTICIPANT = AuthenticatedIdentity(
    actor_id="participant-two",
    role=Role.SUBMITTER,
    participant_id="P-1006",
)

REVIEWER = AuthenticatedIdentity(
    actor_id="reviewer-one",
    role=Role.REVIEWER,
)

ADMIN = AuthenticatedIdentity(
    actor_id="administrator-one",
    role=Role.ADMIN,
)

OWNERSHIP = ClaimOwnership(
    claim_id="C05",
    participant_id="P-1005",
    line_ids=frozenset({"C05-L1"}),
)

BASELINE = {
    "claim_id": "C05",
    "line_id": "C05-L1",
    "rule_id": "R2",
    "state": "open",
    "document_file": "original.pdf",
    "needs_human_review": True,
}


def submit(identity=OWNER, **overrides):

    arguments = {
        "ownership": OWNERSHIP,
        "line_id": "C05-L1",
        "rule_id": "R2",
        "explanation": "Corrected amount requires verification.",
    }

    arguments.update(overrides)

    return submit_correction(
        identity,
        **arguments,
    )


# ============================================================
# 2. ROLE AND OWNERSHIP PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "identity",
    [
        None,
        OTHER_PARTICIPANT,
        REVIEWER,
        ADMIN,
    ],
)
def test_unauthorised_correction_rejected(identity):

    with patch("app.correction_service.get_db") as get_db:

        with pytest.raises(PermissionError):

            submit(identity)

        get_db.assert_not_called()


def test_foreign_expense_line_rejected():

    with patch("app.correction_service.get_db") as get_db:

        with pytest.raises(CorrectionNotFoundError):

            submit(line_id="C06-L1")

        get_db.assert_not_called()


@pytest.mark.parametrize(
    "rule_id",
    [
        None,
        "",
        "R7",
        "R99",
        [],
    ],
)
def test_unsupported_rule_rejected(rule_id):

    with patch("app.correction_service.get_db") as get_db:

        with pytest.raises(ValueError):

            submit(rule_id=rule_id)

        get_db.assert_not_called()


@pytest.mark.parametrize(
    "explanation",
    [
        None,
        "",
        "   ",
        True,
        [],
        "a" * 2001,
    ],
)
def test_invalid_explanation_rejected(explanation):

    with patch("app.correction_service.get_db") as get_db:

        with pytest.raises(ValueError):

            submit(explanation=explanation)

        get_db.assert_not_called()


# ============================================================
# 3. AUTHENTICATED ACTOR ATTRIBUTION
# ============================================================

@pytest.mark.parametrize(
    "rule_id",
    ["R1", "R2", "R3"],
)
def test_valid_correction_attribution(rule_id):

    with (
        patch("app.correction_service.get_db"),
        patch(
            "app.correction_service._submit_correction_transaction"
        ) as persist,
    ):

        submit(
            rule_id=rule_id,
            explanation="  Synthetic correction  ",
        )

        persist.assert_called_once()

        arguments = persist.call_args.args

        correction = arguments[-2]
        audit_event = arguments[-1]

        assert correction["claim_id"] == "C05"
        assert correction["line_id"] == "C05-L1"
        assert correction["rule_id"] == rule_id
        assert correction["actor_id"] == OWNER.actor_id

        assert correction["participant_id"] == "P-1005"

        assert correction["explanation"] == (
            "Synthetic correction"
        )

        assert correction["state"] == (
            "correction_submitted"
        )

        assert audit_event["actor_id"] == OWNER.actor_id

        assert audit_event["actor_role"] == "submitter"

        assert audit_event["event_type"] == (
            "CORRECTION_SUBMITTED"
        )

        assert audit_event["details"]["correction_id"] == (
            correction["correction_id"]
        )


# ============================================================
# 4. TRANSACTION TEST FIXTURE
# ============================================================

@pytest.fixture
def workflow():

    transaction = Mock()

    finding_ref = Mock()
    correction_ref = Mock()
    audit_ref = Mock()
    decision_ref = Mock()

    finding_ref.get.return_value.exists = True

    finding_ref.get.return_value.to_dict.return_value = (
        dict(BASELINE)
    )

    decision_ref.get.return_value.exists = False

    correction = {
        "correction_id": "CORRECTION-001",
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "submitted_at": "2026-11-28T00:00:00+00:00",
        "state": "correction_submitted",
    }

    audit_event = {
        "event_id": "AUDIT-001",
        "event_type": "CORRECTION_SUBMITTED",
    }

    return (
        transaction,
        finding_ref,
        correction_ref,
        audit_ref,
        decision_ref,
        correction,
        audit_event,
    )


# ============================================================
# 5. ATOMIC CORRECTION PERSISTENCE
# ============================================================

def test_atomic_correction_writes(workflow):

    (
        transaction,
        finding_ref,
        correction_ref,
        audit_ref,
        decision_ref,
        correction,
        audit_event,
    ) = workflow

    result = _submit_correction_body(*workflow)

    assert result == correction

    transaction.update.assert_called_once_with(
        finding_ref,
        {
            "state": "correction_submitted",
            "correction_id": "CORRECTION-001",
            "updated_at": correction["submitted_at"],
        },
    )

    assert transaction.create.call_count == 2

    transaction.create.assert_any_call(
        correction_ref,
        correction,
    )

    transaction.create.assert_any_call(
        audit_ref,
        audit_event,
    )

    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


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
def test_invalid_state_transition_rejected(
    workflow,
    state,
):

    transaction, finding_ref = workflow[:2]

    finding_ref.get.return_value.to_dict.return_value = (
        dict(BASELINE, state=state)
    )

    with pytest.raises(CorrectionConflictError):

        _submit_correction_body(*workflow)

    transaction.update.assert_not_called()
    transaction.create.assert_not_called()


def test_legacy_open_finding_supported(workflow):

    transaction, finding_ref = workflow[:2]

    finding = dict(BASELINE)
    finding.pop("state")

    finding_ref.get.return_value.to_dict.return_value = (
        finding
    )

    _submit_correction_body(*workflow)

    transaction.update.assert_called_once()

    assert transaction.create.call_count == 2


def test_missing_finding_rejected(workflow):

    transaction, finding_ref = workflow[:2]

    finding_ref.get.return_value.exists = False

    with pytest.raises(CorrectionNotFoundError):

        _submit_correction_body(*workflow)

    transaction.update.assert_not_called()
    transaction.create.assert_not_called()


@pytest.mark.parametrize(
    "field",
    ["claim_id", "line_id", "rule_id"],
)
def test_finding_identity_mismatch_rejected(
    workflow,
    field,
):

    transaction, finding_ref = workflow[:2]

    finding = dict(BASELINE)

    finding[field] = "different-identifier"

    finding_ref.get.return_value.to_dict.return_value = (
        finding
    )

    with pytest.raises(CorrectionNotFoundError):

        _submit_correction_body(*workflow)

    transaction.update.assert_not_called()
    transaction.create.assert_not_called()


def test_finalised_claim_rejected(workflow):

    transaction = workflow[0]

    decision_ref = workflow[4]

    decision_ref.get.return_value.exists = True

    with pytest.raises(CorrectionConflictError):

        _submit_correction_body(*workflow)

    transaction.update.assert_not_called()
    transaction.create.assert_not_called()
