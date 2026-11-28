"""Integration tests for ClaimFlow browser authentication.

These tests exercise actual FastAPI routes using synthetic
individual credentials. No external AI requests or production
credentials are required.
"""

import html
import json
import re

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security.browser_session import COOKIE_NAME
from app.security.credentials import digest_access_token


# Synthetic credentials used exclusively for automated tests.
REVIEWER_TOKEN = "a" * 64
SUBMITTER_TOKEN = "b" * 64
ADMIN_TOKEN = "c" * 64
LEGACY_TOKEN = "d" * 64
SECOND_REVIEWER_TOKEN = "f" * 64


@pytest.fixture
def auth_configuration(monkeypatch):
    """Configure isolated, server-controlled test identities."""

    registry = [
        {
            "actor_id": "reviewer-test",
            "role": "reviewer",
            "token_digest": digest_access_token(
                REVIEWER_TOKEN
            ),
        },
        {
            "actor_id": "submitter-test",
            "role": "submitter",
            "participant_id": "P001",
            "token_digest": digest_access_token(
                SUBMITTER_TOKEN
            ),
        },
        {
            "actor_id": "admin-test",
            "role": "admin",
            "token_digest": digest_access_token(
                ADMIN_TOKEN
            ),
        },
        {
            "actor_id": "reviewer-second",
            "role": "reviewer",
            "token_digest": digest_access_token(
                SECOND_REVIEWER_TOKEN
            ),
        },
    ]

    monkeypatch.setenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        json.dumps(registry),
    )

    monkeypatch.setenv(
        "CLAIMFLOW_SESSION_SECRET",
        "e" * 64,
    )

    monkeypatch.setenv(
        "CLAIMFLOW_DEMO_API_KEY",
        LEGACY_TOKEN,
    )

    # Permit HTTP cookies only inside the local test client.
    monkeypatch.setenv(
        "CLAIMFLOW_ALLOW_LOCAL_HTTP",
        "true",
    )

    # Prevent external AI processing during these tests.
    monkeypatch.setenv(
        "CLAIMFLOW_AI_RECEIPT_ENABLED",
        "false",
    )

    return registry


@pytest.fixture
def client(auth_configuration):
    """Create an isolated application test client."""

    with TestClient(app) as test_client:
        yield test_client


def login(client, token=REVIEWER_TOKEN):
    """Authenticate using an individual access credential."""

    return client.post(
        "/login",
        data={"api_key": token},
        follow_redirects=False,
    )


def get_csrf_token(client):
    """Retrieve the session-bound CSRF token."""

    response = client.get("/dashboard")

    assert response.status_code == 200

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        response.text,
    )

    assert match is not None

    return html.unescape(match.group(1))


# ============================================================
# PUBLIC LOGIN AND AUTHENTICATION
# ============================================================


def test_login_page_available(client):
    response = client.get("/login")

    assert response.status_code == 200
    assert "Individual access credential" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_anonymous_dashboard_denied(client):
    assert client.get("/dashboard").status_code == 401


@pytest.mark.parametrize(
    "token",
    [
        LEGACY_TOKEN,
        "invalid-token",
        "z" * 64,
    ],
)
def test_invalid_credentials_denied(client, token):
    response = login(client, token)

    assert response.status_code == 401
    assert COOKIE_NAME not in client.cookies


@pytest.mark.parametrize(
    "token",
    [
        SUBMITTER_TOKEN,
        ADMIN_TOKEN,
    ],
)
def test_non_reviewers_denied_current_dashboard_login(
    client,
    token,
):
    """Temporary policy until dedicated views are available."""

    response = login(client, token)

    assert response.status_code == 403
    assert COOKIE_NAME not in client.cookies


def test_reviewer_login_successful(client):
    response = login(client)

    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"
    assert COOKIE_NAME in client.cookies


# ============================================================
# COOKIE SECURITY
# ============================================================


def test_cookie_security_attributes(client):
    response = login(client)

    cookie = response.headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/" in cookie
    assert "max-age=" in cookie


def test_secure_cookie_enabled_by_default(
    auth_configuration,
    monkeypatch,
):
    monkeypatch.delenv(
        "CLAIMFLOW_ALLOW_LOCAL_HTTP",
        raising=False,
    )

    with TestClient(
        app,
        base_url="https://testserver",
    ) as client:

        response = login(client)

        assert response.status_code == 303

        cookie = response.headers["set-cookie"].lower()

        assert "; secure" in cookie
        assert client.get("/dashboard").status_code == 200


def test_tampered_session_denied(client):
    assert login(client).status_code == 303

    original = client.cookies.get(COOKIE_NAME)

    replacement = "a" if original[0] != "a" else "b"

    tampered = replacement + original[1:]

    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, tampered)

    assert client.get("/dashboard").status_code == 401


# ============================================================
# AUTHENTICATED DASHBOARD
# ============================================================


def test_reviewer_dashboard_available(client):
    assert login(client).status_code == 303

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_dashboard_renders_csrf_token(client):
    assert login(client).status_code == 303

    assert get_csrf_token(client)


# ============================================================
# CSRF AND LOGOUT
# ============================================================


@pytest.mark.parametrize(
    "token",
    [
        "",
        "invalid",
    ],
)
def test_invalid_logout_csrf_denied(client, token):
    assert login(client).status_code == 303

    response = client.post(
        "/logout",
        data={"csrf_token": token},
        follow_redirects=False,
    )

    assert response.status_code == 403

    # A rejected logout must not clear the valid session.
    assert client.get("/dashboard").status_code == 200


def test_valid_logout_clears_browser_session(client):
    assert login(client).status_code == 303

    response = client.post(
        "/logout",
        data={"csrf_token": get_csrf_token(client)},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    assert client.get("/dashboard").status_code == 401


def test_cross_session_csrf_denied(auth_configuration):
    """A token from one session cannot authorise another."""

    with TestClient(app) as first:
        with TestClient(app) as second:

            assert login(first).status_code == 303

            assert login(
                second,
                SECOND_REVIEWER_TOKEN,
            ).status_code == 303

            first_token = get_csrf_token(first)
            second_token = get_csrf_token(second)

            assert first_token != second_token

            response = second.post(
                "/logout",
                data={"csrf_token": first_token},
                follow_redirects=False,
            )

            assert response.status_code == 403
            assert second.get("/dashboard").status_code == 200


# ============================================================
# CONFIGURATION AND CREDENTIAL REVOCATION
# ============================================================


def test_missing_identity_configuration_denied(
    client,
    monkeypatch,
):
    monkeypatch.delenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        raising=False,
    )

    response = login(client)

    assert response.status_code == 503
    assert COOKIE_NAME not in client.cookies


def test_missing_session_secret_denied(
    client,
    monkeypatch,
):
    monkeypatch.delenv(
        "CLAIMFLOW_SESSION_SECRET",
        raising=False,
    )

    response = login(client)

    assert response.status_code == 503
    assert COOKIE_NAME not in client.cookies


def test_revoked_identity_loses_dashboard_access(
    client,
    auth_configuration,
    monkeypatch,
):
    """Removing an actor must invalidate their existing access."""

    assert login(client).status_code == 303
    assert client.get("/dashboard").status_code == 200

    remaining = [
        entry
        for entry in auth_configuration
        if entry["actor_id"] != "reviewer-test"
    ]

    monkeypatch.setenv(
        "CLAIMFLOW_IDENTITIES_JSON",
        json.dumps(remaining),
    )

    assert client.get("/dashboard").status_code == 401


def test_rotated_session_secret_invalidates_old_session(
    client,
    monkeypatch,
):
    assert login(client).status_code == 303

    monkeypatch.setenv(
        "CLAIMFLOW_SESSION_SECRET",
        "9" * 64,
    )

    assert client.get("/dashboard").status_code == 401
