
"""Development-only signed browser sessions for ClaimFlow."""

import hashlib
import hmac
import os
import secrets
import time

from fastapi import HTTPException, Request

COOKIE_NAME = "claimflow_demo_session"
SESSION_LIFETIME_SECONDS = 30 * 60


def _sign(value: str, secret: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def create_browser_session() -> str:
    """Create a signed session using the configured demo secret."""
    secret = os.getenv("CLAIMFLOW_DEMO_API_KEY")

    if not secret:
        raise HTTPException(
            status_code=503,
            detail="Demo access is not configured",
        )

    expires_at = str(int(time.time()) + SESSION_LIFETIME_SECONDS)
    nonce = secrets.token_hex(16)
    payload = f"{expires_at}.{nonce}"

    return f"{payload}.{_sign(payload, secret)}"


def require_browser_session(request: Request) -> None:
    """Verify the browser's signed session cookie."""
    secret = os.getenv("CLAIMFLOW_DEMO_API_KEY")
    token = request.cookies.get(COOKIE_NAME)

    if not secret:
        raise HTTPException(
            status_code=503,
            detail="Demo access is not configured",
        )

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Browser login required",
        )

    try:
        expires_at, nonce, signature = token.split(".")
        payload = f"{expires_at}.{nonce}"
        valid_signature = hmac.compare_digest(
            signature,
            _sign(payload, secret),
        )
        not_expired = int(expires_at) > int(time.time())
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="Invalid browser session",
        ) from None

    if not valid_signature or not not_expired:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired browser session",
        )


def create_csrf_token(request: Request) -> str:
    """Generate a CSRF token bound to the current browser session."""

    require_browser_session(request)

    secret = os.getenv("CLAIMFLOW_DEMO_API_KEY")
    session_token = request.cookies[COOKIE_NAME]

    return hmac.new(
        secret.encode("utf-8"),
        f"csrf:{session_token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_csrf_token(
    request: Request,
    submitted_token: str,
) -> None:
    """Reject browser form submissions with invalid CSRF tokens."""

    expected_token = create_csrf_token(request)

    if not submitted_token or not hmac.compare_digest(
        submitted_token,
        expected_token,
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid CSRF token",
        )
