import unittest
from unittest.mock import patch

import psycopg
from dev_agent.main import live, ready


class HealthTests(unittest.TestCase):
    def test_liveness_does_not_require_database(self):
        with patch("dev_agent.main.connect", side_effect=AssertionError("must not connect")):
            self.assertEqual(live()["status"], "ok")

    def test_readiness_reports_database_outage_without_credentials(self):
        with patch("dev_agent.main.connect", side_effect=psycopg.OperationalError("secret")):
            result = ready()
        self.assertEqual(result.status_code, 503)
        self.assertNotIn(b"secret", result.body)

    def test_readiness_queries_real_database(self):
        with patch.dict("os.environ", {"DOCUMENT_MODEL_URL": ""}):
            self.assertEqual(ready()["database"], "ok")
            self.assertEqual(ready()["model"], "not_configured")

    def test_readiness_configuration_is_not_inference_health(self):
        with patch.dict("os.environ", {"DOCUMENT_MODEL_URL": "http://127.0.0.1:1/v1",
                                       "DOCUMENT_MODEL_ALLOWED_IP": "127.0.0.1"}):
            self.assertEqual(ready()["model"], "configured")


if __name__ == "__main__":
    unittest.main()
