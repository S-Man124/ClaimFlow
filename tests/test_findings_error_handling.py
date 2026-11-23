"""Regression tests for safe findings API error responses."""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class FindingsErrorHandlingTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.key_patch = patch.dict(
            os.environ,
            {"CLAIMFLOW_DEMO_API_KEY": "test-secret-key"},
        )
        self.key_patch.start()
        self.headers = {"X-API-Key": "test-secret-key"}

    def tearDown(self):
        self.client.close()
        self.key_patch.stop()

    def test_pipeline_failure_hides_internal_details(self):
        with patch(
            "app.findings_api.run_pipeline",
            side_effect=RuntimeError("PRIVATE_PIPELINE_DETAIL"),
        ):
            response = self.client.post(
                "/api/v1/findings/load",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_PIPELINE_DETAIL", response.text)

    def test_dataset_failure_hides_internal_details(self):
        with patch(
            "app.findings_api.load_claims",
            side_effect=RuntimeError("PRIVATE_DATASET_DETAIL"),
        ):
            response = self.client.get(
                "/api/v1/claims/C10/packet?fmt=json",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_DATASET_DETAIL", response.text)

    def test_packet_failure_hides_internal_details(self):
        with (
            patch(
                "app.findings_api.load_claims",
                return_value={"C10": {}},
            ),
            patch(
                "app.findings_api.list_findings",
                return_value=[],
            ),
            patch(
                "app.findings_api.list_by_claim",
                return_value=[],
            ),
            patch(
                "app.findings_api.build_packet",
                side_effect=RuntimeError("PRIVATE_PACKET_DETAIL"),
            ),
        ):
            response = self.client.get(
                "/api/v1/claims/C10/packet?fmt=json",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_PACKET_DETAIL", response.text)


if __name__ == "__main__":
    unittest.main()
