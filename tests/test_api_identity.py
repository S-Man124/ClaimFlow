"""HTTP integration tests for individual API authentication.

These tests exercise FastAPI dependency injection
using an isolated application.

All credentials are synthetic test fixtures.
No external services or live credentials are required.
"""

import json

import pytest

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.security.api_identity import (
    require_api_identity,
)
from app.security.credentials import (
    IDENTITIES_ENV,
    digest_access_token,
)
from app.security.identity import AuthenticatedIdentity


SUBMITTER_TOKEN = "a" * 64
REVIEWER_TOKEN = "b" * 64
ADMIN_TOKEN = "c" * 64
LEGACY_TOKEN = "d" * 64

TEST_ENDPOINT = "/protected"


@pytest.fixture
def registry(monkeypatch):
    """Configure isolated synthetic API identities."""

    entries = [
        {
            "actor_id": "submitter-001",
            "role": "submitter",
            "participant_id": "P001",
            "token_digest": digest_access_token(
                SUBMITTER_TOKEN
            ),
        },
        {
            "actor_id": "reviewer-001",
            "role": "reviewer",
            "token_digest": digest_access_token(
                REVIEWER_TOKEN
            ),
        },
        {
            "actor_id": "admin-001",
            "role": "admin",
            "token_digest": digest_access_token(
                ADMIN_TOKEN
            ),
        },
    ]

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(entries),
    )

    monkeypatch.setenv(
        "CLAIMFLOW_DEMO_API_KEY",
        LEGACY_TOKEN,
    )

    return entries


@pytest.fixture
def client(registry):
    """Create an isolated protected FastAPI endpoint."""

    application = FastAPI()

    @application.get(TEST_ENDPOINT)
    def protected_endpoint(
        identity: AuthenticatedIdentity = Depends(
            require_api_identity
        ),
    ):
        # This endpoint exists only inside the tests.
        return {
            "actor_id": identity.actor_id,
            "role": identity.role.value,
            "participant_id": identity.participant_id,
        }

    with TestClient(application) as test_client:
        yield test_client


# ============================================================
# SUCCESSFUL INDIVIDUAL API AUTHENTICATION
# ============================================================


@pytest.mark.parametrize(
    ("token", "actor_id", "role", "participant_id"),
    [
        (
            SUBMITTER_TOKEN,
            "submitter-001",
            "submitter",
            "P001",
        ),
        (
            REVIEWER_TOKEN,
            "reviewer-001",
            "reviewer",
            None,
        ),
        (
            ADMIN_TOKEN,
            "admin-001",
            "admin",
            None,
        ),
    ],
)
def test_valid_api_identity(
    client,
    token,
    actor_id,
    role,
    participant_id,
):
    response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": token},
    )

    assert response.status_code == 200

    assert response.json() == {
        "actor_id": actor_id,
        "role": role,
        "participant_id": participant_id,
    }


def test_header_name_is_case_insensitive(client):

    response = client.get(
        TEST_ENDPOINT,
        headers={"x-api-key": REVIEWER_TOKEN},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "reviewer"


# ============================================================
# INVALID AND MISSING CREDENTIALS
# ============================================================


def test_missing_api_credential_denied(client):

    response = client.get(TEST_ENDPOINT)

    assert response.status_code == 401

    assert response.json() == {
        "detail": "Authentication required",
    }


@pytest.mark.parametrize(
    "token",
    [
        "",
        "invalid",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        "f" * 64,
        LEGACY_TOKEN,
    ],
)
def test_invalid_api_credential_denied(
    client,
    token,
):
    response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": token},
    )

    assert response.status_code == 401

    assert response.json() == {
        "detail": "Authentication required",
    }


def test_bearer_header_is_not_api_key(client):

    response = client.get(
        TEST_ENDPOINT,
        headers={
            "Authorization": (
                f"Bearer {ADMIN_TOKEN}"
            ),
        },
    )

    assert response.status_code == 401


def test_query_parameter_is_not_api_credential(
    client,
):
    response = client.get(
        TEST_ENDPOINT,
        params={"api_key": ADMIN_TOKEN},
    )

    assert response.status_code == 401


# ============================================================
# AMBIGUOUS CREDENTIAL PROTECTION
# ============================================================


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (SUBMITTER_TOKEN, ADMIN_TOKEN),
        (ADMIN_TOKEN, SUBMITTER_TOKEN),
        (REVIEWER_TOKEN, REVIEWER_TOKEN),
        ("invalid", ADMIN_TOKEN),
        (ADMIN_TOKEN, "invalid"),
    ],
)
def test_duplicate_api_headers_denied(
    client,
    first,
    second,
):
    response = client.get(
        TEST_ENDPOINT,
        headers=[
            ("X-API-Key", first),
            ("x-api-key", second),
        ],
    )

    assert response.status_code == 401


def test_combined_credentials_denied(client):

    response = client.get(
        TEST_ENDPOINT,
        headers={
            "X-API-Key": (
                f"{SUBMITTER_TOKEN},{ADMIN_TOKEN}"
            ),
        },
    )

    assert response.status_code == 401


# ============================================================
# CLIENT-SUPPLIED IDENTITY AND ROLE SPOOFING
# ============================================================


def test_client_headers_cannot_override_role(client):

    response = client.get(
        TEST_ENDPOINT,
        headers={
            "X-API-Key": SUBMITTER_TOKEN,
            "X-Role": "admin",
            "X-Actor-ID": "admin-001",
            "X-Participant-ID": "P999",
        },
    )

    assert response.status_code == 200

    assert response.json() == {
        "actor_id": "submitter-001",
        "role": "submitter",
        "participant_id": "P001",
    }


def test_query_parameters_cannot_override_identity(
    client,
):
    response = client.get(
        TEST_ENDPOINT,
        headers={
            "X-API-Key": SUBMITTER_TOKEN,
        },
        params={
            "role": "admin",
            "actor_id": "admin-001",
            "participant_id": "P999",
        },
    )

    assert response.status_code == 200

    assert response.json() == {
        "actor_id": "submitter-001",
        "role": "submitter",
        "participant_id": "P001",
    }


def test_role_headers_without_credentials_denied(
    client,
):
    response = client.get(
        TEST_ENDPOINT,
        headers={
            "X-Role": "admin",
            "X-Actor-ID": "admin-001",
        },
    )

    assert response.status_code == 401


# ============================================================
# SERVER CONFIGURATION FAIL-CLOSED BEHAVIOUR
# ============================================================


def test_missing_registry_denies_access(
    client,
    monkeypatch,
):
    monkeypatch.delenv(IDENTITIES_ENV)

    response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": ADMIN_TOKEN},
    )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Authentication service unavailable",
    }


@pytest.mark.parametrize(
    "configuration",
    [
        "",
        "{}",
        "[]",
        "invalid-json",
        "private-configuration-marker",
    ],
)
def test_invalid_registry_denies_access(
    client,
    monkeypatch,
    configuration,
):
    monkeypatch.setenv(
        IDENTITIES_ENV,
        configuration,
    )

    response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": ADMIN_TOKEN},
    )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Authentication service unavailable",
    }


# ============================================================
# CREDENTIAL REVOCATION AND ROTATION
# ============================================================


def test_removed_actor_loses_api_access(
    client,
    registry,
    monkeypatch,
):
    before = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": SUBMITTER_TOKEN},
    )

    assert before.status_code == 200

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry[1:]),
    )

    after = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": SUBMITTER_TOKEN},
    )

    assert after.status_code == 401


def test_rotated_api_credential(
    client,
    registry,
    monkeypatch,
):
    replacement = "e" * 64

    registry[0]["token_digest"] = (
        digest_access_token(replacement)
    )

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry),
    )

    old_response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": SUBMITTER_TOKEN},
    )

    new_response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": replacement},
    )

    assert old_response.status_code == 401
    assert new_response.status_code == 200

    assert (
        new_response.json()["actor_id"]
        == "submitter-001"
    )


def test_authentication_errors_do_not_expose_token(
    client,
):
    invalid_token = "f" * 64

    response = client.get(
        TEST_ENDPOINT,
        headers={"X-API-Key": invalid_token},
    )

    assert response.status_code == 401
    assert invalid_token not in response.text
