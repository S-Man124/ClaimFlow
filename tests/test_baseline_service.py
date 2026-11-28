"""Regression tests for trusted baseline persistence."""

from unittest.mock import Mock, patch

import pytest

from app.config import DATA_FILE

from app.baseline_inventory import build_baseline_inventory

from app.baseline_service import (
    _persist_claim_baseline_body,
    verify_baseline_fields,
    BaselineConflictError,
)

from app.storage import save_results

from app.baseline_integrity import record_fingerprint


# ============================================================
# 1. TRUSTED DATASET INVENTORY
# ============================================================

def test_complete_baseline_inventory():
    """Every claim must have an explicit evaluation inventory."""

    inventory = build_baseline_inventory(DATA_FILE)

    assert inventory["claim_count"] == 10
    assert inventory["line_count"] == 13
    assert inventory["finding_count"] == 9
    assert inventory["security_observation_count"] == 1

    # Clean claims must be represented explicitly.

    for claim_id in ("C01", "C02"):

        claim = inventory["claims"][claim_id]

        assert claim["findings"] == {}
        assert claim["security_observations"] == {}
        assert claim["audit_events"] == []
        assert claim["line_ids"]


def test_security_audit_inventory():
    """Security observations must retain their scanner audit."""

    inventory = build_baseline_inventory(DATA_FILE)

    claim = inventory["claims"]["C10"]

    assert len(claim["audit_events"]) == 1

    event = claim["audit_events"][0]

    assert event["claim_id"] == "C10"

    assert event["event_type"] == (
        "SUSPICIOUS_DOCUMENT_DETECTED"
    )

    assert event["actor_id"] == (
        "claimflow_security_scanner"
    )

    assert event["details"]["rule_id"] == "R7"


# ============================================================
# 2. STRICT BASELINE COMPLETION VERIFICATION
# ============================================================

@pytest.mark.parametrize(
    "existing",
    [
        {},
        {"evaluation_complete": False},
        {"evaluation_complete": 1},
        {"evaluation_complete": "true"},
        None,
    ],
)
def test_invalid_completion_marker(existing):
    """Malformed completion records must fail closed."""

    with pytest.raises(BaselineConflictError):

        verify_baseline_fields(
            existing,
            {"evaluation_complete": True},
        )


def test_valid_completion_marker():
    """A correctly typed completion marker is accepted."""

    verify_baseline_fields(
        {"evaluation_complete": True},
        {"evaluation_complete": True},
    )


# ============================================================
# 3. FINALISED CLAIM PROTECTION
# ============================================================

def test_finalised_claim_cannot_reload_baseline():
    """Baseline loading must not modify finalised claims."""

    inventory = build_baseline_inventory(DATA_FILE)

    transaction = Mock()

    db, references = mock_database()

    # Simulate an existing finalisation guard.

    guard = db.collection(
        "claim_workflows"
    ).document("C05")

    guard.get.return_value.exists = True

    # Create an independent baseline reference.

    baseline = db.collection(
        "claim_baselines"
    ).document("C05")

    # Clear setup calls before executing the service.

    db.reset_mock()

    result = _persist_claim_baseline_body(
        transaction,
        db,
        inventory["claims"]["C05"],
        inventory["dataset_sha256"],
    )

    assert result["status"] == "finalised"

    # The finalisation guard must be checked.

    guard.get.assert_called_once_with(
        transaction=transaction,
    )

    # Finalised claims must not require baseline reads.

    baseline.get.assert_not_called()

    # No financial, security or audit records may be changed.

    transaction.create.assert_not_called()
    transaction.update.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()

    # No additional document references may be constructed.

    assert set(references) == {
        ("claim_workflows", "C05"),
        ("claim_baselines", "C05"),
    }


# ============================================================
# 4. MOCK FIRESTORE DOCUMENT REFERENCES
# ============================================================

def mock_database():
    """Provide independent mock references for each document."""

    db = Mock()

    references = {}

    def collection(name):

        result = Mock()

        def document(identifier):

            key = (name, identifier)

            if key not in references:

                reference = Mock()

                reference.get.return_value.exists = False

                references[key] = reference

            return references[key]

        result.document.side_effect = document

        def where(*, filter):

            query = Mock()

            def stream(*, transaction):

                snapshots = []

                for (collection_name, identifier), reference in (
                    references.items()
                ):

                    if collection_name != name:
                        continue

                    snapshot = reference.get.return_value

                    if not snapshot.exists:
                        continue

                    record = snapshot.to_dict.return_value

                    if not isinstance(record, dict):
                        continue

                    if (
                        record.get(filter.field_path)
                        != filter.value
                    ):
                        continue

                    snapshot.id = identifier

                    snapshots.append(snapshot)

                return iter(snapshots)

            query.stream.side_effect = stream

            return query

        result.where.side_effect = where

        return result

    db.collection.side_effect = collection

    return db, references


# ============================================================
# 5. ATOMIC SECURITY AUDIT PERSISTENCE
# ============================================================

def test_security_audit_and_baseline_created_together():
    """Security audits and completion share one transaction."""

    inventory = build_baseline_inventory(DATA_FILE)

    claim = inventory["claims"]["C10"]

    transaction = Mock()

    db, references = mock_database()

    result = _persist_claim_baseline_body(
        transaction,
        db,
        claim,
        inventory["dataset_sha256"],
    )

    assert result["status"] == "completed"

    event = claim["audit_events"][0]

    transaction.create.assert_any_call(
        references[("audit_events", event["event_id"])],
        event,
    )

    assert transaction.create.call_count == (
        len(claim["findings"])
        + len(claim["security_observations"])
        + len(claim["audit_events"])
        + 1
    )

    # Completion is the final scheduled transaction write.

    final_call = transaction.create.call_args

    assert final_call.args[0] is references[
        ("claim_baselines", "C10")
    ]

    assert final_call.args[1]["evaluation_complete"] is True

    assert final_call.args[1]["schema_version"] == 2

    assert final_call.args[1]["audit_manifest"] == {
        event["event_id"]: record_fingerprint(event),
    }

    transaction.set.assert_not_called()
    transaction.update.assert_not_called()


# ============================================================
# 6. IDEMPOTENT BASELINE RELOAD
# ============================================================

def test_baseline_reload_does_not_duplicate_audit():
    """Reloading a completed baseline must create no new records."""

    inventory = build_baseline_inventory(DATA_FILE)

    claim = inventory["claims"]["C10"]

    transaction = Mock()

    db, references = mock_database()

    _persist_claim_baseline_body(
        transaction,
        db,
        claim,
        inventory["dataset_sha256"],
    )

    # Simulate the successful first transaction.
    # Each created document becomes an existing snapshot.

    for call in transaction.create.call_args_list:

        reference, record = call.args

        reference.get.return_value.exists = True

        reference.get.return_value.to_dict.return_value = (
            record
        )

    transaction.reset_mock()

    # Re-evaluation generates fresh scanner event identifiers.
    # Existing completed baselines must not persist them.

    refreshed = build_baseline_inventory(DATA_FILE)

    result = _persist_claim_baseline_body(
        transaction,
        db,
        refreshed["claims"]["C10"],
        refreshed["dataset_sha256"],
    )

    assert result["status"] == "preserved"

    transaction.create.assert_not_called()
    transaction.update.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


# ============================================================
# 7. MISSING BASELINE RECORD PROTECTION
# ============================================================

def test_completed_baseline_cannot_silently_repair_missing_finding():
    """Missing original evidence must raise a conflict."""

    inventory = build_baseline_inventory(DATA_FILE)

    claim = inventory["claims"]["C05"]

    transaction = Mock()

    db, references = mock_database()

    _persist_claim_baseline_body(
        transaction,
        db,
        claim,
        inventory["dataset_sha256"],
    )

    for call in transaction.create.call_args_list:

        reference, record = call.args

        reference.get.return_value.exists = True

        reference.get.return_value.to_dict.return_value = (
            record
        )

    # Simulate deletion of a trusted financial finding.

    finding = references[("findings", "C05-L1-R2")]

    finding.get.return_value.exists = False

    transaction.reset_mock()

    with pytest.raises(BaselineConflictError):

        _persist_claim_baseline_body(
            transaction,
            db,
            claim,
            inventory["dataset_sha256"],
        )

    transaction.create.assert_not_called()
    transaction.update.assert_not_called()
    transaction.set.assert_not_called()


# ============================================================
# 8. LEGACY BASELINE BYPASS PREVENTION
# ============================================================

@pytest.mark.parametrize(
    "results",
    [
        {"findings": [{"claim_id": "C05"}]},
        {"security_observations": [{"claim_id": "C10"}]},
    ],
)
def test_legacy_storage_cannot_write_baselines(results):
    """Legacy storage must not bypass baseline protection."""

    with patch("app.storage.get_db") as get_db:

        with pytest.raises(ValueError):

            save_results(results)

        get_db.assert_not_called()


# ============================================================
# 9. BASELINE INTEGRITY AND CORRUPTION PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "corruption",
    [
        "unexpected_finding",
        "unexpected_security_observation",
        "missing_finding",
        "missing_security_observation",
        "missing_audit",
        "modified_audit_actor",
        "modified_audit_timestamp",
        "modified_audit_details",
        "missing_manifest",
        "empty_manifest",
        "invalid_manifest_fingerprint",
        "legacy_schema",
        "modified_dataset_fingerprint",
        "modified_participant",
        "modified_finding",
    ],
)
def test_corrupted_baseline_fails_closed(corruption):
    """Corrupted completed baselines must never be repaired silently."""

    from copy import deepcopy

    inventory = build_baseline_inventory(DATA_FILE)

    claim = inventory["claims"]["C10"]

    transaction = Mock()

    db, references = mock_database()

    # Create a valid baseline using the actual transaction body.

    _persist_claim_baseline_body(
        transaction,
        db,
        claim,
        inventory["dataset_sha256"],
    )

    # Simulate a successful Firestore commit.

    for call in transaction.create.call_args_list:

        reference, record = call.args

        reference.get.return_value.exists = True

        reference.get.return_value.to_dict.return_value = (
            deepcopy(record)
        )

    baseline = references[
        ("claim_baselines", "C10")
    ].get.return_value

    finding_id = next(iter(claim["findings"]))

    finding = references[
        ("findings", finding_id)
    ].get.return_value

    observation_id = next(
        iter(claim["security_observations"])
    )

    observation = references[
        ("security_observations", observation_id)
    ].get.return_value

    event_id = claim["audit_events"][0]["event_id"]

    audit = references[
        ("audit_events", event_id)
    ].get.return_value

    marker = baseline.to_dict.return_value

    # --------------------------------------------------------
    # Simulate one independent corruption scenario.
    # --------------------------------------------------------

    if corruption == "unexpected_finding":

        reference = db.collection(
            "findings"
        ).document("unexpected-finding")

        reference.get.return_value.exists = True

        reference.get.return_value.to_dict.return_value = {
            "claim_id": "C10",
        }

    elif corruption == "unexpected_security_observation":

        reference = db.collection(
            "security_observations"
        ).document("unexpected-observation")

        reference.get.return_value.exists = True

        reference.get.return_value.to_dict.return_value = {
            "claim_id": "C10",
        }

    elif corruption == "missing_finding":

        finding.exists = False

    elif corruption == "missing_security_observation":

        observation.exists = False

    elif corruption == "missing_audit":

        audit.exists = False

    elif corruption == "modified_audit_actor":

        audit.to_dict.return_value["actor_id"] = (
            "unauthorised-actor"
        )

    elif corruption == "modified_audit_timestamp":

        audit.to_dict.return_value["timestamp"] = (
            "2020-01-01T00:00:00+00:00"
        )

    elif corruption == "modified_audit_details":

        audit.to_dict.return_value["details"]["rule_id"] = (
            "R1"
        )

    elif corruption == "missing_manifest":

        marker.pop("audit_manifest")

    elif corruption == "empty_manifest":

        marker["audit_manifest"] = {}

    elif corruption == "invalid_manifest_fingerprint":

        marker["audit_manifest"][event_id] = (
            "invalid-fingerprint"
        )

    elif corruption == "legacy_schema":

        marker["schema_version"] = 1

    elif corruption == "modified_dataset_fingerprint":

        marker["dataset_sha256"] = "0" * 64

    elif corruption == "modified_participant":

        marker["participant_id"] = "P-UNAUTHORISED"

    elif corruption == "modified_finding":

        finding.to_dict.return_value["rule_id"] = "R99"

    else:

        pytest.fail("Unsupported corruption scenario")

    # --------------------------------------------------------
    # Re-evaluate using fresh trusted server-side data.
    # --------------------------------------------------------

    transaction.reset_mock()

    refreshed = build_baseline_inventory(DATA_FILE)

    with pytest.raises(BaselineConflictError):

        _persist_claim_baseline_body(
            transaction,
            db,
            refreshed["claims"]["C10"],
            refreshed["dataset_sha256"],
        )

    # Integrity failures must not schedule any writes.

    transaction.create.assert_not_called()
    transaction.update.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


# ============================================================
# 10. LEGACY SCANNER AUDIT PROTECTION
# ============================================================

def test_legacy_scanner_audit_requires_migration():
    """Existing scanner audits must not be silently duplicated."""

    inventory = build_baseline_inventory(DATA_FILE)

    claim = inventory["claims"]["C10"]

    transaction = Mock()

    db, references = mock_database()

    event = claim["audit_events"][0]

    reference = db.collection(
        "audit_events"
    ).document(event["event_id"])

    reference.get.return_value.exists = True

    reference.get.return_value.to_dict.return_value = event

    # An audit exists without a trusted completion marker.

    with pytest.raises(
        BaselineConflictError,
        match="requires migration",
    ):

        _persist_claim_baseline_body(
            transaction,
            db,
            claim,
            inventory["dataset_sha256"],
        )

    transaction.create.assert_not_called()
    transaction.update.assert_not_called()
    transaction.set.assert_not_called()
    transaction.delete.assert_not_called()


# ============================================================
# 11. AUDIT FINGERPRINT VALIDATION
# ============================================================

def test_audit_fingerprint_is_deterministic():
    """Dictionary ordering must not change audit fingerprints."""

    first = {
        "event_id": "test-event",
        "details": {
            "rule_id": "R7",
            "line_id": "C10-L1",
        },
    }

    second = {
        "details": {
            "line_id": "C10-L1",
            "rule_id": "R7",
        },
        "event_id": "test-event",
    }

    assert record_fingerprint(first) == (
        record_fingerprint(second)
    )

    assert len(record_fingerprint(first)) == 64


def test_audit_fingerprint_detects_modified_content():
    """Changing audit content must change its fingerprint."""

    first = {
        "event_id": "test-event",
        "actor_id": "claimflow_security_scanner",
    }

    second = dict(
        first,
        actor_id="modified-actor",
    )

    assert record_fingerprint(first) != (
        record_fingerprint(second)
    )


@pytest.mark.parametrize(
    "record",
    [
        None,
        [],
        "invalid",
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": object()},
    ],
)
def test_invalid_audit_fingerprint_input(record):
    """Malformed audit records must fail closed."""

    from app.baseline_integrity import BaselineIntegrityError

    with pytest.raises(BaselineIntegrityError):

        record_fingerprint(record)
