
import unittest
from pathlib import Path

from app.claimflow_pipeline import run_pipeline


DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)


class PipelineTests(unittest.TestCase):

    def test_official_dataset_pipeline(self):
        result = run_pipeline(DATA_FILE)

        self.assertEqual(len(result["findings"]), 9)
        self.assertEqual(
            len(result["security_observations"]), 1
        )
        self.assertEqual(len(result["audit_events"]), 1)

        observation = result["security_observations"][0]

        self.assertEqual(observation["claim_id"], "C10")
        self.assertEqual(observation["rule_id"], "R7")

        self.assertEqual(
            result["audit_events"][0]["event_type"],
            "SUSPICIOUS_DOCUMENT_DETECTED"
        )


if __name__ == "__main__":
    unittest.main()
