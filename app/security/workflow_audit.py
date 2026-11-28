"""Authenticated audit attribution for human claim workflows.

This module complements automated system-generated audit events.

Callers must obtain identities through the authentication layer
and verify claim ownership before creating workflow audit events.
"""

from copy import deepcopy

from app.security.audit import create_audit_event
from app.security.authorisation import can_perform_action
from app.security.identity import (
    AuthenticatedIdentity,
    validate_identifier,
)
from app.security.permissions import Action


# ============================================================
# 1. HUMAN WORKFLOW EVENT PERMISSIONS
# ============================================================

WORKFLOW_EVENT_ACTIONS = {
    "CLAIM_UPLOADED": Action.UPLOAD,
    "CORRECTION_SUBMITTED": Action.CORRECT,
    "CLAIM_REVIEWED": Action.REVIEW,
    "CLAIM_APPROVED": Action.APPROVE,
    "CLAIM_REJECTED": Action.REJECT,
}


# ============================================================
# 2. SERVER-CONTROLLED AUDIT METADATA
# ============================================================

RESERVED_DETAIL_KEYS = frozenset({
    "actor_id",
    "actor_role",
    "role",
    "participant_id",
    "claim_id",
    "event_id",
    "event_type",
    "timestamp",
})


# ============================================================
# 3. AUTHENTICATED AUDIT FACTORY
# ============================================================

def create_workflow_audit_event(
    identity: AuthenticatedIdentity,
    *,
    claim_id: str,
    event_type: str,
    details: dict | None = None,
) -> dict:
    """Create an audit event attributed to an authenticated actor.

    Role permissions are enforced here as defence in depth.

    Claim ownership must already have been verified by the
    calling workflow service.

    This function constructs an event but does not persist it.
    Persistence belongs inside the business transaction.
    """

    if not isinstance(identity, AuthenticatedIdentity):
        raise ValueError("Authenticated identity required")

    validate_identifier(claim_id, "claim_id")

    if not isinstance(event_type, str):
        raise ValueError("Invalid workflow event")

    action = WORKFLOW_EVENT_ACTIONS.get(event_type)

    if action is None:
        raise ValueError("Unsupported workflow event")

    if not can_perform_action(identity, action):
        raise PermissionError("Workflow action not permitted")

    if details is not None and not isinstance(details, dict):
        raise ValueError("Invalid audit details")

    safe_details = deepcopy(
        details if details is not None else {}
    )

    if not all(
        isinstance(key, str)
        for key in safe_details
    ):
        raise ValueError("Invalid audit detail keys")

    # Prevent caller-supplied metadata from impersonating
    # another actor or overriding authoritative event fields.

    if RESERVED_DETAIL_KEYS.intersection(safe_details):
        raise ValueError("Reserved audit metadata")

    event = create_audit_event(
        actor_id=identity.actor_id,
        claim_id=claim_id,
        event_type=event_type,
        details=safe_details,
    )

    # Derive authoritative attribution exclusively from
    # the authenticated server-side identity.

    event["actor_role"] = identity.role.value

    if identity.participant_id is not None:
        event["participant_id"] = identity.participant_id

    return event
