
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app


class APITests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "healthy")

    def test_demo_results_endpoint(self):
        with patch.dict(
            os.environ,
            {"CLAIMFLOW_DEMO_API_KEY": "test-secret-key"},
        ):
            response = self.client.get(
                "/api/v1/demo/results",
                headers={"X-API-Key": "test-secret-key"},
            )

        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(len(data["findings"]), 9)
        self.assertEqual(len(data["security_observations"]), 1)
        self.assertEqual(len(data["audit_events"]), 1)

    def test_demo_rejects_missing_key(self):
        with patch.dict(
            os.environ,
            {"CLAIMFLOW_DEMO_API_KEY": "test-secret-key"},
        ):
            response = self.client.get("/api/v1/demo/results")

        self.assertEqual(response.status_code, 401)

    def test_demo_rejects_wrong_key(self):
        with patch.dict(
            os.environ,
            {"CLAIMFLOW_DEMO_API_KEY": "test-secret-key"},
        ):
            response = self.client.get(
                "/api/v1/demo/results",
                headers={"X-API-Key": "wrong-key"},
            )

        self.assertEqual(response.status_code, 401)

    def test_demo_rejects_unconfigured_access(self):
        with patch.dict(os.environ, {}, clear=True):
            response = self.client.get(
                "/api/v1/demo/results",
                headers={"X-API-Key": "any-key"},
            )

        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
