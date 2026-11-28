"""Read-only validation safeguards for final human decisions.

All database reads must execute within the caller's Firestore
transaction before any writes are scheduled.

Validation never authorises reimbursement by itself.
"""

from google.cloud.firestore_v1.base_query import FieldFilter

from app.baseline_integrity import (
    BaselineIntegrityError,
    verify_audit_manifest,
    verify_collection_membership,
)

from app.baseline_service import (
    BaselineConflictError,
    verify_baseline_fields,
)


# ============================================================
# 1. DOMAIN EXCEPTIONS
# ============================================================

class DecisionConflictError(RuntimeError):
    """Claim does not satisfy final decision requirements."""


# ============================================================
# 2. REQUIRED TRANSACTIONAL RECORD RETRIEVAL
# ============================================================

def read_required_record(
    transaction,
    reference,
    *,
    description,
):
    """Retrieve a required record without creating missing data."""

    snapshot = reference.get(transaction=transaction)

    if not snapshot.exists:

        raise DecisionConflictError(
            f"{description} is unavailable"
        )

    record = snapshot.to_dict()

    if not isinstance(record, dict):

        raise DecisionConflictError(
            f"{description} is invalid"
        )

    return record


# ============================================================
# 3. VERIFY ORIGINAL SCANNER AUDIT MEMBERSHIP
# ============================================================

def verify_scanner_membership(
    transaction,
    db,
    *,
    claim_id,
    manifest,
):
    """Reject unexpected scanner events while preserving human audits."""

    if not isinstance(manifest, dict):

        raise DecisionConflictError(
            "Invalid scanner audit manifest"
        )

    snapshots = db.collection(
        "audit_events"
    ).where(
        filter=FieldFilter(
            "claim_id",
            "==",
            claim_id,
        )
    ).stream(transaction=transaction)

    actual = set()

    for snapshot in snapshots:

        event = snapshot.to_dict()

        if not isinstance(event, dict):

            raise DecisionConflictError(
                "Invalid stored audit record"
            )

        # Scanner events belong to the trusted baseline.
        # Legitimate human workflow events remain independent.

        if (
            event.get("actor_id")
            == "claimflow_security_scanner"
            or event.get("event_type")
            == "SUSPICIOUS_DOCUMENT_DETECTED"
        ):

            actual.add(snapshot.id)

    if actual != set(manifest):

        raise DecisionConflictError(
            "Unexpected or missing scanner audit records"
        )


# ============================================================
# 4. VERIFY COMPLETED TRUSTED BASELINE
# ============================================================

def verify_completed_baseline(
    transaction,
    db,
    *,
    claim,
    dataset_sha256,
):
    """Verify the entire baseline without modifying stored records."""

    claim_id = claim["claim_id"]

    baseline = read_required_record(
        transaction,
        db.collection("claim_baselines").document(claim_id),
        description="Completed claim baseline",
    )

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

    findings = {}

    observations = {}

    try:

        # Verify the completion marker against trusted server data.

        verify_baseline_fields(
            baseline,
            expected_baseline,
        )

        # Completed baselines require exact collection membership.

        verify_collection_membership(
            transaction,
            db,
            collection_name="findings",
            claim_id=claim_id,
            expected_ids=claim["findings"],
            require_complete=True,
        )

        verify_collection_membership(
            transaction,
            db,
            collection_name="security_observations",
            claim_id=claim_id,
            expected_ids=claim["security_observations"],
            require_complete=True,
        )

        # Verify original scanner events and reject extra events.

        manifest = baseline.get("audit_manifest")

        verify_audit_manifest(
            transaction,
            db,
            claim_id=claim_id,
            manifest=manifest,
            expected_events=claim["audit_events"],
        )

        verify_scanner_membership(
            transaction,
            db,
            claim_id=claim_id,
            manifest=manifest,
        )

        # Verify every original financial finding.

        for finding_id, expected in claim["findings"].items():

            record = read_required_record(
                transaction,
                db.collection("findings").document(finding_id),
                description="Financial finding",
            )

            verify_baseline_fields(record, expected)

            state = record.get("state")

            if (
                not isinstance(state, str)
                or state not in {
                    "open",
                    "correction_submitted",
                    "resolved",
                    "waived",
                }
            ):

                raise DecisionConflictError(
                    "Invalid financial finding state"
                )

            findings[finding_id] = record

        # Verify every original security observation.

        for observation_id, expected in (
            claim["security_observations"].items()
        ):

            record = read_required_record(
                transaction,
                db.collection(
                    "security_observations"
                ).document(observation_id),
                description="Security observation",
            )

            verify_baseline_fields(record, expected)

            observations[observation_id] = record

    except (
        BaselineIntegrityError,
        BaselineConflictError,
    ) as error:

        raise DecisionConflictError(
            str(error)
        ) from None

    # Return verified records to the final decision transaction.
    # No database writes have occurred.

    return {
        "baseline": baseline,
        "findings": findings,
        "security_observations": observations,
    }
