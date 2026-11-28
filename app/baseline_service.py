"""Transactional baseline persistence for ClaimFlow.

A baseline completion record establishes that all expected
financial findings and security observations were persisted.

Baseline evaluation never authorises reimbursement.
"""

from datetime import datetime, timezone

from google.cloud import firestore

from app.baseline_inventory import build_baseline_inventory
from app.storage import get_db

from app.baseline_integrity import (
    BaselineIntegrityError,
    build_audit_manifest,
    verify_audit_manifest,
    verify_collection_membership,
)


# ============================================================
# 1. DOMAIN EXCEPTIONS
# ============================================================

class BaselineConflictError(RuntimeError):
    """Existing baseline records conflict with trusted data."""


# ============================================================
# 2. VERIFY ORIGINAL BASELINE FIELDS
# ============================================================

def verify_baseline_fields(existing, expected):
    """Verify original fields without overwriting workflow metadata."""

    if not isinstance(existing, dict):
        raise BaselineConflictError("Invalid baseline record")

    for field, value in expected.items():

        if (
            field not in existing
            or type(existing[field]) is not type(value)
            or existing[field] != value
        ):
            raise BaselineConflictError(
                "Stored baseline differs from trusted evaluation"
            )


# ============================================================
# 3. ATOMIC CLAIM BASELINE TRANSACTION
# ============================================================

def _persist_claim_baseline_body(
    transaction,
    db,
    claim,
    dataset_sha256,
):
    """Persist one complete claim baseline atomically."""

    claim_id = claim["claim_id"]

    guard_ref = db.collection(
        "claim_workflows"
    ).document(claim_id)

    baseline_ref = db.collection(
        "claim_baselines"
    ).document(claim_id)

    # --------------------------------------------------------
    # Read the finalisation guard before any database writes.
    # --------------------------------------------------------

    guard = guard_ref.get(transaction=transaction)

    if guard.exists:

        return {
            "claim_id": claim_id,
            "status": "finalised",
            "created_findings": 0,
            "created_security_observations": 0,
        }

    baseline_snapshot = baseline_ref.get(
        transaction=transaction
    )

    # The completion marker contains only trusted server data.

    expected_baseline = {
        "schema_version": 2,
        "claim_id": claim_id,
        "participant_id": claim["participant_id"],
        "dataset_sha256": dataset_sha256,
        "line_ids": sorted(claim["line_ids"]),
        "finding_ids": sorted(claim["findings"]),
        "security_observation_ids": sorted(
            claim["security_observations"]
        ),
        "evaluation_complete": True,
    }

    if baseline_snapshot.exists:

        stored_baseline = baseline_snapshot.to_dict()

        # Reject unsupported or altered completion markers.
        # Version 1 records require a controlled migration.

        verify_baseline_fields(
            stored_baseline,
            expected_baseline,
        )

        audit_manifest = stored_baseline.get(
            "audit_manifest"
        )

    else:

        # New baselines bind the original scanner events
        # to their fingerprints before any writes occur.

        audit_manifest = build_audit_manifest(
            claim["audit_events"]
        )

    # --------------------------------------------------------
    # Verify exact claim-scoped collection membership.
    # All queries execute within the current transaction.
    # --------------------------------------------------------

    try:

        verify_collection_membership(
            transaction,
            db,
            collection_name="findings",
            claim_id=claim_id,
            expected_ids=claim["findings"],
            require_complete=baseline_snapshot.exists,
        )

        verify_collection_membership(
            transaction,
            db,
            collection_name="security_observations",
            claim_id=claim_id,
            expected_ids=claim["security_observations"],
            require_complete=baseline_snapshot.exists,
        )

        if baseline_snapshot.exists:

            # Verify historical scanner events rather than
            # replacing them with newly generated events.

            verify_audit_manifest(
                transaction,
                db,
                claim_id=claim_id,
                manifest=audit_manifest,
                expected_events=claim["audit_events"],
            )

        else:

            # Refuse to silently adopt legacy scanner records.
            # Existing audit history requires controlled migration.

            from google.cloud.firestore_v1.base_query import (
                FieldFilter,
            )

            existing_audits = db.collection(
                "audit_events"
            ).where(
                filter=FieldFilter(
                    "claim_id",
                    "==",
                    claim_id,
                )
            ).stream(transaction=transaction)

            for snapshot in existing_audits:

                event = snapshot.to_dict()

                if (
                    event.get("actor_id")
                    == "claimflow_security_scanner"
                    and event.get("event_type")
                    == "SUSPICIOUS_DOCUMENT_DETECTED"
                ):

                    raise BaselineIntegrityError(
                        "Existing scanner audit requires migration"
                    )

    except BaselineIntegrityError as error:

        raise BaselineConflictError(
            str(error)
        ) from None

    # --------------------------------------------------------
    # Read every expected record before performing writes.
    # --------------------------------------------------------

    pending_findings = []

    pending_security = []

    for finding_id, finding in claim["findings"].items():

        reference = db.collection(
            "findings"
        ).document(finding_id)

        snapshot = reference.get(transaction=transaction)

        if snapshot.exists:

            existing = snapshot.to_dict()

            verify_baseline_fields(existing, finding)

            if existing.get("state") not in {
                "open",
                "correction_submitted",
                "resolved",
                "waived",
            }:
                raise BaselineConflictError(
                    "Invalid finding workflow state"
                )

        else:

            pending_findings.append(
                (reference, dict(finding, state="open"))
            )

    for observation_id, observation in (
        claim["security_observations"].items()
    ):

        reference = db.collection(
            "security_observations"
        ).document(observation_id)

        snapshot = reference.get(transaction=transaction)

        if snapshot.exists:

            verify_baseline_fields(
                snapshot.to_dict(),
                observation,
            )

        else:

            pending_security.append(
                (reference, dict(observation))
            )

    # A completed baseline must not silently repair missing
    # records. Missing evidence requires explicit investigation.

    if baseline_snapshot.exists and (
        pending_findings or pending_security
    ):
        raise BaselineConflictError(
            "Completed baseline contains missing records"
        )

    # --------------------------------------------------------
    # All transaction reads are complete.
    # Persist records and completion marker together.
    # --------------------------------------------------------

    for reference, finding in pending_findings:

        transaction.create(reference, finding)

    for reference, observation in pending_security:

        transaction.create(reference, observation)

    if not baseline_snapshot.exists:

        # Persist scanner audit events in the same transaction
        # as baseline completion. Existing baselines must not
        # generate duplicate security audit events.

        for event in claim["audit_events"]:

            audit_ref = db.collection(
                "audit_events"
            ).document(event["event_id"])

            transaction.create(audit_ref, event)

        transaction.create(
            baseline_ref,
            {
                **expected_baseline,
                "audit_manifest": audit_manifest,
                "evaluated_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            },
        )

    return {
        "claim_id": claim_id,
        "status": (
            "preserved"
            if baseline_snapshot.exists
            else "completed"
        ),
        "created_findings": len(pending_findings),
        "created_security_observations": len(
            pending_security
        ),
    }


# Apply Firestore transaction retries separately so the
# transaction body remains independently testable.

_persist_claim_baseline = firestore.transactional(
    _persist_claim_baseline_body
)


# ============================================================
# 4. TRUSTED DATASET BASELINE SERVICE
# ============================================================

def persist_dataset_baselines(workbook_path):
    """Evaluate and persist all trusted claim baselines.

    Each claim is committed independently and atomically.
    Clean claims receive explicit completion records.
    """

    inventory = build_baseline_inventory(workbook_path)

    db = get_db()

    outcomes = []

    for claim in inventory["claims"].values():

        result = _persist_claim_baseline(
            db.transaction(),
            db,
            claim,
            inventory["dataset_sha256"],
        )

        outcomes.append(result)

    return {
        "dataset_sha256": inventory["dataset_sha256"],
        "claim_count": inventory["claim_count"],
        "line_count": inventory["line_count"],
        "finding_count": inventory["finding_count"],
        "security_observation_count": (
            inventory["security_observation_count"]
        ),
        "completed": sum(
            item["status"] == "completed"
            for item in outcomes
        ),
        "preserved": sum(
            item["status"] == "preserved"
            for item in outcomes
        ),
        "finalised": sum(
            item["status"] == "finalised"
            for item in outcomes
        ),
        "findings": inventory["finding_count"],
        "security_observations": (
            inventory["security_observation_count"]
        ),
        "audit_events": sum(
            len(claim["audit_events"])
            for claim in inventory["claims"].values()
        ),
        "outcomes": outcomes,
    }
