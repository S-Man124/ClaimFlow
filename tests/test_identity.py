"""Security regression tests for authenticated identities."""

from dataclasses import FrozenInstanceError

import pytest

from app.security.identity import (
    AuthenticatedIdentity,
    validate_identifier,
)
from app.security.permissions import Role


# ============================================================
# VALID AUTHENTICATED IDENTITIES
# ============================================================


def test_valid_submitter_identity():
    """Submitters must have an authoritative participant ID."""

    identity = AuthenticatedIdentity(
        actor_id="submitter-001",
        role=Role.SUBMITTER,
        participant_id="P001",
    )

    assert identity.actor_id == "submitter-001"
    assert identity.role is Role.SUBMITTER
    assert identity.participant_id == "P001"


@pytest.mark.parametrize(
    "role",
    [Role.REVIEWER, Role.ADMIN],
)
def test_valid_staff_identity(role):
    """Staff identities do not require participant associations."""

    identity = AuthenticatedIdentity(
        actor_id="staff-001",
        role=role,
    )

    assert identity.role is role
    assert identity.participant_id is None


# ============================================================
# INVALID IDENTIFIERS
# ============================================================


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        " actor",
        "actor ",
        "../admin",
        "actor/admin",
        "actor\\admin",
        "actor\nadmin",
        "actor.admin",
        "actor:admin",
        "a" * 101,
        None,
        123,
        True,
    ],
)
def test_invalid_identifier_rejected(value):
    """Malformed identifiers must fail closed."""

    with pytest.raises(ValueError):
        validate_identifier(value, "actor_id")


@pytest.mark.parametrize(
    "value",
    [
        "P001",
        "submitter-001",
        "reviewer_001",
        "A",
        "a" * 100,
    ],
)
def test_valid_identifier_accepted(value):
    """Valid identifiers must be preserved exactly."""

    assert validate_identifier(value, "actor_id") == value


def test_invalid_actor_identity_rejected():
    """Identity construction must enforce actor validation."""

    with pytest.raises(ValueError):
        AuthenticatedIdentity(
            actor_id="../admin",
            role=Role.ADMIN,
        )


# ============================================================
# ROLE VALIDATION
# ============================================================


@pytest.mark.parametrize(
    "role",
    [
        "admin",
        "reviewer",
        "submitter",
        "superadmin",
        "",
        None,
        123,
    ],
)
def test_unvalidated_role_rejected(role):
    """Raw role values must not become authenticated roles."""

    with pytest.raises(ValueError):
        AuthenticatedIdentity(
            actor_id="actor-001",
            role=role,
        )


# ============================================================
# PARTICIPANT OWNERSHIP VALIDATION
# ============================================================


def test_submitter_requires_participant_id():
    """A submitter without ownership information is invalid."""

    with pytest.raises(ValueError):
        AuthenticatedIdentity(
            actor_id="submitter-001",
            role=Role.SUBMITTER,
        )


@pytest.mark.parametrize(
    "participant_id",
    [
        "",
        " ",
        "../P001",
        "P001/P002",
        123,
    ],
)
def test_invalid_participant_id_rejected(participant_id):
    """Submitter ownership identifiers must be validated."""

    with pytest.raises(ValueError):
        AuthenticatedIdentity(
            actor_id="submitter-001",
            role=Role.SUBMITTER,
            participant_id=participant_id,
        )


@pytest.mark.parametrize(
    "role",
    [Role.REVIEWER, Role.ADMIN],
)
def test_staff_participant_association_rejected(role):
    """Reject ambiguous staff and participant associations."""

    with pytest.raises(ValueError):
        AuthenticatedIdentity(
            actor_id="staff-001",
            role=role,
            participant_id="P001",
        )


# ============================================================
# IDENTITY IMMUTABILITY
# ============================================================


@pytest.mark.parametrize(
    ("attribute", "replacement"),
    [
        ("actor_id", "another-actor"),
        ("role", Role.ADMIN),
        ("participant_id", "P999"),
    ],
)
def test_authenticated_identity_is_immutable(
    attribute,
    replacement,
):
    """Prevent ordinary mutation of authenticated identity fields."""

    identity = AuthenticatedIdentity(
        actor_id="submitter-001",
        role=Role.SUBMITTER,
        participant_id="P001",
    )

    with pytest.raises(FrozenInstanceError):
        setattr(identity, attribute, replacement)
