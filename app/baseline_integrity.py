"""Read-only integrity safeguards for trusted claim baselines.

These functions must execute inside the caller's Firestore
transaction before any transaction writes are scheduled.

Baseline integrity verification never authorises reimbursement.
"""

import hashlib
import json

from google.cloud.firestore_v1.base_query import FieldFilter


# ============================================================
# 1. DOMAIN EXCEPTION
# ============================================================

class BaselineIntegrityError(RuntimeError):
    """Stored baseline records fail integrity verification."""


# ============================================================
# 2. CANONICAL RECORD FINGERPRINT
# ============================================================

def record_fingerprint(record):
    """Generate a deterministic SHA-256 fingerprint.

    The fingerprint includes every field in the original
    scanner audit record, including its identity and timestamp.
    """

    if not isinstance(record, dict):

        raise BaselineIntegrityError(
            "Invalid baseline audit record"
        )

    try:

        canonical = json.dumps(
            record,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

    except (TypeError, ValueError):

        raise BaselineIntegrityError(
            "Invalid baseline audit record"
        ) from None

    return hashlib.sha256(canonical).hexdigest()


# ============================================================
# 3. VERIFY EXPECTED COLLECTION MEMBERSHIP
# ============================================================

def verify_collection_membership(
    transaction,
    db,
    *,
    collection_name,
    claim_id,
    expected_ids,
    require_complete,
):
    """Reject unexpected claim-scoped baseline records.

    During initial baseline creation, expected records may
    be absent.

    Once completed, stored document identities must match
    the trusted inventory exactly.
    """

    if collection_name not in {
        "findings",
        "security_observations",
    }:

        raise BaselineIntegrityError(
            "Unsupported baseline collection"
        )

    if type(require_complete) is not bool:

        raise BaselineIntegrityError(
            "Invalid baseline verification mode"
        )

    expected = set(expected_ids)

    query = db.collection(collection_name).where(
        filter=FieldFilter(
            "claim_id",
            "==",
            claim_id,
        )
    )

    snapshots = list(
        query.stream(transaction=transaction)
    )

    actual = {
        snapshot.id
        for snapshot in snapshots
    }

    # Unexpected records must never be silently ignored.

    if not actual.issubset(expected):

        raise BaselineIntegrityError(
            "Unexpected stored baseline records"
        )

    # Completed baselines require exact membership.

    if require_complete and actual != expected:

        raise BaselineIntegrityError(
            "Completed baseline contains missing records"
        )

    return actual


# ============================================================
# 4. CREATE ORIGINAL SCANNER AUDIT MANIFEST
# ============================================================

def build_audit_manifest(events):
    """Bind original scanner audit identities to fingerprints."""

    if not isinstance(events, list):

        raise BaselineIntegrityError(
            "Invalid baseline audit inventory"
        )

    manifest = {}

    for event in events:

        if not isinstance(event, dict):

            raise BaselineIntegrityError(
                "Invalid baseline audit record"
            )

        event_id = event.get("event_id")

        if (
            not isinstance(event_id, str)
            or not event_id
            or "/" in event_id
            or event_id in {".", ".."}
            or event_id in manifest
        ):

            raise BaselineIntegrityError(
                "Invalid baseline audit identity"
            )

        manifest[event_id] = record_fingerprint(event)

    return manifest


# ============================================================
# 5. VERIFY HISTORICAL SCANNER AUDIT INTEGRITY
# ============================================================

def verify_audit_manifest(
    transaction,
    db,
    *,
    claim_id,
    manifest,
    expected_events,
):
    """Verify original scanner audit records without rewriting.

    Fresh evaluations generate new event IDs and timestamps.

    Therefore, compare historical audit fingerprints against
    the stored manifest, and compare their stable semantic
    fields against the trusted evaluation.
    """

    if (
        not isinstance(manifest, dict)
        or not isinstance(expected_events, list)
        or len(manifest) != len(expected_events)
    ):

        raise BaselineIntegrityError(
            "Incomplete baseline audit manifest"
        )

    def semantic_fields(event):

        return {
            key: event.get(key)
            for key in (
                "claim_id",
                "event_type",
                "actor_id",
                "details",
            )
        }

    expected = [
        semantic_fields(event)
        for event in expected_events
    ]

    for event_id, fingerprint in manifest.items():

        if (
            not isinstance(event_id, str)
            or not event_id
            or "/" in event_id
            or event_id in {".", ".."}
            or not isinstance(fingerprint, str)
            or len(fingerprint) != 64
            or any(
                char not in "0123456789abcdef"
                for char in fingerprint
            )
        ):

            raise BaselineIntegrityError(
                "Invalid baseline audit manifest"
            )

        reference = db.collection(
            "audit_events"
        ).document(event_id)

        snapshot = reference.get(
            transaction=transaction
        )

        if not snapshot.exists:

            raise BaselineIntegrityError(
                "Original scanner audit is missing"
            )

        event = snapshot.to_dict()

        if (
            not isinstance(event, dict)
            or event.get("event_id") != event_id
            or event.get("claim_id") != claim_id
            or record_fingerprint(event) != fingerprint
        ):

            raise BaselineIntegrityError(
                "Original scanner audit integrity failed"
            )

        semantic = semantic_fields(event)

        if semantic not in expected:

            raise BaselineIntegrityError(
                "Scanner audit differs from trusted evaluation"
            )

        expected.remove(semantic)

    if expected:

        raise BaselineIntegrityError(
            "Trusted scanner audit coverage is incomplete"
        )
