"""Regression tests for safe findings API error responses."""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app

from browser_auth_support import (
    BROWSER_TOKEN,
    browser_auth_environment,
)


class FindingsErrorHandlingTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.key_patch = patch.dict(
            os.environ,
            browser_auth_environment(),
        )
        self.key_patch.start()
        self.headers = {"X-API-Key": BROWSER_TOKEN}

    def tearDown(self):
        self.client.close()
        self.key_patch.stop()

    def test_pipeline_failure_hides_internal_details(self):
        with patch(
            "app.findings_api.persist_dataset_baselines",
            side_effect=RuntimeError("PRIVATE_PIPELINE_DETAIL"),
        ) as pipeline:
            response = self.client.post(
                "/api/v1/findings/load",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_PIPELINE_DETAIL", response.text)
        pipeline.assert_called_once()

    def test_dataset_failure_hides_internal_details(self):
        with patch(
            "app.findings_api.load_claims",
            side_effect=RuntimeError("PRIVATE_DATASET_DETAIL"),
        ) as dataset_loader:
            response = self.client.get(
                "/api/v1/claims/C10/packet?fmt=json",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_DATASET_DETAIL", response.text)
        dataset_loader.assert_called_once()

    def test_packet_failure_hides_internal_details(self):
        with (
            patch(
                "app.findings_api.load_claims",
                return_value={
                    "C10": {
                        "participant_id": "P-1010",
                        "lines": [
                            {"line_id": "C10-L1"},
                        ],
                    },
                },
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
            ) as packet_builder,
        ):
            response = self.client.get(
                "/api/v1/claims/C10/packet?fmt=json",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_PACKET_DETAIL", response.text)
        packet_builder.assert_called_once()


if __name__ == "__main__":
    unittest.main()
