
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
    """Create a structured audit event."""

    if event_type not in ALLOWED_EVENTS:
        raise ValueError("Unsupported audit event type")

    if not actor_id or not claim_id:
        raise ValueError("Actor and claim IDs are required")

    return {
        "event_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor_id": actor_id,
        "claim_id": claim_id,
        "event_type": event_type,
        "details": details or {}
    }
