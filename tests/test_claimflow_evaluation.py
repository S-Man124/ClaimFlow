
import unittest
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from app.claimflow_rules import validate_workbook


DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)


class ClaimFlowEvaluationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not DATA_FILE.is_file():
            raise FileNotFoundError(
                f"Required evaluation workbook missing: {DATA_FILE}"
            )

        cls.findings = validate_workbook(DATA_FILE)

        wb = load_workbook(
            DATA_FILE,
            read_only=True,
            data_only=True
        )

        try:
            rows = wb["Answer_Key"].iter_rows(
                values_only=True
            )
            headers = next(rows)

            cls.expected = [
                dict(zip(headers, row))
                for row in rows
                if any(value is not None for value in row)
            ]
        finally:
            wb.close()

    @staticmethod
    def finding_key(finding):
        return (
            finding["claim_id"],
            finding["line_id"],
            finding["rule_id"],
            finding["error_type"]
        )

    def test_all_expected_findings_match(self):
        actual = Counter(
            self.finding_key(f)
            for f in self.findings
        )

        expected = Counter(
            self.finding_key(f)
            for f in self.expected
        )

        self.assertEqual(actual, expected)

    def test_clean_claims_have_no_findings(self):
        affected_claims = {
            f["claim_id"]
            for f in self.findings
        }

        self.assertNotIn("C01", affected_claims)
        self.assertNotIn("C02", affected_claims)

    def test_human_review_flags_match(self):
        expected_flags = {
            self.finding_key(f): (
                str(f["needs_human_review"])
                .strip().lower() == "yes"
            )
            for f in self.expected
        }

        for finding in self.findings:
            key = self.finding_key(finding)
            self.assertIn(key, expected_flags)
            self.assertEqual(
                finding["needs_human_review"],
                expected_flags[key],
                msg=f"Human review mismatch: {key}"
            )


if __name__ == "__main__":
    unittest.main()
