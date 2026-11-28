"""Central HTTP access guards for ClaimFlow.

These guards connect authenticated identities, role
permissions and trusted claim ownership to API operations.

Access must be validated before reading protected records,
writing to Firestore or invoking external AI services.
"""

from pathlib import Path

from fastapi import HTTPException

from app.security.authorisation import (
    can_access_claim,
    can_access_dataset,
    can_perform_action,
)

from app.security.claim_ownership import (
    ClaimOwnership,
    OwnershipConfigurationError,
    find_claim_ownership,
)

from app.security.identity import AuthenticatedIdentity

from app.security.permissions import Action


# ============================================================
# 1. ROLE-LEVEL ACCESS
# ============================================================


def require_action_access(
    identity: AuthenticatedIdentity,
    action: Action,
) -> None:
    """Reject operations not granted to the authenticated role."""

    if not can_perform_action(identity, action):
        raise HTTPException(
            status_code=403,
            detail="Access denied",
        )


# ============================================================
# 2. DATASET-LEVEL ACCESS
# ============================================================


def require_dataset_access(
    identity: AuthenticatedIdentity,
    action: Action,
) -> None:
    """Prevent unauthorised access to unrestricted claim data."""

    if not can_access_dataset(identity, action):
        raise HTTPException(
            status_code=403,
            detail="Access denied",
        )


# ============================================================
# 3. CLAIM AND EXPENSE LINE ACCESS
# ============================================================


def require_claim_access(
    identity: AuthenticatedIdentity,
    action: Action,
    *,
    workbook_path: str | Path,
    claim_id: str,
    line_id: str | None = None,
) -> ClaimOwnership:
    """Validate access to a specific claim and optional line.

    Ownership is retrieved exclusively from trusted
    server-side workbook data.

    Unknown and inaccessible claims return identical
    responses to reduce claim enumeration risks.
    """

    # Reject forbidden actions before reading ownership data.
    require_action_access(identity, action)

    try:
        ownership = find_claim_ownership(
            workbook_path,
            claim_id,
        )

    except OwnershipConfigurationError:
        # Fail closed when trusted ownership is unavailable.
        raise HTTPException(
            status_code=503,
            detail="Claim ownership service unavailable",
        ) from None

    if ownership is None:
        raise HTTPException(
            status_code=404,
            detail="Claim not found",
        )

    if not can_access_claim(
        identity,
        action,
        owner_participant_id=ownership.participant_id,
    ):
        raise HTTPException(
            status_code=404,
            detail="Claim not found",
        )

    # When an expense line is supplied, verify that it
    # belongs to the authorised claim.
    if line_id is not None:

        if not ownership.contains_line(line_id):
            raise HTTPException(
                status_code=404,
                detail="Claim not found",
            )

    return ownership
