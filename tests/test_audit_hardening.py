
import unittest

from app.security.audit import create_audit_event


class AuditHardeningTests(unittest.TestCase):

    def test_empty_actor_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event("", "C01", "CLAIM_REVIEWED")

    def test_whitespace_actor_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event("   ", "C01", "CLAIM_REVIEWED")

    def test_empty_claim_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event("reviewer_1", "", "CLAIM_REVIEWED")

    def test_none_actor_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event(None, "C01", "CLAIM_REVIEWED")

    def test_invalid_event_type_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event("reviewer_1", "C01", None)

    def test_invalid_details_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event(
                "reviewer_1", "C01", "CLAIM_REVIEWED",
                details=["invalid"]
            )

    def test_non_string_detail_key_rejected(self):
        with self.assertRaises(ValueError):
            create_audit_event(
                "reviewer_1", "C01", "CLAIM_REVIEWED",
                details={1: "invalid"}
            )

    def test_valid_audit_event(self):
        event = create_audit_event(
            "reviewer_1",
            "C01",
            "CLAIM_REVIEWED",
            details={"status": "reviewed"}
        )

        self.assertEqual(event["claim_id"], "C01")
        self.assertEqual(event["details"]["status"], "reviewed")
        self.assertIn("event_id", event)
        self.assertIn("timestamp", event)

    def test_details_dictionary_is_copied(self):
        details = {"status": "reviewed"}

        event = create_audit_event(
            "reviewer_1", "C01", "CLAIM_REVIEWED",
            details=details
        )

        details["status"] = "changed"

        self.assertEqual(
            event["details"]["status"], "reviewed"
        )


if __name__ == "__main__":
    unittest.main()
