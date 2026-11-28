"""Central role and claim ownership authorisation.

Authentication establishes an identity.
Authorisation determines which operations that identity
may perform and which resources it may access.

Ownership must originate from trusted server-side data.
Never accept ownership assertions from a request body.
"""

from app.security.identity import (
    AuthenticatedIdentity,
    validate_identifier,
)

from app.security.permissions import (
    Action,
    Role,
    has_permission,
)


# Operations that must be associated with a specific claim.
CLAIM_ACTIONS = frozenset({
    Action.VIEW,
    Action.UPLOAD,
    Action.CORRECT,
    Action.INSPECT,
    Action.REVIEW,
    Action.APPROVE,
    Action.REJECT,
    Action.VIEW_AUDIT,
})


# Operations that may be performed across the dataset.
DATASET_ACTIONS = frozenset({
    Action.VIEW,
    Action.VIEW_AUDIT,
    Action.LOAD_FINDINGS,
})


def can_perform_action(
    identity: AuthenticatedIdentity,
    action: Action,
) -> bool:
    """Check an authenticated identity against the role matrix.

    This is a role-level check only. Claim-specific operations
    must also pass the resource ownership check.
    """

    if not isinstance(identity, AuthenticatedIdentity):
        return False

    if not isinstance(action, Action):
        return False

    return has_permission(identity.role, action)


def can_access_claim(
    identity: AuthenticatedIdentity,
    action: Action,
    *,
    owner_participant_id: str,
) -> bool:
    """Determine whether an identity may access a specific claim.

    The owner identifier must come from validated server-side
    claim data, not from user-supplied ownership information.
    """

    if not can_perform_action(identity, action):
        return False

    if action not in CLAIM_ACTIONS:
        return False

    # Invalid or missing ownership information must deny
    # access, including access by reviewers and administrators.
    try:
        validate_identifier(
            owner_participant_id,
            "owner_participant_id",
        )

    except (ValueError, TypeError):
        return False

    # Submitters may access only claims belonging to their
    # server-configured participant identity.
    if identity.role is Role.SUBMITTER:
        return (
            identity.participant_id == owner_participant_id
        )

    # Reviewers and administrators may access claims only
    # for actions explicitly granted to their respective roles.
    if identity.role in {Role.REVIEWER, Role.ADMIN}:
        return True

    return False


def can_access_dataset(
    identity: AuthenticatedIdentity,
    action: Action,
) -> bool:
    """Check permission for an unrestricted dataset operation.

    Submitters must never receive unrestricted claim data.
    """

    if not can_perform_action(identity, action):
        return False

    if action not in DATASET_ACTIONS:
        return False

    if identity.role is Role.SUBMITTER:
        return False

    return identity.role in {
        Role.REVIEWER,
        Role.ADMIN,
    }
