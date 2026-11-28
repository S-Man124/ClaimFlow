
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
    REJECT = "reject"
    INSPECT = "inspect"
    LOAD_FINDINGS = "load_findings"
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
        Action.APPROVE,
        Action.REJECT,
        Action.INSPECT,
        Action.LOAD_FINDINGS
    },
    Role.ADMIN: {
        Action.VIEW,
        Action.VIEW_AUDIT
    }
}



def has_permission(role: str, action: str) -> bool:
    """Deny access unless role and action are explicitly allowed."""

    if not isinstance(role, str):
        return False

    if not isinstance(action, str):
        return False

    try:
        valid_role = Role(role)
        valid_action = Action(action)
    except (ValueError, TypeError):
        return False

    return valid_action in PERMISSIONS.get(valid_role, set())

