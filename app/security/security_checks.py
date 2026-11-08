
from app.security.document_inspection import inspect_document_text
from app.security.audit import create_audit_event


def check_document_security(
    claim_id: str,
    line_id: str,
    document_file: str,
    document_text: str,
) -> dict:
    """Return security observations and generated audit events."""

    observations = inspect_document_text(
        claim_id=claim_id,
        line_id=line_id,
        document_file=document_file,
        text=document_text,
    )

    audit_events = []

    for observation in observations:
        audit_events.append(
            create_audit_event(
                actor_id="claimflow_security_scanner",
                claim_id=claim_id,
                event_type="SUSPICIOUS_DOCUMENT_DETECTED",
                details={
                    "line_id": line_id,
                    "document_file": document_file,
                    "rule_id": "R7",
                    "observation_type": (
                        observation["observation_type"]
                    ),
                },
            )
        )

    return {
        "observations": observations,
        "audit_events": audit_events,
    }
