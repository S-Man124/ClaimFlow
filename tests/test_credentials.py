"""Security regression tests for individual credentials.

All credentials used here are synthetic test fixtures.
No live credentials or external services are required.
"""

import hashlib
import json

import pytest

from app.security.credentials import (
    IDENTITIES_ENV,
    CredentialConfigurationError,
    authenticate_access_token,
    digest_access_token,
    find_configured_identity,
    generate_access_token,
    load_credential_registry,
)
from app.security.permissions import Role


# Synthetic credentials used exclusively for tests.
SUBMITTER_TOKEN = "a" * 64
REVIEWER_TOKEN = "b" * 64
ADMIN_TOKEN = "c" * 64


@pytest.fixture
def registry_entries():
    """Return a fresh synthetic identity registry."""

    return [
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


@pytest.fixture
def configured_registry(
    monkeypatch,
    registry_entries,
):
    """Configure synthetic identities for one test."""

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry_entries),
    )

    return registry_entries


# ============================================================
# TOKEN GENERATION AND DIGEST VALIDATION
# ============================================================


def test_generated_token_format():
    """Generated credentials contain 256 random bits."""

    token = generate_access_token()

    assert len(token) == 64
    assert len(bytes.fromhex(token)) == 32
    assert token == token.lower()


def test_generated_tokens_are_distinct():
    """Independently generated tokens should be unique."""

    tokens = {
        generate_access_token()
        for _ in range(20)
    }

    assert len(tokens) == 20


def test_digest_matches_sha256():
    """Credential digests must use SHA-256."""

    expected = hashlib.sha256(
        SUBMITTER_TOKEN.encode("ascii")
    ).hexdigest()

    assert digest_access_token(
        SUBMITTER_TOKEN
    ) == expected


@pytest.mark.parametrize(
    "token",
    [
        None,
        "",
        " ",
        "short",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        " " + SUBMITTER_TOKEN,
        SUBMITTER_TOKEN + "\n",
        123,
        True,
    ],
)
def test_invalid_token_digest_rejected(token):

    with pytest.raises(ValueError):
        digest_access_token(token)


# ============================================================
# SUCCESSFUL INDIVIDUAL AUTHENTICATION
# ============================================================


@pytest.mark.parametrize(
    ("token", "actor_id", "role", "participant_id"),
    [
        (
            SUBMITTER_TOKEN,
            "submitter-001",
            Role.SUBMITTER,
            "P001",
        ),
        (
            REVIEWER_TOKEN,
            "reviewer-001",
            Role.REVIEWER,
            None,
        ),
        (
            ADMIN_TOKEN,
            "admin-001",
            Role.ADMIN,
            None,
        ),
    ],
)
def test_authentication_returns_correct_identity(
    configured_registry,
    token,
    actor_id,
    role,
    participant_id,
):

    identity = authenticate_access_token(token)

    assert identity is not None
    assert identity.actor_id == actor_id
    assert identity.role is role
    assert identity.participant_id == participant_id


@pytest.mark.parametrize(
    "token",
    [
        None,
        "",
        "wrong-key",
        "d" * 64,
        "A" * 64,
        SUBMITTER_TOKEN + " ",
        123,
    ],
)
def test_invalid_credentials_denied(
    configured_registry,
    token,
):

    assert authenticate_access_token(token) is None


def test_shared_demo_key_not_accepted(
    configured_registry,
    monkeypatch,
):
    """Legacy credentials must not bypass the registry."""

    legacy_key = "e" * 64

    monkeypatch.setenv(
        "CLAIMFLOW_DEMO_API_KEY",
        legacy_key,
    )

    assert authenticate_access_token(
        legacy_key
    ) is None


# ============================================================
# REGISTRY CONFIGURATION VALIDATION
# ============================================================


@pytest.mark.parametrize(
    "configuration",
    [
        "",
        " ",
        "{",
        "{}",
        "null",
        "[]",
        "[null]",
        "[123]",
        '[{"actor_id":"a","actor_id":"b"}]',
        "x" * 262145,
    ],
)
def test_invalid_registry_rejected(configuration):

    with pytest.raises(
        CredentialConfigurationError
    ):
        load_credential_registry(configuration)


def test_missing_registry_fails_closed(monkeypatch):

    monkeypatch.delenv(
        IDENTITIES_ENV,
        raising=False,
    )

    with pytest.raises(
        CredentialConfigurationError
    ):
        authenticate_access_token(SUBMITTER_TOKEN)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("actor_id", "../admin"),
        ("role", "superadmin"),
        ("role", None),
        ("participant_id", None),
        ("participant_id", "../P001"),
        ("token_digest", "invalid"),
        ("token_digest", "A" * 64),
        ("token_digest", None),
        ("password", "unexpected-field"),
    ],
)
def test_invalid_identity_configuration(
    registry_entries,
    field,
    value,
):

    registry_entries[0][field] = value

    with pytest.raises(
        CredentialConfigurationError
    ):
        load_credential_registry(
            json.dumps(registry_entries)
        )


@pytest.mark.parametrize(
    "field",
    [
        "actor_id",
        "role",
        "token_digest",
    ],
)
def test_required_registry_field_missing(
    registry_entries,
    field,
):

    del registry_entries[0][field]

    with pytest.raises(
        CredentialConfigurationError
    ):
        load_credential_registry(
            json.dumps(registry_entries)
        )


def test_duplicate_actor_rejected(registry_entries):

    registry_entries[1]["actor_id"] = (
        registry_entries[0]["actor_id"]
    )

    with pytest.raises(
        CredentialConfigurationError
    ):
        load_credential_registry(
            json.dumps(registry_entries)
        )


def test_duplicate_credential_rejected(
    registry_entries,
):

    registry_entries[1]["token_digest"] = (
        registry_entries[0]["token_digest"]
    )

    with pytest.raises(
        CredentialConfigurationError
    ):
        load_credential_registry(
            json.dumps(registry_entries)
        )


def test_registry_error_does_not_expose_configuration():

    marker = "private-configuration-marker"

    with pytest.raises(
        CredentialConfigurationError
    ) as error:
        load_credential_registry(marker)

    assert marker not in str(error.value)


def test_valid_registry_loaded(registry_entries):

    registry = load_credential_registry(
        json.dumps(registry_entries)
    )

    assert isinstance(registry, tuple)
    assert len(registry) == 3


# ============================================================
# TRUSTED IDENTITY LOOKUP AND REVOCATION
# ============================================================


def test_configured_identity_lookup(
    configured_registry,
):

    identity = find_configured_identity(
        "reviewer-001"
    )

    assert identity is not None
    assert identity.role is Role.REVIEWER


def test_unknown_identity_lookup(
    configured_registry,
):

    assert find_configured_identity(
        "unknown-actor"
    ) is None


def test_removed_credential_no_longer_authenticates(
    configured_registry,
    monkeypatch,
):

    assert authenticate_access_token(
        SUBMITTER_TOKEN
    ) is not None

    # Remove the submitter from trusted configuration.
    remaining = configured_registry[1:]

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(remaining),
    )

    assert authenticate_access_token(
        SUBMITTER_TOKEN
    ) is None

    assert find_configured_identity(
        "submitter-001"
    ) is None


def test_rotated_credential_invalidates_old_token(
    configured_registry,
    monkeypatch,
):

    replacement_token = "f" * 64

    configured_registry[0]["token_digest"] = (
        digest_access_token(replacement_token)
    )

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(configured_registry),
    )

    assert authenticate_access_token(
        SUBMITTER_TOKEN
    ) is None

    identity = authenticate_access_token(
        replacement_token
    )

    assert identity is not None
    assert identity.actor_id == "submitter-001"
