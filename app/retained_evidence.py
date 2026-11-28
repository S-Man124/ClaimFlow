"""Shared retained PDF integrity verification.

Used by human finding review and final claim decisions.
This module does not grant permissions or approve claims.
"""

from app.evidence_binary import (
    EvidenceIntegrityError,
    MAX_CHUNKS,
    reconstruct_document,
)


def verify_retained_document(
    transaction,
    evidence_ref,
    evidence,
):
    """Reconstruct and verify the exact retained document bytes."""

    try:

        snapshots = list(
            evidence_ref.collection("chunks")
            .limit(MAX_CHUNKS + 1)
            .stream(transaction=transaction)
        )

        chunks = [
            snapshot.to_dict()
            for snapshot in snapshots
        ]

        document = reconstruct_document(
            chunks,
            expected_sha256=evidence.get("document_sha256"),
            expected_size=evidence.get("document_size_bytes"),
            expected_chunk_count=evidence.get("chunk_count"),
        )

        if not document.startswith(b"%PDF-"):

            raise EvidenceIntegrityError(
                "Invalid retained PDF signature"
            )

    except EvidenceIntegrityError:

        raise EvidenceIntegrityError(
            "Replacement document integrity verification failed"
        ) from None
