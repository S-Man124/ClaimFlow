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


def save_results(results: dict) -> dict:
    """Store pipeline results; returns how many records of each kind were saved."""
    db = get_db()

    ops = []
    for f in results.get("findings", []):
        ops.append(("findings", f"{f['line_id']}-{f['rule_id']}", f, True))
    for o in results.get("security_observations", []):
        ops.append(
            ("security_observations", f"{o['line_id']}-{o['observation_type']}", o, False)
        )
    for e in results.get("audit_events", []):
        ops.append(("audit_events", e["event_id"], e, False))

    for i in range(0, len(ops), _MAX_BATCH_WRITES):
        batch = db.batch()
        for collection, doc_id, data, merge in ops[i:i + _MAX_BATCH_WRITES]:
            batch.set(db.collection(collection).document(doc_id), data, merge=merge)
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