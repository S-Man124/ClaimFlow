"""Regression tests for authenticated workflow audit attribution."""

from datetime import datetime
from unittest.mock import patch
from uuid import UUID

import pytest

from app.security.identity import AuthenticatedIdentity
from app.security.permissions import Role
from app.security.workflow_audit import (
    create_workflow_audit_event,
    RESERVED_DETAIL_KEYS,
)
from app.storage import save_results


# ============================================================
# 1. SYNTHETIC AUTHENTICATED IDENTITIES
# ============================================================

IDENTITIES = {
    Role.SUBMITTER: AuthenticatedIdentity(
        actor_id="participant-one",
        role=Role.SUBMITTER,
        participant_id="P-1001",
    ),
    Role.REVIEWER: AuthenticatedIdentity(
        actor_id="reviewer-one",
        role=Role.REVIEWER,
    ),
    Role.ADMIN: AuthenticatedIdentity(
        actor_id="administrator-one",
        role=Role.ADMIN,
    ),
}

EVENTS = [
    "CLAIM_UPLOADED",
    "CORRECTION_SUBMITTED",
    "CLAIM_REVIEWED",
    "CLAIM_APPROVED",
    "CLAIM_REJECTED",
]

EXPECTED_PERMISSIONS = {
    Role.SUBMITTER: {
        "CLAIM_UPLOADED",
        "CORRECTION_SUBMITTED",
    },
    Role.REVIEWER: {
        "CLAIM_REVIEWED",
        "CLAIM_APPROVED",
        "CLAIM_REJECTED",
    },
    Role.ADMIN: set(),
}


# ============================================================
# 2. ROLE AND EVENT PERMISSION MATRIX
# ============================================================

@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("event_type", EVENTS)
def test_workflow_audit_permissions(role, event_type):
    """Audit creation must respect human workflow permissions."""

    identity = IDENTITIES[role]

    if event_type not in EXPECTED_PERMISSIONS[role]:

        with pytest.raises(PermissionError):

            create_workflow_audit_event(
                identity,
                claim_id="C01",
                event_type=event_type,
            )

        return

    event = create_workflow_audit_event(
        identity,
        claim_id="C01",
        event_type=event_type,
        details={"reason": "Synthetic validation"},
    )

    assert event["actor_id"] == identity.actor_id
    assert event["actor_role"] == role.value
    assert event["claim_id"] == "C01"
    assert event["event_type"] == event_type

    assert UUID(event["event_id"]).version == 4

    timestamp = datetime.fromisoformat(event["timestamp"])

    assert timestamp.utcoffset().total_seconds() == 0

    if role is Role.SUBMITTER:
        assert event["participant_id"] == "P-1001"
    else:
        assert "participant_id" not in event


# ============================================================
# 3. ACTOR IMPERSONATION PROTECTION
# ============================================================

@pytest.mark.parametrize(
    "reserved_key",
    sorted(RESERVED_DETAIL_KEYS),
)
def test_reserved_metadata_rejected(reserved_key):
    """Reject attempts to override authoritative audit metadata."""

    with pytest.raises(ValueError):

        create_workflow_audit_event(
            IDENTITIES[Role.REVIEWER],
            claim_id="C01",
            event_type="CLAIM_REVIEWED",
            details={
                reserved_key: "forged-value",
            },
        )


@pytest.mark.parametrize(
    "identity",
    [
        None,
        "reviewer-one",
        {"actor_id": "reviewer-one"},
        True,
    ],
)
def test_invalid_identity_rejected(identity):
    """Reject unauthenticated identity representations."""

    with pytest.raises(ValueError):

        create_workflow_audit_event(
            identity,
            claim_id="C01",
            event_type="CLAIM_REVIEWED",
        )


# ============================================================
# 4. INPUT VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "claim_id",
    [
        "",
        None,
        "../C01",
        "C01/C02",
        " C01",
        "C01 ",
        "a" * 101,
    ],
)
def test_invalid_claim_id_rejected(claim_id):

    with pytest.raises(ValueError):

        create_workflow_audit_event(
            IDENTITIES[Role.REVIEWER],
            claim_id=claim_id,
            event_type="CLAIM_REVIEWED",
        )


@pytest.mark.parametrize(
    "event_type",
    [
        "",
        None,
        [],
        "UNKNOWN_EVENT",
        "SUSPICIOUS_DOCUMENT_DETECTED",
        "FINDING_CREATED",
    ],
)
def test_invalid_workflow_event_rejected(event_type):
    """Automated system events use the existing audit factory."""

    with pytest.raises(ValueError):

        create_workflow_audit_event(
            IDENTITIES[Role.REVIEWER],
            claim_id="C01",
            event_type=event_type,
        )


@pytest.mark.parametrize(
    "details",
    [
        [],
        "invalid",
        True,
        {1: "invalid-key"},
    ],
)
def test_invalid_details_rejected(details):

    with pytest.raises(ValueError):

        create_workflow_audit_event(
            IDENTITIES[Role.REVIEWER],
            claim_id="C01",
            event_type="CLAIM_REVIEWED",
            details=details,
        )


# ============================================================
# 5. AUDIT EVIDENCE PRESERVATION
# ============================================================

def test_audit_details_are_independent():
    """Later caller mutations must not alter the created event."""

    details = {
        "evidence": {
            "reference": "synthetic-receipt.pdf",
        },
    }

    event = create_workflow_audit_event(
        IDENTITIES[Role.REVIEWER],
        claim_id="C01",
        event_type="CLAIM_REVIEWED",
        details=details,
    )

    details["evidence"]["reference"] = "modified.pdf"

    assert (
        event["details"]["evidence"]["reference"]
        == "synthetic-receipt.pdf"
    )


def test_unique_event_ids():
    """Separate workflow actions receive separate event IDs."""

    events = [
        create_workflow_audit_event(
            IDENTITIES[Role.REVIEWER],
            claim_id="C01",
            event_type="CLAIM_REVIEWED",
        )
        for _ in range(20)
    ]

    assert len({
        event["event_id"]
        for event in events
    }) == 20


# ============================================================
# 6. PERMANENT APPEND-ONLY STORAGE REGRESSION
# ============================================================

def test_audit_storage_uses_create_only():
    """Audit documents must never use an overwrite operation."""

    event = create_workflow_audit_event(
        IDENTITIES[Role.REVIEWER],
        claim_id="C01",
        event_type="CLAIM_REVIEWED",
    )

    with patch("app.storage.get_db") as get_db:

        db = get_db.return_value
        batch = db.batch.return_value

        summary = save_results({
            "findings": [],
            "security_observations": [],
            "audit_events": [event],
        })

        db.collection.assert_called_once_with(
            "audit_events"
        )

        db.collection.return_value.document.assert_called_once_with(
            event["event_id"]
        )

        reference = (
            db.collection.return_value.document.return_value
        )

        batch.create.assert_called_once_with(
            reference,
            event,
        )

        batch.set.assert_not_called()
        batch.commit.assert_called_once()

        assert summary["audit_events"] == 1


def test_audit_storage_failure_is_not_silenced():
    """A failed database commit must not report successful storage."""

    event = create_workflow_audit_event(
        IDENTITIES[Role.REVIEWER],
        claim_id="C01",
        event_type="CLAIM_REVIEWED",
    )

    with patch("app.storage.get_db") as get_db:

        batch = get_db.return_value.batch.return_value

        batch.commit.side_effect = RuntimeError(
            "Synthetic database failure"
        )

        with pytest.raises(RuntimeError):

            save_results({
                "findings": [],
                "security_observations": [],
                "audit_events": [event],
            })

        batch.create.assert_called_once()
        batch.commit.assert_called_once()
        batch.set.assert_not_called()
