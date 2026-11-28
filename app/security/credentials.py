"""Individual credential verification for ClaimFlow.

This module authenticates high-entropy access tokens
against a server-controlled identity registry.

Only SHA-256 credential digests are stored in the
registry. Raw access tokens must never be committed,
logged, or included in audit records.

This mechanism is intended for generated random tokens,
not human-selected passwords.
"""

from dataclasses import dataclass
import hashlib
import json
import os
import re
import secrets

from app.security.identity import AuthenticatedIdentity
from app.security.permissions import Role


IDENTITIES_ENV = "CLAIMFLOW_IDENTITIES_JSON"

# Generated credentials must contain exactly 64
# lowercase hexadecimal characters (256 random bits).
_TOKEN_PATTERN = re.compile(r"[0-9a-f]{64}")

MAX_REGISTRY_SIZE = 262144
MAX_IDENTITIES = 1000


class CredentialConfigurationError(RuntimeError):
    """The server identity registry is unavailable or invalid."""


@dataclass(frozen=True, slots=True)
class CredentialRecord:
    """Server-controlled identity and credential digest."""

    identity: AuthenticatedIdentity
    token_digest: str


def generate_access_token() -> str:
    """Generate a cryptographically secure access token."""

    return secrets.token_hex(32)


def digest_access_token(token: str) -> str:
    """Validate and hash an individual access token."""

    if not isinstance(token, str):
        raise ValueError("Invalid access token")

    if _TOKEN_PATTERN.fullmatch(token) is None:
        raise ValueError("Invalid access token")

    return hashlib.sha256(
        token.encode("ascii")
    ).hexdigest()


def _reject_duplicate_keys(pairs):
    """Reject ambiguous JSON objects with repeated keys."""

    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration field")

        result[key] = value

    return result


def load_credential_registry(
    raw_config: str | None = None,
) -> tuple[CredentialRecord, ...]:
    """Load and validate the trusted server identity registry.

    Invalid configuration fails closed. Configuration
    contents are deliberately excluded from error messages.
    """

    if raw_config is None:
        raw_config = os.getenv(IDENTITIES_ENV)

    if (
        not isinstance(raw_config, str)
        or not raw_config
        or len(raw_config) > MAX_REGISTRY_SIZE
    ):
        raise CredentialConfigurationError(
            "Identity registry is unavailable"
        )

    try:
        entries = json.loads(
            raw_config,
            object_pairs_hook=_reject_duplicate_keys,
        )

        if (
            not isinstance(entries, list)
            or not entries
            or len(entries) > MAX_IDENTITIES
        ):
            raise ValueError("Invalid identity registry")

        records = []
        actor_ids = set()
        token_digests = set()

        required_fields = {
            "actor_id",
            "role",
            "token_digest",
        }

        allowed_fields = required_fields | {
            "participant_id",
        }

        for entry in entries:

            # Reject unknown fields and incomplete records.
            if not isinstance(entry, dict):
                raise ValueError("Invalid identity record")

            fields = set(entry)

            if (
                not required_fields.issubset(fields)
                or not fields.issubset(allowed_fields)
            ):
                raise ValueError("Invalid identity fields")

            # Roles originate exclusively from trusted
            # server configuration.
            identity = AuthenticatedIdentity(
                actor_id=entry["actor_id"],
                role=Role(entry["role"]),
                participant_id=entry.get("participant_id"),
            )

            token_digest = entry["token_digest"]

            if (
                not isinstance(token_digest, str)
                or _TOKEN_PATTERN.fullmatch(token_digest)
                is None
            ):
                raise ValueError("Invalid credential digest")

            if identity.actor_id in actor_ids:
                raise ValueError("Duplicate actor identity")

            if token_digest in token_digests:
                raise ValueError("Duplicate credential digest")

            actor_ids.add(identity.actor_id)
            token_digests.add(token_digest)

            records.append(
                CredentialRecord(
                    identity=identity,
                    token_digest=token_digest,
                )
            )

        return tuple(records)

    except (
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
    ):
        # Never expose configuration contents or raw
        # exception details to an authentication caller.
        raise CredentialConfigurationError(
            "Invalid identity registry configuration"
        ) from None


def authenticate_access_token(
    supplied_token: str | None,
) -> AuthenticatedIdentity | None:
    """Authenticate a credential against the trusted registry.

    Returns None for invalid credentials.

    Raises CredentialConfigurationError when the server
    registry is unavailable or invalid.

    There is deliberately no shared demo-key fallback.
    """

    registry = load_credential_registry()

    try:
        supplied_digest = digest_access_token(
            supplied_token
        )
    except ValueError:
        return None

    matched_identity = None

    # Compare every configured digest instead of returning
    # immediately after the first successful comparison.
    for record in registry:
        if secrets.compare_digest(
            supplied_digest,
            record.token_digest,
        ):
            matched_identity = record.identity

    return matched_identity


def find_configured_identity(
    actor_id: str,
) -> AuthenticatedIdentity | None:
    """Resolve an actor from the current server registry.

    This is not an authentication function.

    It must only be used after verifying an independently
    authenticated credential or signed session.
    """

    registry = load_credential_registry()

    for record in registry:
        if record.identity.actor_id == actor_id:
            return record.identity

    return None
