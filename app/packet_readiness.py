"""Shared display-level readiness checks for reviewer packets.

This module does not approve or reject claims, modify findings,
or write to Firestore.

Transactional decision services remain responsible for complete
financial, evidence and authorisation integrity.
"""

from fastapi import HTTPException

from app.storage import get_db


# ============================================================
# 1. STANDARD RECONCILIATION ERROR
# ============================================================

def reconciliation_error():
    """Return a safe conflict response without internal details."""

    return HTTPException(
        status_code=409,
        detail="Claim workflow requires reconciliation",
        headers={"Cache-Control": "no-store"},
    )


# ============================================================
# 2. READ WORKFLOW METADATA
# ============================================================

def read_packet_workflow(claim_id):
    """Retrieve baseline and finalisation metadata.

    Missing documents are represented by None.

    Existing malformed documents must not be silently treated
    as missing documents.
    """

    db = get_db()

    def read_document(collection):

        snapshot = (
            db.collection(collection)
            .document(claim_id)
            .get()
        )

        if not snapshot.exists:
            return None

        record = snapshot.to_dict()

        if not isinstance(record, dict):
            raise reconciliation_error()

        return record

    return (
        read_document("claim_baselines"),
        read_document("claim_workflows"),
    )


# ============================================================
# 3. PURE WORKFLOW READINESS ASSESSMENT
# ============================================================

def assess_packet_readiness(
    packet,
    ownership,
    baseline,
    guard,
):
    """Determine display readiness from persisted records.

    Return a new dictionary containing readiness fields.

    Never manufacture an approval or rejection. Final outcomes
    must agree with an existing human decision and guard.
    """

    claim_id = packet["claim_id"]

    baseline_ready = (
        isinstance(baseline, dict)
        and baseline.get("schema_version") == 2
        and baseline.get("evaluation_complete") is True
        and baseline.get("claim_id") == claim_id
        and baseline.get("participant_id")
        == ownership.participant_id
        and baseline.get("line_ids")
        == sorted(ownership.line_ids)
    )

    finalised = guard is not None

    decisions = packet["decisions"]

    status = packet["status"]

    # ========================================================
    # 4. FINALISATION GUARD VALIDATION
    # ========================================================

    if finalised:

        if (
            not isinstance(guard, dict)
            or guard.get("claim_id") != claim_id
            or guard.get("finalised") is not True
            or guard.get("outcome")
            not in ("approved", "rejected")
            or not isinstance(
                guard.get("decision_id"), str
            )
            or not guard["decision_id"].strip()
        ):
            raise reconciliation_error()

        # Exactly one persisted human decision must agree
        # with the finalisation guard.

        if len(decisions) != 1:
            raise reconciliation_error()

        decision = decisions[0]

        if (
            not isinstance(decision, dict)
            or decision.get("claim_id") != claim_id
            or decision.get("decision_id")
            != guard["decision_id"]
            or decision.get("outcome")
            != guard["outcome"]
            or decision.get("finalised") is not True
            or decision.get("human_decision") is not True
        ):
            raise reconciliation_error()

        status = guard["outcome"]

    # A decision without its finalisation guard is inconsistent.

    elif decisions:

        raise reconciliation_error()

    # Missing or incomplete baseline is not a clean claim.

    elif not baseline_ready:

        status = "baseline_required"

    return {
        "baseline_ready": baseline_ready,
        "finalised": finalised,
        "status": status,
        "workflow_enabled": (
            baseline_ready and not finalised
        ),
    }


# ============================================================
# 5. SHARED PACKET READINESS ENTRY POINT
# ============================================================

def apply_packet_readiness(packet, ownership):
    """Read persisted metadata and enrich an authorised packet."""

    baseline, guard = read_packet_workflow(
        packet["claim_id"]
    )

    readiness = assess_packet_readiness(
        packet,
        ownership,
        baseline,
        guard,
    )

    return {
        **packet,
        **readiness,
    }
