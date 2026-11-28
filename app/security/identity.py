"""Authenticated identity model for ClaimFlow.

An identity represents a server-authenticated actor.

Identity objects must only be created from trusted
authentication results or trusted server configuration,
never directly from client-supplied role information.
"""

from dataclasses import dataclass
import re

from app.security.permissions import Role


# Restrict identifiers to predictable, safe characters.
# These identifiers may later appear in audit records
# and database queries.
_IDENTIFIER_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
)


def validate_identifier(value: str, field_name: str) -> str:
    """Validate an identifier without silently modifying it."""

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")

    if _IDENTIFIER_PATTERN.fullmatch(value) is None:
        raise ValueError(f"Invalid {field_name}")

    return value


@dataclass(frozen=True, slots=True)
class AuthenticatedIdentity:
    """Immutable representation of an authenticated actor.

    actor_id:
        Unique server-assigned identity used for auditing.

    role:
        Server-assigned ClaimFlow permission role.

    participant_id:
        Authoritative participant association for submitters.
        Reviewers and administrators do not require one.

    Creating this object does not authenticate a user.
    Authentication must occur before constructing an identity
    for use by protected application endpoints.
    """

    actor_id: str
    role: Role
    participant_id: str | None = None

    def __post_init__(self) -> None:
        """Reject invalid or inconsistent identity definitions."""

        validate_identifier(self.actor_id, "actor_id")

        # Require an explicitly validated Role enum.
        if not isinstance(self.role, Role):
            raise ValueError("Invalid authenticated role")

        if self.role is Role.SUBMITTER:

            # Submitters must be associated with a participant.
            if self.participant_id is None:
                raise ValueError(
                    "Submitter identity requires a participant ID"
                )

            validate_identifier(
                self.participant_id,
                "participant_id",
            )

        elif self.participant_id is not None:

            # Prevent ambiguous role and ownership associations.
            raise ValueError(
                "Only submitter identities may have a participant ID"
            )
