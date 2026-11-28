"""HTTP security regression tests for participant corrections."""

import hashlib
import json

from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

from app.main import app

from app.correction_service import (
    CorrectionConflictError,
    CorrectionNotFoundError,
)


# ============================================================
# 1. SYNTHETIC AUTHENTICATION FIXTURES
# ============================================================

OWNER_TOKEN = "a" * 64
OTHER_TOKEN = "b" * 64
REVIEWER_TOKEN = "c" * 64
ADMIN_TOKEN = "d" * 64
LEGACY_TOKEN = "f" * 64

URL = "/api/v1/claims/C05/corrections"

VALID_PAYLOAD = {
    "line_id": "C05-L1",
    "rule_id": "R2",
    "explanation": "Please verify the corrected amount.",
}


def credential(actor_id, role, token, participant_id=None):

    record = {
        "actor_id": actor_id,
        "role": role,
        "token_digest": hashlib.sha256(
            token.encode("ascii")
        ).hexdigest(),
    }

    if participant_id is not None:

        record["participant_id"] = participant_id

    return record


@pytest.fixture
def client(monkeypatch):

    registry = [
        credential(
            "participant-owner",
            "submitter",
            OWNER_TOKEN,
            "P-1005",
        ),
        credential(
            "other-participant",
            "submitter",
            OTHER_TOKEN,
            "P-1006",
        ),
        credential(
            "reviewer-one",
            "reviewer",
            REVIEWER_TOKEN,
        ),
        credential(
            "administrator-one",
            "admin",
            ADMIN_TOKEN,
        ),
    ]

    monkeypatch.setenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        json.dumps(registry),
    )

    monkeypatch.setenv(
        "CLAIMFLOW_DEMO_API_KEY",
        LEGACY_TOKEN,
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


def headers(token):

    return (
        {"X-API-Key": token}
        if token is not None
        else {}
    )


# ============================================================
# 2. AUTHENTICATION AND ROLE PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "token,expected_status",
    [
        (None, 401),
        ("invalid-token", 401),
        (LEGACY_TOKEN, 401),
        (OTHER_TOKEN, 404),
        (REVIEWER_TOKEN, 403),
        (ADMIN_TOKEN, 403),
    ],
)
def test_unauthorised_correction(
    client,
    token,
    expected_status,
):

    with patch(
        "app.findings_api.submit_correction"
    ) as service:

        response = client.post(
            URL,
            json=VALID_PAYLOAD,
            headers=headers(token),
        )

        assert response.status_code == expected_status

        service.assert_not_called()


# ============================================================
# 3. CLAIM AND EXPENSE LINE OWNERSHIP
# ============================================================

@pytest.mark.parametrize(
    "claim_id,line_id",
    [
        ("C06", "C06-L1"),
        ("C99", "C99-L1"),
        ("C05", "C06-L1"),
        ("C05", "C05-L99"),
    ],
)
def test_claim_and_line_ownership(
    client,
    claim_id,
    line_id,
):

    payload = dict(
        VALID_PAYLOAD,
        line_id=line_id,
    )

    with patch(
        "app.findings_api.submit_correction"
    ) as service:

        response = client.post(
            f"/api/v1/claims/{claim_id}/corrections",
            json=payload,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == 404

        assert response.json()["detail"] == (
            "Claim not found"
        )

        service.assert_not_called()


# ============================================================
# 4. STRICT REQUEST VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "field,value",
    [
        ("line_id", ""),
        ("line_id", "../C05-L1"),
        ("line_id", 123),
        ("line_id", "a" * 101),
        ("rule_id", "R7"),
        ("rule_id", "R99"),
        ("rule_id", None),
        ("explanation", ""),
        ("explanation", "   "),
        ("explanation", True),
        ("explanation", None),
        ("explanation", "a" * 2001),
    ],
)
def test_invalid_request(
    client,
    field,
    value,
):

    payload = dict(VALID_PAYLOAD)

    payload[field] = value

    with patch(
        "app.findings_api.submit_correction"
    ) as service:

        response = client.post(
            URL,
            json=payload,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == 422

        service.assert_not_called()


@pytest.mark.parametrize(
    "field",
    [
        "actor_id",
        "actor_role",
        "participant_id",
        "claim_id",
        "state",
        "decision",
        "correction_id",
        "audit_events",
    ],
)
def test_client_cannot_supply_trusted_fields(
    client,
    field,
):

    payload = dict(VALID_PAYLOAD)

    payload[field] = "spoofed-value"

    with patch(
        "app.findings_api.submit_correction"
    ) as service:

        response = client.post(
            URL,
            json=payload,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == 422

        service.assert_not_called()


@pytest.mark.parametrize(
    "field",
    [
        "line_id",
        "rule_id",
        "explanation",
    ],
)
def test_required_fields(client, field):

    payload = dict(VALID_PAYLOAD)

    payload.pop(field)

    with patch(
        "app.findings_api.submit_correction"
    ) as service:

        response = client.post(
            URL,
            json=payload,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == 422

        service.assert_not_called()


# ============================================================
# 5. SUCCESSFUL CORRECTION AND RESPONSE CONFIDENTIALITY
# ============================================================

@pytest.mark.parametrize(
    "rule_id",
    ["R1", "R2", "R3"],
)
def test_successful_correction(client, rule_id):

    payload = dict(
        VALID_PAYLOAD,
        rule_id=rule_id,
        explanation="  Synthetic correction  ",
    )

    public_result = {
        "correction_id": "CORRECTION-001",
        "claim_id": "C05",
        "line_id": "C05-L1",
        "rule_id": rule_id,
        "state": "correction_submitted",
    }

    stored_result = {
        **public_result,
        "actor_id": "private-actor-marker",
        "participant_id": "P-1005",
        "explanation": "private-explanation-marker",
        "audit_events": ["private-audit-marker"],
    }

    with patch(
        "app.findings_api.submit_correction",
        return_value=stored_result,
    ) as service:

        response = client.post(
            URL,
            json=payload,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == 201

        assert response.json() == public_result

        assert response.headers["Cache-Control"] == (
            "no-store"
        )

        assert response.headers["X-Content-Type-Options"] == (
            "nosniff"
        )

        assert "private-" not in response.text

        service.assert_called_once()

        identity = service.call_args.args[0]

        arguments = service.call_args.kwargs

        assert identity.actor_id == "participant-owner"

        assert identity.participant_id == "P-1005"

        assert identity.role.value == "submitter"

        assert arguments["ownership"].claim_id == "C05"

        assert arguments["ownership"].participant_id == (
            "P-1005"
        )

        assert arguments["line_id"] == "C05-L1"

        assert arguments["rule_id"] == rule_id

        assert arguments["explanation"] == (
            "Synthetic correction"
        )


# ============================================================
# 6. SAFE ERROR RESPONSES
# ============================================================

@pytest.mark.parametrize(
    "exception,expected_status,expected_detail",
    [
        (
            CorrectionNotFoundError("private-storage-marker"),
            404,
            "Finding not found",
        ),
        (
            CorrectionConflictError("private-storage-marker"),
            409,
            "Correction cannot be submitted in the current state",
        ),
        (
            PermissionError("private-storage-marker"),
            403,
            "Access denied",
        ),
        (
            ValueError("private-storage-marker"),
            422,
            "Invalid correction data",
        ),
        (
            RuntimeError("private-storage-marker"),
            500,
            "Unable to submit correction",
        ),
    ],
)
def test_safe_service_error(
    client,
    exception,
    expected_status,
    expected_detail,
):

    with patch(
        "app.findings_api.submit_correction",
        side_effect=exception,
    ):

        response = client.post(
            URL,
            json=VALID_PAYLOAD,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == expected_status

        assert response.json()["detail"] == expected_detail

        assert "private-storage-marker" not in response.text

        assert response.headers["Cache-Control"] == (
            "no-store"
        )


# ============================================================
# 7. FAIL CLOSED WHEN OWNERSHIP DATA IS UNAVAILABLE
# ============================================================

def test_unavailable_ownership_registry(client):

    from app.security.claim_ownership import (
        OwnershipConfigurationError,
    )

    with (
        patch(
            "app.security.access_control.find_claim_ownership",
            side_effect=OwnershipConfigurationError(
                "private-workbook-marker"
            ),
        ),
        patch(
            "app.findings_api.submit_correction"
        ) as service,
    ):

        response = client.post(
            URL,
            json=VALID_PAYLOAD,
            headers=headers(OWNER_TOKEN),
        )

        assert response.status_code == 503

        assert "private-workbook-marker" not in response.text

        service.assert_not_called()
