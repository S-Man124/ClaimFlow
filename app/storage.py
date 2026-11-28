"""Firestore storage layer for ClaimFlow.

Uses the Firestore emulator automatically when FIRESTORE_EMULATOR_HOST is set —
the google-cloud-firestore client honors that variable internally, so no
explicit handling is needed here. Callers should set it for local runs.
"""

import os
import threading

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

_client = None
_lock = threading.Lock()

# Firestore caps a single batch at 500 writes; chunk larger loads.
_MAX_BATCH_WRITES = 500


def get_db():
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = firestore.Client(
                    project=os.getenv("GOOGLE_CLOUD_PROJECT", "floci-local")
                )
    return _client


# ============================================================
# TRANSACTIONAL FINDING BASELINE PROTECTION
# ============================================================

def _create_finding_if_missing_body(
    transaction,
    reference,
    finding,
):
    """Create a baseline finding without overwriting existing evidence.

    Firestore retries the transaction if a concurrent operation
    changes the document before the transaction commits.
    """

    snapshot = reference.get(transaction=transaction)

    if snapshot.exists:

        # Existing findings may contain participant corrections,
        # reviewer decisions and other workflow metadata.
        # Preserve the entire existing record.

        existing = snapshot.to_dict()

        # Reject unexpected document identifier collisions.

        for field in ("claim_id", "line_id", "rule_id"):

            if existing.get(field) != finding.get(field):
                raise ValueError("Finding identity conflict")

        return False

    # New findings always begin in the open state.
    # Incoming pipeline data cannot choose a workflow state.

    baseline = dict(finding)
    baseline["state"] = "open"

    transaction.create(reference, baseline)

    return True


# Apply Firestore transaction management separately from
# the business logic so unit tests can exercise the same
# implementation without depending on private SDK attributes.

_create_finding_if_missing = firestore.transactional(
    _create_finding_if_missing_body
)


def save_results(results: dict) -> dict:
    """Process pipeline records while preserving existing findings.

    Returned counts represent processed input records,
    not exclusively newly created documents.
    """
    # Legacy callers may persist audit-only records.
    # Financial findings and security observations must use
    # the trusted transactional baseline service.

    if results.get("findings") or results.get("security_observations"):

        raise ValueError(
            "Baseline records require the trusted baseline service"
        )

    db = get_db()

    # Persist findings using create-if-missing transactions.
    # Never merge the original dataset into an existing finding.

    for finding in results.get("findings", []):

        finding_id = (
            f"{finding['line_id']}-{finding['rule_id']}"
        )

        reference = (
            db.collection("findings").document(finding_id)
        )

        _create_finding_if_missing(
            db.transaction(),
            reference,
            finding,
        )

    # Security observations and audit events retain their
    # existing batch persistence behaviour.

    ops = []
    for o in results.get("security_observations", []):
        ops.append(
            ("security_observations", f"{o['line_id']}-{o['observation_type']}", o, False)
        )
    for e in results.get("audit_events", []):
        ops.append(("audit_events", e["event_id"], e, False))

    for i in range(0, len(ops), _MAX_BATCH_WRITES):
        batch = db.batch()
        for collection, doc_id, data, merge in ops[i:i + _MAX_BATCH_WRITES]:

            reference = db.collection(collection).document(doc_id)

            if collection == "audit_events":

                # Audit records are append-only through this storage layer.
                # An existing event ID must never be overwritten.
                # Firestore rejects the batch if the document already exists.
                batch.create(reference, data)

            else:

                # Preserve existing findings and security observation
                # behaviour until transactional workflows are introduced.
                batch.set(reference, data, merge=merge)

        batch.commit()

    return {
        "findings": len(results.get("findings", [])),
        "security_observations": len(results.get("security_observations", [])),
        "audit_events": len(results.get("audit_events", [])),
    }


def list_findings(claim_id: str | None = None) -> list[dict]:
    query = get_db().collection("findings")
    if claim_id:
        query = query.where(filter=FieldFilter("claim_id", "==", claim_id))
    findings = []
    for doc in query.stream():
        item = doc.to_dict()
        item.setdefault("state", "open")
        findings.append(item)
    return findings


def list_by_claim(collection: str, claim_id: str) -> list[dict]:
    query = get_db().collection(collection).where(
        filter=FieldFilter("claim_id", "==", claim_id)
    )
    return [doc.to_dict() for doc in query.stream()]
