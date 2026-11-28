"""Identity-bound browser sessions for ClaimFlow.

Sessions are signed with an independent server secret.
They are bound to the actor's current credential, role,
and participant association.

Session contents are signed, not encrypted. Never place
raw credentials or confidential claim data in a session.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time

from app.security.credentials import (
    CredentialRecord,
    load_credential_registry,
)
from app.security.identity import AuthenticatedIdentity


SESSION_SECRET_ENV = "CLAIMFLOW_SESSION_SECRET"

SESSION_TTL_SECONDS = 1800
MAX_SESSION_LENGTH = 2048

_HEX_PATTERN = re.compile(r"[0-9a-f]{64}")
_PAYLOAD_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


class SessionConfigurationError(RuntimeError):
    """The server session-signing configuration is invalid."""


def _signing_key() -> bytes:
    """Load the independent 256-bit session-signing secret."""

    secret = os.getenv(SESSION_SECRET_ENV, "")

    if _HEX_PATTERN.fullmatch(secret) is None:
        raise SessionConfigurationError(
            "Session signing is unavailable"
        )

    # Prevent reuse of the legacy shared development key.
    legacy_key = os.getenv("CLAIMFLOW_DEMO_API_KEY", "")

    if legacy_key and hmac.compare_digest(
        secret.encode("utf-8"),
        legacy_key.encode("utf-8"),
    ):
        raise SessionConfigurationError(
            "Session signing secret must be independent"
        )

    # Prevent reuse of an individual access credential.
    secret_digest = hashlib.sha256(
        secret.encode("ascii")
    ).hexdigest()

    for record in load_credential_registry():
        if hmac.compare_digest(
            secret_digest,
            record.token_digest,
        ):
            raise SessionConfigurationError(
                "Session signing secret must be independent"
            )

    return bytes.fromhex(secret)


def _mac(
    key: bytes,
    purpose: bytes,
    value: bytes,
) -> str:
    """Create a purpose-specific HMAC-SHA256 signature."""

    return hmac.new(
        key,
        purpose + b"\x00" + value,
        hashlib.sha256,
    ).hexdigest()


def _find_record(
    actor_id: str,
) -> CredentialRecord | None:
    """Resolve an actor using trusted server configuration."""

    for record in load_credential_registry():
        if record.identity.actor_id == actor_id:
            return record

    return None


def _identity_binding(
    key: bytes,
    record: CredentialRecord,
) -> str:
    """Bind a session to the current identity configuration.

    A credential rotation, role change, or ownership change
    produces a different binding and invalidates old sessions.
    """

    identity = record.identity

    data = json.dumps(
        {
            "actor_id": identity.actor_id,
            "role": identity.role.value,
            "participant_id": identity.participant_id,
            "token_digest": record.token_digest,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return _mac(key, b"identity-binding-v1", data)


def create_identity_session(
    identity: AuthenticatedIdentity,
) -> str:
    """Create a session after successful authentication.

    Callers must authenticate the supplied identity first.
    This function is not an authentication mechanism.
    """

    key = _signing_key()

    record = _find_record(identity.actor_id)

    if record is None or record.identity != identity:
        raise ValueError("Identity is not configured")

    issued_at = int(time.time())

    payload = {
        "v": 1,
        "sub": identity.actor_id,
        "iat": issued_at,
        "exp": issued_at + SESSION_TTL_SECONDS,
        "nonce": secrets.token_hex(32),
        "binding": _identity_binding(key, record),
    }

    encoded = base64.urlsafe_b64encode(
        json.dumps(
            payload,
            separators=(",", ":"),
        ).encode("utf-8")
    ).decode("ascii").rstrip("=")

    signature = _mac(
        key,
        b"browser-session-v1",
        encoded.encode("ascii"),
    )

    return f"{encoded}.{signature}"


def verify_identity_session(
    session: str | None,
) -> AuthenticatedIdentity | None:
    """Verify a session and resolve its current identity.

    Invalid or expired sessions return None.
    Invalid server configuration raises a configuration error.
    """

    if (
        not isinstance(session, str)
        or not session
        or len(session) > MAX_SESSION_LENGTH
    ):
        return None

    parts = session.split(".")

    if len(parts) != 2:
        return None

    encoded, signature = parts

    if (
        _PAYLOAD_PATTERN.fullmatch(encoded) is None
        or _HEX_PATTERN.fullmatch(signature) is None
    ):
        return None

    key = _signing_key()

    expected_signature = _mac(
        key,
        b"browser-session-v1",
        encoded.encode("ascii"),
    )

    # Verify authenticity before decoding the payload.
    if not hmac.compare_digest(
        signature,
        expected_signature,
    ):
        return None

    try:
        padding = "=" * (-len(encoded) % 4)

        decoded = base64.b64decode(
            encoded + padding,
            altchars=b"-_",
            validate=True,
        )

        payload = json.loads(decoded)

        if not isinstance(payload, dict):
            return None

        if set(payload) != {
            "v",
            "sub",
            "iat",
            "exp",
            "nonce",
            "binding",
        }:
            return None

        if type(payload["v"]) is not int:
            return None

        if payload["v"] != 1:
            return None

        if not isinstance(payload["sub"], str):
            return None

        issued_at = payload["iat"]
        expires_at = payload["exp"]

        if (
            type(issued_at) is not int
            or type(expires_at) is not int
        ):
            return None

        now = int(time.time())

        # Reject expired, future-dated, and invalid sessions.
        if not issued_at <= now < expires_at:
            return None

        if expires_at - issued_at != SESSION_TTL_SECONDS:
            return None

        for field in ("nonce", "binding"):
            if (
                not isinstance(payload[field], str)
                or _HEX_PATTERN.fullmatch(payload[field])
                is None
            ):
                return None

    except (
        ValueError,
        TypeError,
        UnicodeError,
        RecursionError,
    ):
        return None

    # Resolve the current identity, not a client-supplied role.
    record = _find_record(payload["sub"])

    if record is None:
        return None

    expected_binding = _identity_binding(key, record)

    if not hmac.compare_digest(
        payload["binding"],
        expected_binding,
    ):
        return None

    return record.identity


def create_identity_csrf_token(session: str) -> str:
    """Create a CSRF token bound to a valid browser session."""

    if verify_identity_session(session) is None:
        raise ValueError("Invalid browser session")

    return _mac(
        _signing_key(),
        b"browser-csrf-v1",
        session.encode("ascii"),
    )


def verify_identity_csrf_token(
    session: str | None,
    supplied_token: str | None,
) -> bool:
    """Reject missing, malformed, or mismatched CSRF tokens."""

    if (
        not isinstance(supplied_token, str)
        or _HEX_PATTERN.fullmatch(supplied_token) is None
    ):
        return False

    if verify_identity_session(session) is None:
        return False

    expected_token = _mac(
        _signing_key(),
        b"browser-csrf-v1",
        session.encode("ascii"),
    )

    return hmac.compare_digest(
        supplied_token,
        expected_token,
    )
