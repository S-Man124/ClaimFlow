"""Dedicated tests for final decision validation safeguards."""

from copy import deepcopy
from hashlib import sha256
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.decision_validation import (
    DecisionConflictError,
    read_required_record,
    verify_scanner_membership,
)

from app.decision_evidence import (
    require_matching_fields,
    verify_retained_pdf,
    verify_resolved_finding,
    verify_approval_evidence,
)

from app.evidence_binary import prepare_document_chunks


# ============================================================
# 1. TRANSACTIONAL RECORD RETRIEVAL
# ============================================================

def test_required_record_retrieval():

    transaction = Mock()
    reference = Mock()

    snapshot = reference.get.return_value

    snapshot.exists = True
    snapshot.to_dict.return_value = {"claim_id": "C05"}

    result = read_required_record(
        transaction,
        reference,
        description="Claim record",
    )

    assert result == {"claim_id": "C05"}

    reference.get.assert_called_once_with(
        transaction=transaction
    )


@pytest.mark.parametrize(
    "exists,record",
    [
        (False, None),
        (True, None),
        (True, []),
        (True, "invalid"),
    ],
)
def test_invalid_required_record(exists, record):

    transaction = Mock()
    reference = Mock()

    reference.get.return_value.exists = exists
    reference.get.return_value.to_dict.return_value = record

    with pytest.raises(DecisionConflictError):

        read_required_record(
            transaction,
            reference,
            description="Claim record",
        )


# ============================================================
# 2. STRICT RECORD IDENTITY AND METADATA MATCHING
# ============================================================

@pytest.mark.parametrize(
    "record",
    [
        {},
        {"claim_id": "C06", "verified": True},
        {"claim_id": "C05", "verified": False},
        {"claim_id": "C05", "verified": 1},
        {"claim_id": "C05", "verified": "true"},
    ],
)
def test_record_metadata_mismatch(record):

    with pytest.raises(DecisionConflictError):

        require_matching_fields(
            record,
            {
                "claim_id": "C05",
                "verified": True,
            },
            "Synthetic record",
        )


def test_matching_record_metadata():

    require_matching_fields(
        {
            "claim_id": "C05",
            "verified": True,
            "additional_metadata": "preserved",
        },
        {
            "claim_id": "C05",
            "verified": True,
        },
        "Synthetic record",
    )


# ============================================================
# 3. EXACT SCANNER AUDIT MEMBERSHIP
# ============================================================

def scanner_snapshot(identifier, actor, event_type):

    snapshot = Mock()

    snapshot.id = identifier

    snapshot.to_dict.return_value = {
        "actor_id": actor,
        "event_type": event_type,
    }

    return snapshot


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "extra",
        "scanner_actor_only",
        "scanner_event_only",
        "invalid_record",
        "invalid_manifest",
    ],
)
def test_invalid_scanner_membership(change):

    transaction = Mock()
    db = Mock()

    manifest = {"scanner-1": "a" * 64}

    snapshots = [
        scanner_snapshot(
            "scanner-1",
            "claimflow_security_scanner",
            "SUSPICIOUS_DOCUMENT_DETECTED",
        ),
    ]

    if change == "missing":

        snapshots.clear()

    elif change == "extra":

        snapshots.append(
            scanner_snapshot(
                "scanner-2",
                "claimflow_security_scanner",
                "SUSPICIOUS_DOCUMENT_DETECTED",
            )
        )

    elif change == "scanner_actor_only":

        snapshots.append(
            scanner_snapshot(
                "scanner-2",
                "claimflow_security_scanner",
                "CLAIM_REVIEWED",
            )
        )

    elif change == "scanner_event_only":

        snapshots.append(
            scanner_snapshot(
                "scanner-2",
                "other-actor",
                "SUSPICIOUS_DOCUMENT_DETECTED",
            )
        )

    elif change == "invalid_record":

        snapshots[0].to_dict.return_value = None

    elif change == "invalid_manifest":

        manifest = []

    (
        db.collection.return_value.where.return_value
        .stream.return_value
    ) = snapshots

    with pytest.raises(DecisionConflictError):

        verify_scanner_membership(
            transaction,
            db,
            claim_id="C10",
            manifest=manifest,
        )


def test_legitimate_human_audit_preserved():

    transaction = Mock()
    db = Mock()

    snapshots = [
        scanner_snapshot(
            "scanner-1",
            "claimflow_security_scanner",
            "SUSPICIOUS_DOCUMENT_DETECTED",
        ),
        scanner_snapshot(
            "human-review",
            "reviewer",
            "CLAIM_REVIEWED",
        ),
    ]

    (
        db.collection.return_value.where.return_value
        .stream.return_value
    ) = snapshots

    verify_scanner_membership(
        transaction,
        db,
        claim_id="C10",
        manifest={"scanner-1": "a" * 64},
    )

    transaction.create.assert_not_called()
    transaction.delete.assert_not_called()


# ============================================================
# 4. RETAINED PDF BINARY INTEGRITY
# ============================================================

@pytest.fixture
def retained_pdf():

    # Synthetic bytes for integrity testing only.
    # This fixture is not a complete parseable receipt.

    document = b"%PDF-1.7 synthetic receipt bytes"

    digest = sha256(document).hexdigest()

    chunks = prepare_document_chunks(
        document,
        expected_sha256=digest,
        expected_size=len(document),
    )

    evidence = {
        "document_sha256": digest,
        "document_size_bytes": len(document),
        "chunk_count": len(chunks),
    }

    return evidence, chunks


def configure_chunks(reference, chunks):

    snapshots = []

    for chunk in chunks:

        snapshot = Mock()

        snapshot.to_dict.return_value = chunk

        snapshots.append(snapshot)

    (
        reference.collection.return_value.limit.return_value
        .stream.return_value
    ) = snapshots


def test_valid_retained_pdf(retained_pdf):

    evidence, chunks = retained_pdf

    transaction = Mock()
    reference = Mock()

    configure_chunks(reference, chunks)

    verify_retained_pdf(
        transaction,
        reference,
        evidence,
    )

    (
        reference.collection.return_value.limit.return_value
        .stream.assert_called_once_with(
            transaction=transaction
        )
    )


@pytest.mark.parametrize(
    "change",
    [
        "missing_chunk",
        "duplicate_chunk",
        "modified_bytes",
        "invalid_hash",
        "invalid_size",
        "invalid_count",
        "invalid_index",
        "invalid_signature",
    ],
)
def test_corrupted_retained_pdf(retained_pdf, change):

    evidence, chunks = deepcopy(retained_pdf)

    if change == "missing_chunk":

        chunks.clear()

    elif change == "duplicate_chunk":

        chunks.append(deepcopy(chunks[0]))

    elif change == "modified_bytes":

        data = chunks[0]["data"]

        chunks[0]["data"] = (
            data[:-1] + bytes([data[-1] ^ 1])
        )

    elif change == "invalid_hash":

        evidence["document_sha256"] = "0" * 64

    elif change == "invalid_size":

        evidence["document_size_bytes"] += 1

    elif change == "invalid_count":

        evidence["chunk_count"] += 1

    elif change == "invalid_index":

        chunks[0]["index"] = 99

    elif change == "invalid_signature":

        # Even a correctly hashed non-PDF must be rejected.

        data = b"NOT A PDF"

        evidence["document_sha256"] = sha256(data).hexdigest()
        evidence["document_size_bytes"] = len(data)

        chunks = prepare_document_chunks(
            data,
            expected_sha256=evidence["document_sha256"],
            expected_size=len(data),
        )

        evidence["chunk_count"] = len(chunks)

    transaction = Mock()
    reference = Mock()

    configure_chunks(reference, chunks)

    with pytest.raises(DecisionConflictError):

        verify_retained_pdf(
            transaction,
            reference,
            evidence,
        )


# ============================================================
# 5. FINANCIAL APPROVAL PRECONDITIONS
# ============================================================

@pytest.mark.parametrize(
    "state",
    [
        "open",
        "correction_submitted",
        "waived",
        "invalid",
        None,
    ],
)
def test_unresolved_finding_blocks_approval(state):

    transaction = Mock()
    db = Mock()

    with pytest.raises(DecisionConflictError):

        verify_approval_evidence(
            transaction,
            db,
            verified_baseline={
                "findings": {
                    "C05-L1-R2": {"state": state},
                },
            },
            claim_id="C05",
            participant_id="P-1005",
        )

    # Reject before performing expensive evidence reads.

    db.collection.assert_not_called()

    transaction.create.assert_not_called()


def test_clean_baseline_requires_no_replacement():

    transaction = Mock()
    db = Mock()

    result = verify_approval_evidence(
        transaction,
        db,
        verified_baseline={"findings": {}},
        claim_id="C01",
        participant_id="P-1001",
    )

    assert result == {}

    db.collection.assert_not_called()


@pytest.mark.parametrize(
    "correction_id,review_id",
    [
        (None, None),
        ("invalid", str(uuid4())),
        (str(uuid4()), "invalid"),
        (str(uuid4()), None),
    ],
)
def test_invalid_resolution_references(
    correction_id,
    review_id,
):

    transaction = Mock()
    db = Mock()

    with pytest.raises(DecisionConflictError):

        verify_resolved_finding(
            transaction,
            db,
            finding={
                "state": "resolved",
                "correction_id": correction_id,
                "latest_review_id": review_id,
            },
            claim_id="C05",
            participant_id="P-1005",
        )

    db.collection.assert_not_called()
