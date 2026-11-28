"""Security and transaction tests for human finding assessments."""

from copy import deepcopy
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from google.cloud import firestore

from app import reviewer_service as service

from app.correction_service import (
    CorrectionNotFoundError,
    CorrectionConflictError,
)

from app.security.identity import AuthenticatedIdentity
from app.security.claim_ownership import ClaimOwnership
from app.security.permissions import Role


# ============================================================
# 1. SYNTHETIC TEST IDENTITIES AND CLAIM OWNERSHIP
# ============================================================

REVIEWER = AuthenticatedIdentity(
    actor_id="test-reviewer",
    role=Role.REVIEWER,
)

ADMIN = AuthenticatedIdentity(
    actor_id="test-admin",
    role=Role.ADMIN,
)

PARTICIPANT = AuthenticatedIdentity(
    actor_id="test-participant",
    role=Role.SUBMITTER,
    participant_id="P-1005",
)

OWNERSHIP = ClaimOwnership(
    claim_id="C05",
    participant_id="P-1005",
    line_ids=frozenset({"C05-L1"}),
)


# ============================================================
# 2. MOCK FIRESTORE SNAPSHOTS
# ============================================================


from hashlib import sha256

from app.evidence_binary import (
    prepare_document_chunks,
)


def snapshot(data=None):
    """Return a synthetic Firestore document snapshot."""

    result = MagicMock()

    result.exists = data is not None

    result.to_dict.return_value = deepcopy(data)

    return result


@pytest.fixture
def context():
    """Construct an isolated reviewer transaction environment."""

    correction_id = str(uuid4())
    evidence_id = str(uuid4())
    review_id = str(uuid4())

    recheck = {
        "rule_results": {
            "R1": "pass",
            "R2": "pass",
            "R3": "pass",
        },
        "all_rules_passed": True,
        "requires_reviewer_decision": True,
        "advisory_only": True,
        "needs_human_review": True,
        "security_detected": False,
        "review_reasons": [
            "original_human_review_required",
        ],
    }

    finding = {
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "state": "correction_submitted",
        "correction_id": correction_id,
        "document_file": "original.pdf",
        "needs_human_review": True,
        "explanation": "Original financial discrepancy",
    }

    correction = {
        "correction_id": correction_id,
        "evidence_id": evidence_id,
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "participant_id": "P-1005",
        "state": "correction_submitted",
        "document_sha256": "a" * 64,
        "recheck": deepcopy(recheck),
    }

    evidence = {
        "evidence_id": evidence_id,
        "correction_id": correction_id,
        "claim_id": "C05",
        "line_id": "C05-L1",
        "participant_id": "P-1005",
        "document_sha256": "a" * 64,
        "recheck": deepcopy(recheck),
    }

    # Synthetic bytes for binary integrity testing.
    # These bytes are not a complete parseable receipt.

    document = b"%PDF-1.7 synthetic reviewer test receipt"

    digest = sha256(document).hexdigest()

    chunks = prepare_document_chunks(
        document,
        expected_sha256=digest,
        expected_size=len(document),
    )

    correction["document_sha256"] = digest

    evidence.update({
        "document_sha256": digest,
        "document_size_bytes": len(document),
        "chunk_count": len(chunks),
    })

    review = {
        "review_id": review_id,
        "claim_id": "C05",
        "participant_id": "P-1005",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "reviewer_id": "test-reviewer",
        "action": "resolve",
        "justification": "Replacement evidence examined.",
        "reviewed_at": "2026-11-28T00:00:00+00:00",
    }

    event = {
        "event_id": str(uuid4()),
        "event_type": "CLAIM_REVIEWED",
        "actor_id": "test-reviewer",
        "actor_role": "reviewer",
        "claim_id": "C05",
        "details": {
            "review_id": review_id,
        },
    }

    return {
        "transaction": MagicMock(),
        "finding_ref": MagicMock(),
        "workflow_ref": MagicMock(),
        "corrections": MagicMock(),
        "evidence_collection": MagicMock(),
        "review_ref": MagicMock(),
        "audit_ref": MagicMock(),
        "finding": finding,
        "correction": correction,
        "evidence": evidence,
        "chunks": chunks,
        "review": review,
        "event": event,
        "finalised": False,
    }


def execute(context, *, preview_only=False):
    """Execute the real transaction business logic."""

    context["finding_ref"].get.return_value = snapshot(
        context["finding"]
    )

    context["workflow_ref"].get.return_value = snapshot(
        {"decision": "approved"}
        if context["finalised"]
        else None
    )

    context["corrections"].document.return_value.get.return_value = (
        snapshot(context["correction"])
    )

    context["evidence_collection"].document.return_value.get.return_value = (
        snapshot(context["evidence"])
    )

    # Configure the retained binary document chunks.

    evidence_ref = (
        context["evidence_collection"]
        .document.return_value
    )

    (
        evidence_ref.collection.return_value
        .limit.return_value.stream.return_value
    ) = [
        snapshot(chunk)
        for chunk in context["chunks"]
    ]

    # Use a copy so the transaction cannot modify
    # the original test assessment request.

    review = deepcopy(context["review"])

    arguments = (
        context["transaction"],
        context["finding_ref"],
        context["workflow_ref"],
        context["corrections"],
        context["evidence_collection"],
        context["review_ref"],
        context["audit_ref"],
    )

    if preview_only:

        return service._review_finding_body(
            *arguments,
            review,
            context["event"],
            preview_only=True,
        )

    # Existing tests automatically obtain a valid preview
    # unless explicitly testing a stale assessment version.

    if "expected_version" not in review:

        preview = service._review_finding_body(
            *arguments,
            review,
            context["event"],
            preview_only=True,
        )

        review["expected_version"] = preview["version"]

    return service._review_finding_body(
        *arguments,
        review,
        context["event"],
    )


def assert_no_writes(context):
    """Rejected assessments must not perform database writes."""

    transaction = context["transaction"]

    transaction.update.assert_not_called()
    transaction.create.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


# ============================================================
# 3. VALID HUMAN REVIEWER TRANSITIONS
# ============================================================

@pytest.mark.parametrize(
    "previous_state,action,expected",
    [
        ("open", "waive", "waived"),
        ("correction_submitted", "resolve", "resolved"),
        ("correction_submitted", "waive", "waived"),
        ("correction_submitted", "return", "open"),
    ],
)
def test_valid_transitions(
    context, previous_state, action, expected
):
    context["finding"]["state"] = previous_state
    context["review"]["action"] = action

    result = execute(context)

    assert result["previous_state"] == previous_state
    assert result["new_state"] == expected
    assert result["action"] == action

    transaction = context["transaction"]

    transaction.update.assert_called_once()

    assert transaction.create.call_count == 2

    updates = transaction.update.call_args.args[1]

    assert updates["state"] == expected

    assert updates["latest_review_id"] == result["review_id"]

    if action == "return":
        assert updates["correction_id"] is firestore.DELETE_FIELD


# ============================================================
# 4. PROHIBITED STATE TRANSITIONS
# ============================================================

@pytest.mark.parametrize(
    "state,action",
    [
        ("open", "resolve"),
        ("open", "return"),
        ("resolved", "resolve"),
        ("resolved", "waive"),
        ("resolved", "return"),
        ("waived", "resolve"),
        ("waived", "waive"),
        ("waived", "return"),
        ("unknown", "resolve"),
        ("unknown", "waive"),
        ("unknown", "return"),
    ],
)
def test_invalid_transitions(context, state, action):
    context["finding"]["state"] = state
    context["review"]["action"] = action

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


@pytest.mark.parametrize(
    "action",
    ["resolve", "waive", "return"],
)
def test_finalised_claim_protection(context, action):
    context["finalised"] = True
    context["review"]["action"] = action

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


# ============================================================
# 5. FINANCIAL RECHECK SAFEGUARDS
# ============================================================

@pytest.mark.parametrize("rule", ["R1", "R2", "R3"])
@pytest.mark.parametrize(
    "status",
    ["fail", "unverified", "not_applicable"],
)
def test_nonpassing_rule_blocks_resolution(
    context, rule, status
):
    context["correction"]["recheck"]["rule_results"][rule] = status

    # Even an incorrectly asserted all_rules_passed flag
    # must not override an individual failed rule.

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


@pytest.mark.parametrize(
    "field",
    [
        "all_rules_passed",
        "requires_reviewer_decision",
        "advisory_only",
    ],
)
def test_invalid_recheck_flags(context, field):
    context["correction"]["recheck"][field] = False

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


def test_missing_rule_blocks_resolution(context):
    del context["correction"]["recheck"]["rule_results"]["R3"]

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


def test_unexpected_rule_blocks_resolution(context):
    context["correction"]["recheck"]["rule_results"]["R9"] = "pass"

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


def test_explanation_only_correction_cannot_resolve(context):
    del context["correction"]["evidence_id"]
    del context["correction"]["recheck"]

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


# ============================================================
# 6. DATABASE RECORD IDENTITY AND INTEGRITY
# ============================================================

def test_missing_finding(context):
    context["finding"] = None

    with pytest.raises(CorrectionNotFoundError):
        execute(context)

    assert_no_writes(context)


@pytest.mark.parametrize(
    "field",
    ["claim_id", "line_id", "rule_id"],
)
def test_finding_identity_mismatch(context, field):
    context["finding"][field] = "incorrect"

    with pytest.raises(CorrectionNotFoundError):
        execute(context)

    assert_no_writes(context)


def test_missing_correction(context):
    context["correction"] = None

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


@pytest.mark.parametrize(
    "field",
    [
        "correction_id",
        "claim_id",
        "line_id",
        "rule_id",
        "participant_id",
        "state",
    ],
)
def test_correction_identity_mismatch(context, field):
    context["correction"][field] = "incorrect"

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


@pytest.mark.parametrize(
    "value",
    [None, "", "invalid", "../correction", 123],
)
def test_invalid_correction_reference(context, value):
    context["finding"]["correction_id"] = value

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


def test_missing_evidence(context):
    context["evidence"] = None

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


@pytest.mark.parametrize(
    "field",
    [
        "evidence_id",
        "correction_id",
        "claim_id",
        "line_id",
        "participant_id",
        "document_sha256",
        "recheck",
    ],
)
def test_evidence_metadata_mismatch(context, field):
    context["evidence"][field] = "incorrect"

    with pytest.raises(CorrectionConflictError):
        execute(context)

    assert_no_writes(context)


# ============================================================
# 7. ORIGINAL EVIDENCE AND AUDIT PRESERVATION
# ============================================================

def test_original_evidence_preserved(context):
    original = deepcopy(context["finding"])

    execute(context)

    updates = context["transaction"].update.call_args.args[1]

    assert set(updates) == {
        "state",
        "latest_review_id",
        "updated_at",
    }

    assert context["finding"] == original


def test_human_review_requirement_preserved(context):
    result = execute(context)

    assert result["original_needs_human_review"] is True

    assert (
        result["replacement_recheck"]["needs_human_review"]
        is True
    )


def test_security_observation_preserved(context):
    context["correction"]["recheck"]["security_detected"] = True

    context["evidence"]["recheck"]["security_detected"] = True

    result = execute(context)

    assert (
        result["replacement_recheck"]["security_detected"]
        is True
    )


def test_return_preserves_correction_history(context):
    context["review"]["action"] = "return"

    original = deepcopy(context["correction"])

    result = execute(context)

    assert result["correction_id"] == original["correction_id"]

    assert context["correction"] == original

    transaction = context["transaction"]

    transaction.delete.assert_not_called()

    transaction.update.assert_called_once()

    updates = transaction.update.call_args.args[1]

    assert updates["correction_id"] is firestore.DELETE_FIELD


def test_review_and_audit_created_together(context):
    result = execute(context)

    calls = context["transaction"].create.call_args_list

    assert calls[0].args == (
        context["review_ref"],
        result,
    )

    event = calls[1].args[1]

    assert calls[1].args[0] is context["audit_ref"]

    assert event["event_type"] == "CLAIM_REVIEWED"

    assert event["actor_id"] == "test-reviewer"

    assert event["details"]["previous_state"] == (
        "correction_submitted"
    )

    assert event["details"]["new_state"] == "resolved"


def test_transaction_does_not_mutate_input_records(context):
    original_review = deepcopy(context["review"])
    original_event = deepcopy(context["event"])

    execute(context)

    assert context["review"] == original_review
    assert context["event"] == original_event


def test_waiver_does_not_approve_claim(context):
    context["review"]["action"] = "waive"

    result = execute(context)

    assert result["new_state"] == "waived"

    assert "decision" not in result

    context["transaction"].update.assert_called_once()

    assert context["transaction"].create.call_count == 2


# ============================================================
# 8. PUBLIC SERVICE AUTHORISATION
# ============================================================

@pytest.mark.parametrize(
    "identity",
    [None, PARTICIPANT, ADMIN, "reviewer"],
)
def test_unauthorised_identity(identity, monkeypatch):
    database = MagicMock()

    monkeypatch.setattr(service, "get_db", database)

    with pytest.raises(PermissionError):
        service.review_finding(
            identity,
            ownership=OWNERSHIP,
            line_id="C05-L1",
            rule_id="R2",
            action="resolve",
            justification="Unauthorised assessment",
            expected_version="a" * 64,
        )

    database.assert_not_called()


def test_foreign_line_rejected(monkeypatch):
    database = MagicMock()

    monkeypatch.setattr(service, "get_db", database)

    with pytest.raises(CorrectionNotFoundError):
        service.review_finding(
            REVIEWER,
            ownership=OWNERSHIP,
            line_id="C06-L1",
            rule_id="R2",
            action="resolve",
            justification="Invalid claim line",
            expected_version="a" * 64,
        )

    database.assert_not_called()


@pytest.mark.parametrize(
    "action",
    ["approve", "reject", "", None, 123, "RESOLVE"],
)
def test_invalid_action(action):
    with pytest.raises(ValueError):
        service.validate_review_input(
            action,
            "Human justification",
        )


@pytest.mark.parametrize(
    "justification",
    ["", "   ", None, 123, "x" * 2001],
)
def test_invalid_justification(justification):
    with pytest.raises(ValueError):
        service.validate_review_input(
            "resolve",
            justification,
        )


def test_justification_normalised():
    assert service.validate_review_input(
        "resolve",
        "  Evidence examined.  ",
    ) == "Evidence examined."


def test_authenticated_reviewer_attribution(monkeypatch):
    database = MagicMock()

    transaction = MagicMock(
        return_value={"new_state": "resolved"}
    )

    monkeypatch.setattr(
        service,
        "get_db",
        lambda: database,
    )

    monkeypatch.setattr(
        service,
        "_review_finding_transaction",
        transaction,
    )

    result = service.review_finding(
        REVIEWER,
        ownership=OWNERSHIP,
        line_id="C05-L1",
        rule_id="R2",
        action="resolve",
        justification="  Evidence examined.  ",
        expected_version="a" * 64,
    )

    assert result["new_state"] == "resolved"

    transaction.assert_called_once()

    review, event = transaction.call_args.args[-2:]

    assert review["reviewer_id"] == REVIEWER.actor_id

    assert review["participant_id"] == OWNERSHIP.participant_id

    assert review["justification"] == "Evidence examined."

    assert event["actor_id"] == REVIEWER.actor_id

    assert event["actor_role"] == "reviewer"

    assert event["event_type"] == "CLAIM_REVIEWED"

    assert review["reviewed_at"] == event["timestamp"]



# ============================================================
# VERSIONED HUMAN REVIEW TRANSACTION SECURITY
# ============================================================

def test_versioned_preview_is_read_only(context):
    """An assessment preview must never modify stored records."""

    ctx = context

    original_finding = deepcopy(ctx["finding"])
    original_correction = deepcopy(ctx["correction"])
    original_evidence = deepcopy(ctx["evidence"])

    preview = execute(
        ctx,
        preview_only=True,
    )

    assert len(preview["version"]) == 64

    assert preview["action"] == "resolve"

    assert preview["proposed_state"] == "resolved"

    assert preview["evidence_id"] == (
        ctx["evidence"]["evidence_id"]
    )

    assert preview["document_sha256"] == (
        ctx["evidence"]["document_sha256"]
    )

    assert ctx["finding"] == original_finding
    assert ctx["correction"] == original_correction
    assert ctx["evidence"] == original_evidence

    assert_no_writes(ctx["transaction"])


def test_versioned_review_persists_evidence_binding(context):
    """A successful review must retain its verified assessment."""

    ctx = context

    preview = execute(
        ctx,
        preview_only=True,
    )

    ctx["review"]["expected_version"] = preview["version"]

    result = execute(ctx)

    assert result["assessment_version"] == preview["version"]

    assert result["reviewed_evidence_id"] == (
        preview["evidence_id"]
    )

    assert result["reviewed_document_sha256"] == (
        preview["document_sha256"]
    )

    # Independently calculate the fingerprints from the
    # complete records examined by the human reviewer.
    from app.baseline_integrity import record_fingerprint

    expected_correction_sha256 = record_fingerprint(
        ctx["correction"]
    )

    expected_evidence_metadata_sha256 = record_fingerprint(
        ctx["evidence"]
    )

    # Verify the preview contains the correct fingerprints.
    assert preview["correction_sha256"] == (
        expected_correction_sha256
    )

    assert preview["evidence_metadata_sha256"] == (
        expected_evidence_metadata_sha256
    )

    # Verify the persisted human assessment retains them.
    assert result["reviewed_correction_sha256"] == (
        expected_correction_sha256
    )

    assert result["reviewed_evidence_metadata_sha256"] == (
        expected_evidence_metadata_sha256
    )

    assert "expected_version" not in result

    assert result["new_state"] == "resolved"

    # Verify that both the review and its audit are created
    # inside the same Firestore transaction.

    writes = ctx["transaction"].create.call_args_list

    assert len(writes) == 2

    audit = next(
        call.args[1]
        for call in writes
        if call.args[0] == ctx["audit_ref"]
    )

    for field in (
        "assessment_version",
        "reviewed_evidence_id",
        "reviewed_document_sha256",
        "reviewed_correction_sha256",
        "reviewed_evidence_metadata_sha256",
    ):

        assert audit["details"][field] == result[field]


# ============================================================
# STALE ASSESSMENT REJECTION
# ============================================================

@pytest.mark.parametrize(
    "mutation",
    [
        "finding",
        "correction",
        "evidence",
        "reviewer",
        "action",
    ],
)
def test_versioned_review_rejects_stale_assessment(
    context,
    mutation,
):
    """Changes after preview must invalidate the assessment."""

    ctx = context

    preview = execute(
        ctx,
        preview_only=True,
    )

    ctx["review"]["expected_version"] = preview["version"]

    # Each mutation changes an assessment-bound record
    # without introducing an unrelated validation failure.

    if mutation == "finding":

        ctx["finding"]["explanation"] = (
            "Finding changed after assessment"
        )

    elif mutation == "correction":

        ctx["correction"]["explanation"] = (
            "Correction changed after assessment"
        )

    elif mutation == "evidence":

        ctx["evidence"]["test_metadata_revision"] = 2

    elif mutation == "reviewer":

        ctx["review"]["reviewer_id"] = (
            "another-reviewer"
        )

    elif mutation == "action":

        ctx["review"]["action"] = "return"

    with pytest.raises(
        service.CorrectionConflictError,
        match="Finding assessment changed",
    ):

        execute(ctx)

    assert_no_writes(ctx["transaction"])


# ============================================================
# MANDATORY ASSESSMENT VERSION VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "invalid_version",
    [
        None,
        "",
        "invalid",
        "A" * 64,
        123,
    ],
)
def test_versioned_review_rejects_invalid_version(
    context,
    invalid_version,
):
    """Malformed assessment versions cannot authorise writes."""

    ctx = context

    ctx["review"]["expected_version"] = invalid_version

    with pytest.raises(ValueError):

        execute(ctx)

    assert_no_writes(ctx["transaction"])


# ============================================================
# RETAINED PDF INTEGRITY
# ============================================================

@pytest.mark.parametrize(
    "phase",
    [
        "preview",
        "review",
    ],
)
def test_versioned_review_rejects_corrupted_pdf(
    context,
    phase,
):
    """Corrupted retained evidence cannot support resolution."""

    ctx = context

    if phase == "review":

        preview = execute(
            ctx,
            preview_only=True,
        )

        ctx["review"]["expected_version"] = (
            preview["version"]
        )

    # Modify the retained bytes without changing their
    # stored SHA-256 fingerprint or declared size.

    chunk = ctx["chunks"][0]

    original = chunk["data"]

    chunk["data"] = (
        original[:-1]
        + bytes([original[-1] ^ 1])
    )

    with pytest.raises(
        service.CorrectionConflictError,
        match="Replacement document integrity",
    ):

        execute(
            ctx,
            preview_only=(phase == "preview"),
        )

    assert_no_writes(ctx["transaction"])


# ============================================================
# FINALISATION GUARD
# ============================================================

@pytest.mark.parametrize(
    "phase",
    [
        "preview",
        "review",
    ],
)
def test_versioned_review_rejects_finalised_claim(
    context,
    phase,
):
    """A finalised claim cannot receive further human reviews."""

    ctx = context

    if phase == "review":

        preview = execute(
            ctx,
            preview_only=True,
        )

        ctx["review"]["expected_version"] = (
            preview["version"]
        )

    # Simulate finalisation occurring after the reviewer
    # obtained the original assessment preview.

    ctx["finalised"] = True

    with pytest.raises(service.CorrectionConflictError):

        execute(
            ctx,
            preview_only=(phase == "preview"),
        )

    assert_no_writes(ctx["transaction"])
