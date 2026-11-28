"""Individual API authentication for ClaimFlow.

This module integrates server-controlled identity
verification with FastAPI dependency injection.

Authentication establishes who the caller is.
Authorisation determines what that caller may do.

Protected endpoints must enforce both.
"""

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.security.permissions import Role

from app.security.credentials import (
    CredentialConfigurationError,
    authenticate_access_token,
)
from app.security.identity import AuthenticatedIdentity


API_KEY_HEADER = "X-API-Key"

api_identity_header = APIKeyHeader(
    name=API_KEY_HEADER,
    scheme_name="IndividualAccessCredential",
    auto_error=False,
    description="Individual ClaimFlow access credential",
)


def require_api_identity(
    request: Request,
    _documented_key: str | None = Security(api_identity_header),
) -> AuthenticatedIdentity:
    """Authenticate an individual API caller.

    Credentials are accepted exclusively through
    one X-API-Key request header.

    Roles and participant associations originate
    from trusted server configuration.

    No shared development-key fallback is permitted.
    """

    # Inspect all matching headers to reject ambiguous
    # requests containing duplicate credentials.
    supplied_keys = request.headers.getlist(
        API_KEY_HEADER
    )

    if len(supplied_keys) != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    supplied_token = supplied_keys[0]

    try:
        identity = authenticate_access_token(
            supplied_token
        )

    except CredentialConfigurationError:
        # Configuration failures must deny access.
        # Never expose registry contents or secrets.
        raise HTTPException(
            status_code=(
                status.HTTP_503_SERVICE_UNAVAILABLE
            ),
            detail="Authentication service unavailable",
        ) from None

    if identity is None:
        # Use a generic response without revealing
        # whether an actor or credential exists.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    return identity



# ============================================================
# TEMPORARY REVIEWER-ONLY API ACCESS
# ============================================================


def require_reviewer_api_identity(
    identity: AuthenticatedIdentity = Depends(require_api_identity),
) -> AuthenticatedIdentity:
    """Restrict existing unrestricted dataset endpoints.

    Until claim ownership and dedicated role-specific routes
    are implemented, only authenticated reviewers may access
    the existing API operations.

    Never trust a role supplied through request parameters,
    form fields, cookies or custom headers.
    """

    if identity.role is not Role.REVIEWER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reviewer access required",
        )

    return identity
