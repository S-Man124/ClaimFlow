"""FastAPI integration for individual browser sessions."""

import os

from fastapi import HTTPException, Request

from app.security.credentials import (
    CredentialConfigurationError,
)
from app.security.identity import AuthenticatedIdentity
from app.security.identity_session import (
    SESSION_TTL_SECONDS,
    SessionConfigurationError,
    create_identity_session,
    verify_identity_session,
    create_identity_csrf_token,
    verify_identity_csrf_token,
)
from app.security.permissions import Role


COOKIE_NAME = 'claimflow_demo_session'

SESSION_LIFETIME_SECONDS = SESSION_TTL_SECONDS


def secure_cookie_enabled() -> bool:
    """Require secure cookies unless local HTTP is explicit."""

    return (
        os.getenv("CLAIMFLOW_ALLOW_LOCAL_HTTP", "false")
        != "true"
    )


def create_browser_session(
    identity: AuthenticatedIdentity,
) -> str:
    """Create a session for an authenticated individual."""

    try:
        return create_identity_session(identity)

    except (
        CredentialConfigurationError,
        SessionConfigurationError,
        ValueError,
    ):
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None


def require_browser_session(
    request: Request,
) -> AuthenticatedIdentity:
    """Authenticate the browser using its signed session."""

    session = request.cookies.get(COOKIE_NAME)

    try:
        identity = verify_identity_session(session)

    except (
        CredentialConfigurationError,
        SessionConfigurationError,
    ):
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None

    if identity is None:
        raise HTTPException(
            status_code=401,
            detail="Browser login required",
        )

    return identity


def require_reviewer_session(
    request: Request,
) -> AuthenticatedIdentity:
    """Restrict the existing full-dataset reviewer dashboard."""

    identity = require_browser_session(request)

    # Temporary restrictive policy until participant-specific
    # dashboards and administrator audit views are integrated.
    if identity.role is not Role.REVIEWER:
        raise HTTPException(
            status_code=403,
            detail="Reviewer access required",
        )

    return identity


def create_csrf_token(request: Request) -> str:
    """Create a CSRF token bound to the authenticated session."""

    require_browser_session(request)

    try:
        return create_identity_csrf_token(
            request.cookies[COOKIE_NAME]
        )

    except (
        CredentialConfigurationError,
        SessionConfigurationError,
    ):
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None

    except ValueError:
        raise HTTPException(
            status_code=401,
            detail="Browser login required",
        ) from None


def verify_csrf_token(
    request: Request,
    supplied_token: str,
) -> None:
    """Reject invalid or cross-session CSRF submissions."""

    require_browser_session(request)

    try:
        valid = verify_identity_csrf_token(
            request.cookies.get(COOKIE_NAME),
            supplied_token,
        )

    except (
        CredentialConfigurationError,
        SessionConfigurationError,
    ):
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None

    if not valid:
        raise HTTPException(
            status_code=403,
            detail="Invalid CSRF token",
        )
