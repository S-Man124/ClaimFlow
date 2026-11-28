"""Regression tests for retained binary document integrity."""

import hashlib

from copy import deepcopy

import pytest

from app.evidence_binary import (
    CHUNK_SIZE_BYTES,
    MAX_CHUNKS,
    MAX_PDF_SIZE_BYTES,
    EvidenceIntegrityError,
    prepare_document_chunks,
    reconstruct_document,
)


# ============================================================
# 1. SYNTHETIC BINARY EVIDENCE HELPERS
# ============================================================

def prepare(data):

    metadata = {
        "expected_sha256": hashlib.sha256(
            data
        ).hexdigest(),
        "expected_size": len(data),
    }

    chunks = prepare_document_chunks(
        data,
        **metadata,
    )

    metadata["expected_chunk_count"] = len(chunks)

    return chunks, metadata


def sample():

    data = (
        b"a" * CHUNK_SIZE_BYTES
        + b"b" * 100
    )

    chunks, metadata = prepare(data)

    return data, chunks, metadata


# ============================================================
# 2. EXACT DOCUMENT RECONSTRUCTION
# ============================================================

@pytest.mark.parametrize(
    "size",
    [
        1,
        100,
        CHUNK_SIZE_BYTES - 1,
        CHUNK_SIZE_BYTES,
        CHUNK_SIZE_BYTES + 1,
        CHUNK_SIZE_BYTES * 2,
        MAX_PDF_SIZE_BYTES,
    ],
)
def test_exact_document_reconstruction(size):

    data = b"x" * size

    chunks, metadata = prepare(data)

    assert len(chunks) <= MAX_CHUNKS

    assert all(
        chunk["size_bytes"] <= CHUNK_SIZE_BYTES
        for chunk in chunks
    )

    restored = reconstruct_document(
        chunks,
        **metadata,
    )

    assert restored == data


def test_unordered_chunks():

    data, chunks, metadata = sample()

    restored = reconstruct_document(
        list(reversed(chunks)),
        **metadata,
    )

    assert restored == data


# ============================================================
# 3. INVALID ORIGINAL DOCUMENT INPUT
# ============================================================

@pytest.mark.parametrize(
    "data",
    [
        None,
        True,
        "",
        bytearray(b"abc"),
        b"",
        b"x" * (MAX_PDF_SIZE_BYTES + 1),
    ],
)
def test_invalid_document_bytes(data):

    with pytest.raises(EvidenceIntegrityError):

        prepare_document_chunks(
            data,
            expected_sha256="a" * 64,
            expected_size=3,
        )


@pytest.mark.parametrize(
    "digest",
    [
        None,
        "",
        "a" * 63,
        "G" * 64,
        "A" * 64,
        "0" * 64,
    ],
)
def test_invalid_document_fingerprint(digest):

    with pytest.raises(EvidenceIntegrityError):

        prepare_document_chunks(
            b"abc",
            expected_sha256=digest,
            expected_size=3,
        )


@pytest.mark.parametrize(
    "size",
    [None, True, 0, -1, 2, 4, "3"],
)
def test_invalid_document_size(size):

    with pytest.raises(EvidenceIntegrityError):

        prepare_document_chunks(
            b"abc",
            expected_sha256=hashlib.sha256(
                b"abc"
            ).hexdigest(),
            expected_size=size,
        )


# ============================================================
# 4. MISSING AND DUPLICATE CHUNKS
# ============================================================

def test_missing_chunk():

    _, chunks, metadata = sample()

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks[:-1],
            **metadata,
        )


def test_duplicate_chunk():

    _, chunks, metadata = sample()

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            [chunks[0], chunks[0]],
            **metadata,
        )


@pytest.mark.parametrize(
    "count",
    [None, True, 0, -1, 1, 3, "2"],
)
def test_invalid_expected_chunk_count(count):

    _, chunks, metadata = sample()

    metadata["expected_chunk_count"] = count

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks,
            **metadata,
        )


# ============================================================
# 5. MALFORMED CHUNK STRUCTURES
# ============================================================

@pytest.mark.parametrize(
    "field,value",
    [
        ("index", -1),
        ("index", 2),
        ("index", True),
        ("index", "0"),
        ("size_bytes", 0),
        ("size_bytes", True),
        ("size_bytes", 1),
        ("data", None),
        ("data", "binary"),
        ("data", b""),
        ("data", bytearray(b"abc")),
    ],
)
def test_malformed_chunk(field, value):

    _, chunks, metadata = sample()

    altered = deepcopy(chunks)

    altered[0][field] = value

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            altered,
            **metadata,
        )


def test_unexpected_chunk_field():

    _, chunks, metadata = sample()

    chunks[0]["unexpected"] = "value"

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks,
            **metadata,
        )


def test_missing_chunk_field():

    _, chunks, metadata = sample()

    del chunks[0]["data"]

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks,
            **metadata,
        )


# ============================================================
# 6. DOCUMENT TAMPERING DETECTION
# ============================================================

def test_modified_binary_payload():

    _, chunks, metadata = sample()

    # Preserve the original size while modifying the content.

    chunks[0]["data"] = (
        b"z" * CHUNK_SIZE_BYTES
    )

    with pytest.raises(
        EvidenceIntegrityError,
        match="fingerprint mismatch",
    ):

        reconstruct_document(
            chunks,
            **metadata,
        )


def test_modified_document_fingerprint():

    _, chunks, metadata = sample()

    metadata["expected_sha256"] = "0" * 64

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks,
            **metadata,
        )


def test_modified_document_size():

    _, chunks, metadata = sample()

    metadata["expected_size"] += 1

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks,
            **metadata,
        )


def test_incorrect_chunk_boundary():

    _, chunks, metadata = sample()

    # Preserve total bytes but alter the chunk boundaries.

    chunks[0]["data"] += b"b"

    chunks[0]["size_bytes"] += 1

    chunks[1]["data"] = chunks[1]["data"][1:]

    chunks[1]["size_bytes"] -= 1

    with pytest.raises(EvidenceIntegrityError):

        reconstruct_document(
            chunks,
            **metadata,
        )
