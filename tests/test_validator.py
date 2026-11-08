
import unittest
from app.validator import validate_claim

RULES = {
    "start_date": "2026-01-01",
    "end_date": "2026-12-31"
}


class ValidationTests(unittest.TestCase):

    def test_valid_claim(self):
        claim = {
            "amount": "100.00",
            "receipt": {
                "amount": "100.00",
                "date": "2026-05-01"
            }
        }
        self.assertEqual(validate_claim(claim, RULES), [])

    def test_missing_receipt(self):
        claim = {"amount": "100.00"}
        findings = validate_claim(claim, RULES)
        self.assertEqual(findings[0]["type"], "MISSING_RECEIPT")

    def test_amount_mismatch(self):
        claim = {
            "amount": "100.00",
            "receipt": {
                "amount": "90.00",
                "date": "2026-05-01"
            }
        }
        findings = validate_claim(claim, RULES)
        self.assertEqual(findings[0]["type"], "AMOUNT_MISMATCH")

    def test_invalid_date(self):
        claim = {
            "amount": "100.00",
            "receipt": {
                "amount": "100.00",
                "date": "2027-05-01"
            }
        }
        findings = validate_claim(claim, RULES)
        self.assertEqual(findings[0]["type"], "INVALID_DATE")

    def test_unverifiable_date(self):
        claim = {
            "amount": "100.00",
            "receipt": {
                "amount": "100.00",
                "date": "invalid"
            }
        }
        findings = validate_claim(claim, RULES)
        self.assertEqual(findings[0]["type"], "UNVERIFIABLE_DATE")


if __name__ == "__main__":
    unittest.main()
