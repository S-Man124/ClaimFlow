"""Security regression tests for identity-bound sessions.

All credentials and signing secrets are synthetic.
No external services or live credentials are required.
"""

import base64
import json

import pytest

from app.security.credentials import (
    IDENTITIES_ENV,
    authenticate_access_token,
    digest_access_token,
)
from app.security.identity import AuthenticatedIdentity
from app.security.identity_session import (
    SESSION_SECRET_ENV,
    SESSION_TTL_SECONDS,
    SessionConfigurationError,
    create_identity_session,
    verify_identity_session,
    create_identity_csrf_token,
    verify_identity_csrf_token,
)
from app.security.permissions import Role


SUBMITTER_TOKEN = "a" * 64
REVIEWER_TOKEN = "b" * 64
ADMIN_TOKEN = "c" * 64
SIGNING_SECRET = "d" * 64

CLOCK = "app.security.identity_session.time.time"


@pytest.fixture
def registry(monkeypatch):
    """Configure isolated synthetic identities."""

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
        SESSION_SECRET_ENV,
        SIGNING_SECRET,
    )

    monkeypatch.delenv(
        "CLAIMFLOW_DEMO_API_KEY",
        raising=False,
    )

    return entries


@pytest.fixture
def submitter(registry):
    """Return an independently authenticated submitter."""

    return authenticate_access_token(SUBMITTER_TOKEN)


@pytest.fixture
def session(submitter):
    """Create a valid synthetic browser session."""

    return create_identity_session(submitter)


# ============================================================
# AUTHENTICATED SESSION CREATION
# ============================================================


@pytest.mark.parametrize(
    ("token", "role"),
    [
        (SUBMITTER_TOKEN, Role.SUBMITTER),
        (REVIEWER_TOKEN, Role.REVIEWER),
        (ADMIN_TOKEN, Role.ADMIN),
    ],
)
def test_session_preserves_authenticated_identity(
    registry,
    token,
    role,
):
    identity = authenticate_access_token(token)

    session = create_identity_session(identity)

    verified = verify_identity_session(session)

    assert verified == identity
    assert verified.role is role


def test_independent_sessions_are_unique(submitter):

    first = create_identity_session(submitter)
    second = create_identity_session(submitter)

    assert first != second


def test_session_contains_no_raw_credentials(session):

    encoded, _ = session.split(".")

    payload = base64.urlsafe_b64decode(
        encoded + "=" * (-len(encoded) % 4)
    ).decode("utf-8")

    assert SUBMITTER_TOKEN not in payload
    assert SIGNING_SECRET not in payload
    assert digest_access_token(
        SUBMITTER_TOKEN
    ) not in payload


def test_unconfigured_actor_cannot_create_session(registry):

    identity = AuthenticatedIdentity(
        actor_id="unknown-admin",
        role=Role.ADMIN,
    )

    with pytest.raises(ValueError):
        create_identity_session(identity)


def test_mismatched_role_cannot_create_session(registry):

    identity = AuthenticatedIdentity(
        actor_id="submitter-001",
        role=Role.ADMIN,
    )

    with pytest.raises(ValueError):
        create_identity_session(identity)


# ============================================================
# SESSION INTEGRITY AND EXPIRATION
# ============================================================


@pytest.mark.parametrize(
    "invalid_session",
    [
        None,
        "",
        " ",
        "invalid",
        "invalid.signature",
        "a.b.c",
        "a" * 2049,
        123,
        True,
    ],
)
def test_malformed_sessions_denied(
    registry,
    invalid_session,
):
    assert verify_identity_session(
        invalid_session
    ) is None


def test_modified_payload_denied(session):

    encoded, signature = session.split(".")

    replacement = "A" if encoded[0] != "A" else "B"

    tampered = (
        replacement + encoded[1:] + "." + signature
    )

    assert verify_identity_session(tampered) is None


def test_modified_signature_denied(session):

    encoded, signature = session.split(".")

    replacement = "0" if signature[0] != "0" else "1"

    tampered = (
        encoded + "." + replacement + signature[1:]
    )

    assert verify_identity_session(tampered) is None


@pytest.mark.parametrize(
    ("elapsed", "valid"),
    [
        (0, True),
        (1799, True),
        (1800, False),
        (1801, False),
        (-1, False),
    ],
)
def test_session_expiration_boundaries(
    submitter,
    monkeypatch,
    elapsed,
    valid,
):
    monkeypatch.setattr(CLOCK, lambda: 10000)

    session = create_identity_session(submitter)

    monkeypatch.setattr(
        CLOCK,
        lambda: 10000 + elapsed,
    )

    assert (
        verify_identity_session(session) is not None
    ) is valid


def test_session_ttl_is_thirty_minutes():

    assert SESSION_TTL_SECONDS == 1800


# ============================================================
# IDENTITY REVOCATION AND CONFIGURATION CHANGES
# ============================================================


def test_removed_actor_invalidates_session(
    session,
    registry,
    monkeypatch,
):
    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry[1:]),
    )

    assert verify_identity_session(session) is None


def test_rotated_credential_invalidates_session(
    session,
    registry,
    monkeypatch,
):
    registry[0]["token_digest"] = digest_access_token(
        "f" * 64
    )

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry),
    )

    assert verify_identity_session(session) is None


def test_changed_role_invalidates_session(
    session,
    registry,
    monkeypatch,
):
    registry[0]["role"] = "admin"

    del registry[0]["participant_id"]

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry),
    )

    assert verify_identity_session(session) is None


def test_changed_ownership_invalidates_session(
    session,
    registry,
    monkeypatch,
):
    registry[0]["participant_id"] = "P999"

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry),
    )

    assert verify_identity_session(session) is None


def test_rotated_signing_secret_invalidates_session(
    session,
    monkeypatch,
):
    monkeypatch.setenv(
        SESSION_SECRET_ENV,
        "e" * 64,
    )

    assert verify_identity_session(session) is None


# ============================================================
# SESSION SIGNING CONFIGURATION
# ============================================================


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "short",
        "A" * 64,
        "g" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_invalid_signing_secret_rejected(
    submitter,
    monkeypatch,
    secret,
):
    monkeypatch.setenv(
        SESSION_SECRET_ENV,
        secret,
    )

    with pytest.raises(SessionConfigurationError):
        create_identity_session(submitter)


def test_missing_signing_secret_rejected(
    submitter,
    monkeypatch,
):
    monkeypatch.delenv(SESSION_SECRET_ENV)

    with pytest.raises(SessionConfigurationError):
        create_identity_session(submitter)


def test_legacy_key_cannot_be_signing_secret(
    submitter,
    monkeypatch,
):
    monkeypatch.setenv(
        "CLAIMFLOW_DEMO_API_KEY",
        SIGNING_SECRET,
    )

    with pytest.raises(SessionConfigurationError):
        create_identity_session(submitter)


@pytest.mark.parametrize(
    "credential",
    [
        SUBMITTER_TOKEN,
        REVIEWER_TOKEN,
        ADMIN_TOKEN,
    ],
)
def test_access_credential_cannot_be_signing_secret(
    submitter,
    monkeypatch,
    credential,
):
    monkeypatch.setenv(
        SESSION_SECRET_ENV,
        credential,
    )

    with pytest.raises(SessionConfigurationError):
        create_identity_session(submitter)


# ============================================================
# SESSION-BOUND CSRF PROTECTION
# ============================================================


def test_valid_csrf_token_accepted(session):

    token = create_identity_csrf_token(session)

    assert len(token) == 64

    assert verify_identity_csrf_token(
        session,
        token,
    ) is True


@pytest.mark.parametrize(
    "invalid_token",
    [
        None,
        "",
        "invalid",
        "f" * 64,
        "A" * 64,
        123,
    ],
)
def test_invalid_csrf_token_rejected(
    session,
    invalid_token,
):
    assert verify_identity_csrf_token(
        session,
        invalid_token,
    ) is False


def test_csrf_token_cannot_cross_sessions(
    submitter,
):
    first = create_identity_session(submitter)
    second = create_identity_session(submitter)

    token = create_identity_csrf_token(first)

    assert verify_identity_csrf_token(
        second,
        token,
    ) is False


def test_csrf_token_rejected_after_session_expiration(
    submitter,
    monkeypatch,
):
    monkeypatch.setattr(CLOCK, lambda: 10000)

    session = create_identity_session(submitter)

    token = create_identity_csrf_token(session)

    monkeypatch.setattr(
        CLOCK,
        lambda: 10000 + SESSION_TTL_SECONDS,
    )

    assert verify_identity_csrf_token(
        session,
        token,
    ) is False


def test_invalid_session_cannot_create_csrf(registry):

    with pytest.raises(ValueError):
        create_identity_csrf_token("invalid-session")


def test_session_signature_is_not_csrf_token(session):

    _, signature = session.split(".")

    assert verify_identity_csrf_token(
        session,
        signature,
    ) is False


def test_csrf_rejected_after_credential_rotation(
    session,
    registry,
    monkeypatch,
):
    token = create_identity_csrf_token(session)

    registry[0]["token_digest"] = digest_access_token(
        "f" * 64
    )

    monkeypatch.setenv(
        IDENTITIES_ENV,
        json.dumps(registry),
    )

    assert verify_identity_csrf_token(
        session,
        token,
    ) is False
