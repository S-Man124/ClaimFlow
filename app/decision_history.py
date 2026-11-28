"""Preserve claim workflow history during final human assessment.

All reads occur inside the caller's Firestore transaction.
Historical corrections remain visible even when unsuccessful.
"""

from google.cloud.firestore_v1.base_query import FieldFilter

from app.baseline_integrity import (
    BaselineIntegrityError,
    record_fingerprint,
)

from app.decision_validation import DecisionConflictError


# ============================================================
# 1. READ CLAIM-SCOPED WORKFLOW HISTORY
# ============================================================

def read_claim_history(transaction, db, *, claim):

    history = {}

    claim_id = claim["claim_id"]

    for collection_name in (
        "corrections",
        "finding_reviews",
        "audit_events",
        "replacement_evidence",
    ):

        records = {}

        snapshots = db.collection(
            collection_name
        ).where(
            filter=FieldFilter(
                "claim_id",
                "==",
                claim_id,
            )
        ).stream(transaction=transaction)

        for snapshot in snapshots:

            record = snapshot.to_dict()

            if (
                not isinstance(record, dict)
                or record.get("claim_id") != claim_id
            ):

                raise DecisionConflictError(
                    "Invalid claim workflow history"
                )

            if collection_name != "audit_events":

                if (
                    record.get("participant_id")
                    != claim["participant_id"]
                    or record.get("line_id")
                    not in claim["line_ids"]
                ):

                    raise DecisionConflictError(
                        "Workflow history ownership mismatch"
                    )

                identity_field = {
                    "corrections": "correction_id",
                    "finding_reviews": "review_id",
                    "replacement_evidence": "evidence_id",
                }[collection_name]

                if record.get(identity_field) != snapshot.id:

                    raise DecisionConflictError(
                        "Workflow history identity mismatch"
                    )

            elif record.get("event_id") != snapshot.id:

                raise DecisionConflictError(
                    "Audit history identity mismatch"
                )

            records[snapshot.id] = record

        history[collection_name] = records

    return history


# ============================================================
# 2. VERIFY HUMAN RESOLUTION AUDIT EVENTS
# ============================================================

def verify_resolution_audits(history, resolutions):
    """Require one matching human audit for each resolved finding."""

    for resolution in resolutions.values():

        review_id = resolution["review_id"]

        review = history["finding_reviews"].get(review_id)

        if review is None:

            raise DecisionConflictError(
                "Human resolution history is missing"
            )

        matches = []

        for event in history["audit_events"].values():

            details = event.get("details")

            if not isinstance(details, dict):
                continue

            if (
                event.get("event_type") == "CLAIM_REVIEWED"
                and details.get("review_id") == review_id
            ):

                matches.append(event)

        if len(matches) != 1:

            raise DecisionConflictError(
                "Missing or duplicate human resolution audit"
            )

        event = matches[0]

        details = event["details"]

        expected = {
            "review_id": review_id,
            "line_id": resolution["line_id"],
            "rule_id": resolution["rule_id"],
            "correction_id": resolution["correction_id"],
            "review_action": "resolve",
            "previous_state": "correction_submitted",
            "new_state": "resolved",
            "justification": review["justification"],
            "assessment_version": resolution[
                "assessment_version"
            ],
            "reviewed_evidence_id": resolution[
                "reviewed_evidence_id"
            ],
            "reviewed_document_sha256": resolution[
                "reviewed_document_sha256"
            ],

            # Verify the correction metadata originally
            # assessed by the authenticated human reviewer.
            "reviewed_correction_sha256": resolution[
                "reviewed_correction_sha256"
            ],

            # Verify the retained evidence metadata
            # originally assessed by the human reviewer.
            "reviewed_evidence_metadata_sha256": resolution[
                "reviewed_evidence_metadata_sha256"
            ],
        }

        if (
            event.get("actor_id") != review["reviewer_id"]
            or event.get("timestamp") != review["reviewed_at"]
            or event.get("actor_role") != "reviewer"
            or any(
                details.get(key) != value
                for key, value in expected.items()
            )
        ):

            raise DecisionConflictError(
                "Human resolution audit mismatch"
            )


# ============================================================
# 3. PRESERVE HISTORICAL HUMAN AND SECURITY FLAGS
# ============================================================

def collect_history_flags(history):

    flags = set()

    for correction_id, correction in (
        history["corrections"].items()
    ):

        recheck = correction.get("recheck")

        # Explanation-only corrections have no document recheck.

        if recheck is None:

            if correction.get("evidence_id") is not None:

                raise DecisionConflictError(
                    "Replacement recheck is missing"
                )

            continue

        if not isinstance(recheck, dict):

            raise DecisionConflictError(
                "Invalid historical financial recheck"
            )

        for field in (
            "needs_human_review",
            "security_detected",
        ):

            if type(recheck.get(field)) is not bool:

                raise DecisionConflictError(
                    "Invalid historical review indicators"
                )

        if recheck["needs_human_review"]:

            flags.add(
                f"historical-human-review:{correction_id}"
            )

        if recheck["security_detected"]:

            flags.add(
                f"historical-security:{correction_id}"
            )

    return sorted(flags)


# ============================================================
# 4. BIND HISTORY TO THE CURRENT DECISION VERSION
# ============================================================

def build_history_summary(history):

    try:

        fingerprints = {
            collection_name: {
                identifier: record_fingerprint(record)
                for identifier, record in records.items()
            }
            for collection_name, records in history.items()
        }

    except BaselineIntegrityError:

        raise DecisionConflictError(
            "Invalid workflow history fingerprint"
        ) from None

    return {
        "fingerprints": fingerprints,
        "required_flags": collect_history_flags(history),
    }
