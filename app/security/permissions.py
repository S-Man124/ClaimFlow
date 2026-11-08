
from enum import Enum


class Role(str, Enum):
    SUBMITTER = "submitter"
    REVIEWER = "reviewer"
    ADMIN = "admin"


class Action(str, Enum):
    UPLOAD = "upload"
    VIEW = "view"
    CORRECT = "correct"
    REVIEW = "review"
    APPROVE = "approve"
    VIEW_AUDIT = "view_audit"


PERMISSIONS = {
    Role.SUBMITTER: {
        Action.UPLOAD,
        Action.VIEW,
        Action.CORRECT
    },
    Role.REVIEWER: {
        Action.VIEW,
        Action.REVIEW,
        Action.APPROVE
    },
    Role.ADMIN: {
        Action.VIEW,
        Action.VIEW_AUDIT
    }
}


def has_permission(role: str, action: str) -> bool:
    """Deny access unless the role and action are allowed."""
    try:
        valid_role = Role(role)
        valid_action = Action(action)
    except ValueError:
        return False

    return valid_action in PERMISSIONS[valid_role]
