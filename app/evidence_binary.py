"""Bounded binary evidence storage and integrity verification."""

import hashlib
import hmac
import re

from app.receipt_extraction import MAX_PDF_SIZE_BYTES


# ============================================================
# 1. STORAGE LIMITS AND DOMAIN EXCEPTIONS
# ============================================================

# Keep each binary chunk comfortably below Firestore's
# maximum document size.

CHUNK_SIZE_BYTES = 512 * 1024

MAX_CHUNKS = (
    MAX_PDF_SIZE_BYTES + CHUNK_SIZE_BYTES - 1
) // CHUNK_SIZE_BYTES


class EvidenceIntegrityError(ValueError):
    """Document integrity could not be established."""


# ============================================================
# 2. VERIFY ORIGINAL DOCUMENT INTEGRITY
# ============================================================

def verify_document(
    data: bytes,
    *,
    expected_sha256: str,
    expected_size: int,
) -> None:
    """Verify exact document bytes against trusted metadata."""

    if (
        type(data) is not bytes
        or not data
        or len(data) > MAX_PDF_SIZE_BYTES
    ):

        raise EvidenceIntegrityError(
            "Invalid document bytes"
        )

    if (
        type(expected_size) is not int
        or expected_size != len(data)
    ):

        raise EvidenceIntegrityError(
            "Document size mismatch"
        )

    if (
        not isinstance(expected_sha256, str)
        or not re.fullmatch(
            r"[0-9a-f]{64}",
            expected_sha256,
        )
    ):

        raise EvidenceIntegrityError(
            "Invalid document fingerprint"
        )

    actual_digest = hashlib.sha256(data).hexdigest()

    if not hmac.compare_digest(
        actual_digest,
        expected_sha256,
    ):

        raise EvidenceIntegrityError(
            "Document fingerprint mismatch"
        )


# ============================================================
# 3. PREPARE BOUNDED BINARY CHUNKS
# ============================================================

def prepare_document_chunks(
    data: bytes,
    *,
    expected_sha256: str,
    expected_size: int,
) -> list[dict]:
    """Split verified document bytes into ordered chunks.

    This function performs no database writes.

    The caller must supply metadata from the secure
    replacement receipt processing service.
    """

    verify_document(
        data,
        expected_sha256=expected_sha256,
        expected_size=expected_size,
    )

    chunks = []

    for index, offset in enumerate(
        range(0, len(data), CHUNK_SIZE_BYTES)
    ):

        payload = data[
            offset:offset + CHUNK_SIZE_BYTES
        ]

        chunks.append({
            "index": index,
            "size_bytes": len(payload),
            "data": payload,
        })

    return chunks


# ============================================================
# 4. RECONSTRUCT AND VERIFY RETAINED DOCUMENTS
# ============================================================

def reconstruct_document(
    chunks: list[dict],
    *,
    expected_sha256: str,
    expected_size: int,
    expected_chunk_count: int,
) -> bytes:
    """Reconstruct retained evidence without trusting chunk data.

    Reject missing, duplicated, malformed or modified chunks.

    The caller must authorise document retrieval separately.
    """

    if (
        type(expected_size) is not int
        or not 1 <= expected_size <= MAX_PDF_SIZE_BYTES
    ):

        raise EvidenceIntegrityError(
            "Invalid expected document size"
        )

    calculated_count = (
        expected_size + CHUNK_SIZE_BYTES - 1
    ) // CHUNK_SIZE_BYTES

    if (
        type(expected_chunk_count) is not int
        or expected_chunk_count != calculated_count
        or not 1 <= expected_chunk_count <= MAX_CHUNKS
        or not isinstance(chunks, list)
        or len(chunks) != expected_chunk_count
    ):

        raise EvidenceIntegrityError(
            "Invalid document chunk count"
        )

    indexed_chunks = {}

    for chunk in chunks:

        if (
            not isinstance(chunk, dict)
            or set(chunk) != {
                "index",
                "size_bytes",
                "data",
            }
        ):

            raise EvidenceIntegrityError(
                "Invalid document chunk structure"
            )

        index = chunk["index"]

        payload = chunk["data"]

        size = chunk["size_bytes"]

        if (
            type(index) is not int
            or not 0 <= index < expected_chunk_count
            or index in indexed_chunks
        ):

            raise EvidenceIntegrityError(
                "Invalid or duplicate chunk index"
            )

        # Every non-final chunk must have the full chunk size.

        required_size = (
            CHUNK_SIZE_BYTES
            if index < expected_chunk_count - 1
            else expected_size
            - CHUNK_SIZE_BYTES * index
        )

        if (
            type(payload) is not bytes
            or type(size) is not int
            or size != len(payload)
            or size != required_size
        ):

            raise EvidenceIntegrityError(
                "Invalid document chunk size"
            )

        indexed_chunks[index] = payload

    # Firestore retrieval order is not assumed.

    document = b"".join(
        indexed_chunks[index]
        for index in range(expected_chunk_count)
    )

    # Verify the complete reconstructed document.

    verify_document(
        document,
        expected_sha256=expected_sha256,
        expected_size=expected_size,
    )

    return document
