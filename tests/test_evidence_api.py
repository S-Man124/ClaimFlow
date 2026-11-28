"""HTTP security tests for replacement evidence endpoints."""

import hashlib
import json

from io import BytesIO
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from fastapi import HTTPException
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.main import app

from app.correction_service import (
    CorrectionConflictError,
    CorrectionNotFoundError,
)

from app.evidence_binary import (
    prepare_document_chunks,
    MAX_CHUNKS,
)

from app.receipt_extraction import MAX_PDF_SIZE_BYTES


# ============================================================
# 1. SYNTHETIC AUTHENTICATION AND DOCUMENT FIXTURES
# ============================================================

OWNER_TOKEN = "a" * 64
OTHER_TOKEN = "b" * 64
REVIEWER_TOKEN = "c" * 64
ADMIN_TOKEN = "d" * 64
LEGACY_TOKEN = "f" * 64

UPLOAD_URL = "/api/v1/claims/C05/corrections/evidence"

EVIDENCE_ID = str(uuid4())
CORRECTION_ID = str(uuid4())

DOWNLOAD_URL = (
    f"/api/v1/claims/C05/evidence/{EVIDENCE_ID}"
)

VALID_FIELDS = {
    "line_id": "C05-L1",
    "rule_id": "R2",
    "explanation": "Replacement receipt for verification.",
}


def headers(token):

    if token is None:
        return {}

    return {"X-API-Key": token}


@pytest.fixture
def client(monkeypatch):
    """Use actual authentication with synthetic credentials."""

    identities = []

    for actor, role, token, participant in (
        ("owner", "submitter", OWNER_TOKEN, "P-1005"),
        ("other", "submitter", OTHER_TOKEN, "P-1006"),
        ("reviewer", "reviewer", REVIEWER_TOKEN, None),
        ("admin", "admin", ADMIN_TOKEN, None),
    ):

        record = {
            "actor_id": actor,
            "role": role,
            "token_digest": hashlib.sha256(
                token.encode("ascii")
            ).hexdigest(),
        }

        if participant is not None:
            record["participant_id"] = participant

        identities.append(record)

    monkeypatch.setenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        json.dumps(identities),
    )

    monkeypatch.setenv(
        "CLAIMFLOW_SESSION_SECRET",
        "e" * 64,
    )

    monkeypatch.setenv(
        "CLAIMFLOW_ALLOW_LOCAL_HTTP",
        "true",
    )

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def pdf_bytes():
    """Generate a genuine synthetic PDF receipt."""

    stream = BytesIO()

    document = canvas.Canvas(stream)

    document.drawString(
        50, 750, "Total: USD 900.00"
    )

    document.drawString(
        50, 725, "Receipt date: 2026-10-20"
    )

    document.save()

    return stream.getvalue()


@pytest.fixture
def correction_result():
    """Simulate a successful transactional correction."""

    return {
        "correction_id": CORRECTION_ID,
        "evidence_id": EVIDENCE_ID,
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": "R2",
        "state": "correction_submitted",
        "needs_human_review": False,
        "requires_reviewer_decision": True,
        "recheck": {
            "rule_results": {
                "R1": "pass",
                "R2": "pass",
                "R3": "pass",
            },
            "security_detected": False,
        },
        # Internal data must not appear in public responses.
        "actor_id": "PRIVATE_ACTOR",
        "participant_id": "PRIVATE_PARTICIPANT",
        "audit_events": ["PRIVATE_AUDIT"],
        "document_bytes": "PRIVATE_BINARY",
    }


def upload(
    client,
    pdf_bytes,
    *,
    token=OWNER_TOKEN,
    fields=None,
    filename="replacement.pdf",
    url=UPLOAD_URL,
):
    """Submit a multipart HTTP request."""

    return client.post(
        url,
        headers=headers(token),
        data=VALID_FIELDS if fields is None else fields,
        files={
            "file": (
                filename,
                pdf_bytes,
                "application/pdf",
            )
        },
    )


def assert_private(response):
    """Verify sensitive responses cannot be cached."""

    assert response.headers["cache-control"] == "no-store"

    assert (
        response.headers["x-content-type-options"]
        == "nosniff"
    )


# ============================================================
# 2. UPLOAD AUTHENTICATION AND OWNERSHIP
# ============================================================

@pytest.mark.parametrize(
    "token,expected_status",
    [
        (None, 401),
        ("invalid", 401),
        (LEGACY_TOKEN, 401),
        (OTHER_TOKEN, 404),
        (REVIEWER_TOKEN, 403),
        (ADMIN_TOKEN, 403),
    ],
)
def test_upload_rejects_unauthorised_users(
    client,
    pdf_bytes,
    token,
    expected_status,
):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(
            client,
            pdf_bytes,
            token=token,
        )

    assert response.status_code == expected_status

    service.assert_not_called()


@pytest.mark.parametrize(
    "claim_id",
    ["C06", "UNKNOWN"],
)
def test_upload_rejects_foreign_or_unknown_claim(
    client,
    pdf_bytes,
    claim_id,
):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(
            client,
            pdf_bytes,
            url=(
                f"/api/v1/claims/{claim_id}"
                "/corrections/evidence"
            ),
        )

    assert response.status_code == 404

    service.assert_not_called()


@pytest.mark.parametrize(
    "line_id",
    ["C06-L1", "UNKNOWN"],
)
def test_upload_rejects_foreign_line(
    client,
    pdf_bytes,
    line_id,
):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(
            client,
            pdf_bytes,
            fields={
                **VALID_FIELDS,
                "line_id": line_id,
            },
        )

    assert response.status_code == 404

    service.assert_not_called()


# ============================================================
# 3. MULTIPART VALIDATION AND TRUST BOUNDARIES
# ============================================================

@pytest.mark.parametrize(
    "field,value",
    [
        ("claimed_amount", "1.00"),
        ("claim_currency", "ZAR"),
        ("programme_start", "2020-01-01"),
        ("programme_end", "2030-01-01"),
        ("participant_id", "P-1006"),
        ("actor_id", "admin"),
        ("state", "approved"),
        ("needs_human_review", "false"),
        ("requires_reviewer_decision", "false"),
    ],
)
def test_upload_rejects_client_controlled_metadata(
    client,
    pdf_bytes,
    field,
    value,
):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(
            client,
            pdf_bytes,
            fields={
                **VALID_FIELDS,
                field: value,
            },
        )

    assert response.status_code in (400, 422)

    service.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("line_id", ""),
        ("line_id", "../C05-L1"),
        ("line_id", "x" * 101),
        ("rule_id", "R7"),
        ("rule_id", "R99"),
        ("explanation", ""),
        ("explanation", "   "),
        ("explanation", "x" * 2001),
    ],
)
def test_upload_rejects_invalid_fields(
    client,
    pdf_bytes,
    field,
    value,
):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(
            client,
            pdf_bytes,
            fields={
                **VALID_FIELDS,
                field: value,
            },
        )

    assert response.status_code == 422

    service.assert_not_called()


@pytest.mark.parametrize(
    "missing_field",
    ["line_id", "rule_id", "explanation"],
)
def test_upload_rejects_missing_fields(
    client,
    pdf_bytes,
    missing_field,
):

    fields = dict(VALID_FIELDS)

    fields.pop(missing_field)

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(
            client,
            pdf_bytes,
            fields=fields,
        )

    assert response.status_code == 422

    service.assert_not_called()


@pytest.mark.parametrize(
    "duplicate_field",
    ["line_id", "rule_id", "explanation"],
)
def test_upload_rejects_duplicate_fields(
    client,
    pdf_bytes,
    duplicate_field,
):

    parts = [
        (key, (None, value))
        for key, value in VALID_FIELDS.items()
    ]

    parts.append(
        (duplicate_field, (None, "duplicate"))
    )

    parts.append(
        (
            "file",
            (
                "replacement.pdf",
                pdf_bytes,
                "application/pdf",
            ),
        )
    )

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = client.post(
            UPLOAD_URL,
            headers=headers(OWNER_TOKEN),
            files=parts,
        )

    assert response.status_code in (400, 422)

    service.assert_not_called()


def test_upload_rejects_duplicate_files(
    client,
    pdf_bytes,
):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = client.post(
            UPLOAD_URL,
            headers=headers(OWNER_TOKEN),
            data=VALID_FIELDS,
            files=[
                (
                    "file",
                    ("first.pdf", pdf_bytes, "application/pdf"),
                ),
                (
                    "file",
                    ("second.pdf", pdf_bytes, "application/pdf"),
                ),
            ],
        )

    assert response.status_code in (400, 422)

    service.assert_not_called()


def test_upload_rejects_non_multipart_request(client):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = client.post(
            UPLOAD_URL,
            headers=headers(OWNER_TOKEN),
            json=VALID_FIELDS,
        )

    assert response.status_code == 415

    service.assert_not_called()


def test_upload_rejects_empty_pdf(client):

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(client, b"")

    assert response.status_code == 422

    service.assert_not_called()


@pytest.mark.parametrize(
    "extra_bytes",
    [1, 128 * 1024],
)
def test_upload_enforces_size_limits(
    client,
    extra_bytes,
):

    document = b"x" * (
        MAX_PDF_SIZE_BYTES + extra_bytes
    )

    with patch(
        "app.findings_api.submit_evidence_correction"
    ) as service:

        response = upload(client, document)

    assert response.status_code == 413

    service.assert_not_called()


# ============================================================
# 4. SUCCESSFUL UPLOAD AND SAFE ERROR RESPONSES
# ============================================================

def test_upload_returns_only_permitted_fields(
    client,
    pdf_bytes,
    correction_result,
):

    with patch(
        "app.findings_api.submit_evidence_correction",
        return_value=correction_result,
    ) as service:

        response = upload(client, pdf_bytes)

    assert response.status_code == 201

    assert_private(response)

    result = response.json()

    assert set(result) == {
        "correction_id",
        "evidence_id",
        "claim_id",
        "line_id",
        "rule_id",
        "state",
        "needs_human_review",
        "requires_reviewer_decision",
        "rule_results",
        "security_detected",
    }

    assert result["state"] == "correction_submitted"

    assert result["requires_reviewer_decision"] is True

    assert result["rule_results"] == {
        "R1": "pass",
        "R2": "pass",
        "R3": "pass",
    }

    assert "PRIVATE_" not in response.text

    service.assert_called_once()

    identity = service.call_args.args[0]

    arguments = service.call_args.kwargs

    assert identity.participant_id == "P-1005"

    assert arguments["ownership"].claim_id == "C05"

    assert arguments["line_id"] == "C05-L1"

    assert arguments["document_bytes"] == pdf_bytes

    assert arguments["filename"] == "replacement.pdf"

    assert "claimed_amount" not in arguments

    assert "claim_currency" not in arguments


def test_upload_preserves_security_and_review_flags(
    client,
    pdf_bytes,
    correction_result,
):

    correction_result["needs_human_review"] = True

    correction_result["recheck"]["security_detected"] = True

    correction_result["recheck"]["rule_results"]["R3"] = "fail"

    with patch(
        "app.findings_api.submit_evidence_correction",
        return_value=correction_result,
    ):

        response = upload(client, pdf_bytes)

    assert response.status_code == 201

    result = response.json()

    assert result["needs_human_review"] is True

    assert result["security_detected"] is True

    assert result["rule_results"]["R3"] == "fail"

    assert result["requires_reviewer_decision"] is True

    assert result["state"] == "correction_submitted"


@pytest.mark.parametrize(
    "error,expected_status",
    [
        (CorrectionNotFoundError("PRIVATE_ERROR"), 404),
        (CorrectionConflictError("PRIVATE_ERROR"), 409),
        (PermissionError("PRIVATE_ERROR"), 403),
        (ValueError("PRIVATE_ERROR"), 422),
        (RuntimeError("PRIVATE_ERROR"), 500),
        (
            HTTPException(
                status_code=422,
                detail="Replacement PDF could not be safely processed",
            ),
            422,
        ),
    ],
)
def test_upload_returns_safe_service_errors(
    client,
    pdf_bytes,
    error,
    expected_status,
):

    with patch(
        "app.findings_api.submit_evidence_correction",
        side_effect=error,
    ):

        response = upload(client, pdf_bytes)

    assert response.status_code == expected_status

    assert "PRIVATE_ERROR" not in response.text

    assert_private(response)


# ============================================================
# 5. MOCK FIRESTORE EVIDENCE STORAGE
# ============================================================

@pytest.fixture
def evidence_store(pdf_bytes):
    """Mock storage but use actual binary integrity logic."""

    digest = hashlib.sha256(pdf_bytes).hexdigest()

    chunks = prepare_document_chunks(
        pdf_bytes,
        expected_sha256=digest,
        expected_size=len(pdf_bytes),
    )

    correction = {
        "correction_id": CORRECTION_ID,
        "evidence_id": EVIDENCE_ID,
        "claim_id": "C05",
        "line_id": "C05-L1",
        "participant_id": "P-1005",
        "document_sha256": digest,
        "document_file": "replacement.pdf",
    }

    evidence = {
        **correction,
        "document_size_bytes": len(pdf_bytes),
        "chunk_count": len(chunks),
    }

    db = MagicMock()

    evidence_ref = MagicMock()

    evidence_snapshot = evidence_ref.get.return_value

    evidence_snapshot.exists = True

    evidence_snapshot.to_dict.return_value = evidence

    correction_ref = MagicMock()

    correction_snapshot = correction_ref.get.return_value

    correction_snapshot.exists = True

    correction_snapshot.to_dict.return_value = correction

    db.collection.side_effect = {
        "replacement_evidence": MagicMock(
            document=MagicMock(
                return_value=evidence_ref
            )
        ),
        "corrections": MagicMock(
            document=MagicMock(
                return_value=correction_ref
            )
        ),
    }.__getitem__

    chunk_query = (
        evidence_ref.collection.return_value
        .limit.return_value
    )

    chunk_query.stream.side_effect = lambda: [
        MagicMock(
            to_dict=MagicMock(return_value=chunk)
        )
        for chunk in chunks
    ]

    return {
        "db": db,
        "evidence": evidence,
        "correction": correction,
        "chunks": chunks,
        "evidence_ref": evidence_ref,
        "evidence_snapshot": evidence_snapshot,
        "correction_snapshot": correction_snapshot,
        "chunk_query": chunk_query,
    }


# ============================================================
# 6. DOWNLOAD AUTHENTICATION AND OWNERSHIP
# ============================================================

@pytest.mark.parametrize(
    "token,expected_status",
    [
        (None, 401),
        ("invalid", 401),
        (LEGACY_TOKEN, 401),
        (OTHER_TOKEN, 404),
    ],
)
def test_download_rejects_unauthorised_users(
    client,
    token,
    expected_status,
):

    with patch("app.findings_api.get_db") as database:

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(token),
        )

    assert response.status_code == expected_status

    database.assert_not_called()


@pytest.mark.parametrize(
    "identifier",
    [
        "invalid",
        "1234",
        "00000000-0000-0000-0000-000000000000",
        EVIDENCE_ID.upper(),
    ],
)
def test_download_rejects_invalid_identifiers(
    client,
    identifier,
):

    with patch("app.findings_api.get_db") as database:

        response = client.get(
            f"/api/v1/claims/C05/evidence/{identifier}",
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 404

    database.assert_not_called()


@pytest.mark.parametrize(
    "token",
    [OWNER_TOKEN, REVIEWER_TOKEN, ADMIN_TOKEN],
)
def test_authorised_download_returns_exact_pdf(
    client,
    pdf_bytes,
    evidence_store,
    token,
):

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(token),
        )

    assert response.status_code == 200

    assert response.content == pdf_bytes

    assert response.headers["content-type"] == "application/pdf"

    assert response.headers["content-disposition"] == (
        f'attachment; filename="receipt-{EVIDENCE_ID}.pdf"'
    )

    assert_private(response)

    assert (
        response.headers["content-security-policy"]
        == "default-src 'none'"
    )

    evidence_store[
        "evidence_ref"
    ].collection.return_value.limit.assert_called_once_with(
        MAX_CHUNKS + 1
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_id", "C06"),
        ("participant_id", "P-1006"),
        ("line_id", "C06-L1"),
        ("evidence_id", str(uuid4())),
    ],
)
def test_download_rejects_inconsistent_ownership(
    client,
    evidence_store,
    field,
    value,
):

    evidence_store["evidence"][field] = value

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 404

    evidence_store[
        "evidence_ref"
    ].collection.assert_not_called()


def test_download_rejects_missing_evidence(
    client,
    evidence_store,
):

    evidence_store["evidence_snapshot"].exists = False

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 404

    evidence_store[
        "evidence_ref"
    ].collection.assert_not_called()


# ============================================================
# 7. CORRECTION ASSOCIATION AND BINARY INTEGRITY
# ============================================================

@pytest.mark.parametrize(
    "field",
    [
        "correction_id",
        "evidence_id",
        "claim_id",
        "line_id",
        "participant_id",
        "document_sha256",
        "document_file",
    ],
)
def test_download_rejects_correction_mismatch(
    client,
    evidence_store,
    field,
):

    evidence_store["correction"][field] = "INVALID"

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 500

    assert response.json()["detail"] == (
        "Evidence integrity verification failed"
    )

    assert_private(response)

    evidence_store[
        "evidence_ref"
    ].collection.assert_not_called()


def test_download_rejects_missing_correction(
    client,
    evidence_store,
):

    evidence_store["correction_snapshot"].exists = False

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 500

    evidence_store[
        "evidence_ref"
    ].collection.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("document_size_bytes", 0),
        ("document_size_bytes", True),
        ("document_size_bytes", MAX_PDF_SIZE_BYTES + 1),
        ("chunk_count", 0),
        ("chunk_count", True),
        ("chunk_count", MAX_CHUNKS + 1),
    ],
)
def test_download_rejects_invalid_metadata(
    client,
    evidence_store,
    field,
    value,
):

    evidence_store["evidence"][field] = value

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 500

    evidence_store[
        "evidence_ref"
    ].collection.assert_not_called()


@pytest.mark.parametrize(
    "damage",
    ["modified", "missing", "duplicate", "invalid_index"],
)
def test_download_rejects_corrupted_chunks(
    client,
    evidence_store,
    damage,
):

    chunks = evidence_store["chunks"]

    if damage == "modified":

        original = chunks[0]["data"]

        # Modify one byte without changing the document size.
        chunks[0]["data"] = (
            original[:-1]
            + bytes([original[-1] ^ 1])
        )

    elif damage == "missing":

        chunks.clear()

    elif damage == "duplicate":

        chunks.append(dict(chunks[0]))

    elif damage == "invalid_index":

        chunks[0]["index"] = MAX_CHUNKS + 1

    with patch(
        "app.findings_api.get_db",
        return_value=evidence_store["db"],
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 500

    assert response.json()["detail"] == (
        "Evidence integrity verification failed"
    )

    assert_private(response)

    assert response.headers["content-type"] != "application/pdf"


def test_download_does_not_expose_storage_errors(client):

    with patch(
        "app.findings_api.get_db",
        side_effect=RuntimeError("PRIVATE_DATABASE_ERROR"),
    ):

        response = client.get(
            DOWNLOAD_URL,
            headers=headers(OWNER_TOKEN),
        )

    assert response.status_code == 500

    assert "PRIVATE_DATABASE_ERROR" not in response.text

    assert_private(response)
