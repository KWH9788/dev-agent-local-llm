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
        self.assertEqual(ready()["database"], "ok")
        self.assertEqual(ready()["model"], "not_configured")


if __name__ == "__main__":
    unittest.main()
