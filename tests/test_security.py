
import unittest

from app.security.permissions import has_permission
from app.security.audit import create_audit_event


class SecurityTests(unittest.TestCase):

    def test_submitter_can_upload(self):
        self.assertTrue(
            has_permission("submitter", "upload")
        )

    def test_submitter_cannot_approve(self):
        self.assertFalse(
            has_permission("submitter", "approve")
        )

    def test_reviewer_can_approve(self):
        self.assertTrue(
            has_permission("reviewer", "approve")
        )

    def test_unknown_role_denied(self):
        self.assertFalse(
            has_permission("unknown", "upload")
        )

    def test_unknown_action_denied(self):
        self.assertFalse(
            has_permission("admin", "delete_all")
        )

    def test_audit_event_creation(self):
        event = create_audit_event(
            actor_id="reviewer_001",
            claim_id="CLAIM-001",
            event_type="CLAIM_REVIEWED",
            details={"status": "reviewed"}
        )

        self.assertEqual(
            event["event_type"],
            "CLAIM_REVIEWED"
        )
        self.assertIn("timestamp", event)
        self.assertIn("event_id", event)

    def test_invalid_audit_event_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event(
                "user_001",
                "CLAIM-001",
                "INVALID_EVENT"
            )


if __name__ == "__main__":
    unittest.main()
