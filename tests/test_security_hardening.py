import unittest

from app.security.permissions import has_permission


class SecurityHardeningTests(unittest.TestCase):

    def test_none_role_denied(self):
        self.assertFalse(has_permission(None, "approve"))

    def test_none_action_denied(self):
        self.assertFalse(has_permission("reviewer", None))

    def test_list_role_denied(self):
        self.assertFalse(has_permission(["reviewer"], "approve"))

    def test_dictionary_action_denied(self):
        self.assertFalse(
            has_permission("reviewer", {"action": "approve"})
        )

    def test_submitter_cannot_approve(self):
        self.assertFalse(
            has_permission("submitter", "approve")
        )

    def test_admin_cannot_approve(self):
        self.assertFalse(
            has_permission("admin", "approve")
        )

    def test_reviewer_can_approve(self):
        self.assertTrue(
            has_permission("reviewer", "approve")
        )

    def test_unknown_role_denied(self):
        self.assertFalse(
            has_permission("superuser", "approve")
        )


if __name__ == "__main__":
    unittest.main()
