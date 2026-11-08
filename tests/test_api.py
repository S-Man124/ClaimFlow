import unittest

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
        response = self.client.get("/api/v1/demo/results")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(len(data["findings"]), 9)
        self.assertEqual(len(data["security_observations"]), 1)
        self.assertEqual(len(data["audit_events"]), 1)


if __name__ == "__main__":
    unittest.main()
