
from datetime import datetime, timezone
from uuid import uuid4


ALLOWED_EVENTS = {
    "CLAIM_UPLOADED",
    "FINDING_CREATED",
    "CORRECTION_SUBMITTED",
    "CLAIM_REVIEWED",
    "CLAIM_APPROVED",
    "CLAIM_REJECTED",
    "SUSPICIOUS_DOCUMENT_DETECTED",
}



def create_audit_event(
    actor_id: str,
    claim_id: str,
    event_type: str,
    details: dict | None = None
) -> dict:
    """Create a validated, structured audit event."""

    if not isinstance(event_type, str):
        raise ValueError("Event type must be a string")

    if event_type not in ALLOWED_EVENTS:
        raise ValueError("Unsupported audit event type")

    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError("A valid actor ID is required")

    if not isinstance(claim_id, str) or not claim_id.strip():
        raise ValueError("A valid claim ID is required")

    if details is not None and not isinstance(details, dict):
        raise ValueError("Audit details must be a dictionary")

    if details is not None and not all(
        isinstance(key, str) for key in details
    ):
        raise ValueError("Audit detail keys must be strings")

    return {
        "event_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor_id": actor_id,
        "claim_id": claim_id,
        "event_type": event_type,
        "details": details.copy() if details is not None else {},
    }

