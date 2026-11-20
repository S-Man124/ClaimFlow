"""Firestore storage layer for ClaimFlow.

Uses the Firestore emulator automatically when FIRESTORE_EMULATOR_HOST is set.
"""

import os

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

_client = None


def get_db():
    global _client
    if _client is None:
        _client = firestore.Client(
            project=os.getenv("GOOGLE_CLOUD_PROJECT", "floci-local")
        )
    return _client


def save_results(results: dict) -> dict:
    """Store pipeline results; returns how many records of each kind were saved."""
    db = get_db()
    batch = db.batch()

    for f in results.get("findings", []):
        doc_id = f"{f['line_id']}-{f['rule_id']}"
        batch.set(db.collection("findings").document(doc_id), f, merge=True)

    for o in results.get("security_observations", []):
        doc_id = f"{o['line_id']}-{o['observation_type']}"
        batch.set(db.collection("security_observations").document(doc_id), o)

    for e in results.get("audit_events", []):
        batch.set(db.collection("audit_events").document(e["event_id"]), e)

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
    from google.cloud.firestore_v1.base_query import FieldFilter

    query = get_db().collection(collection).where(
        filter=FieldFilter("claim_id", "==", claim_id)
    )
    return [doc.to_dict() for doc in query.stream()]
