import unittest
from uuid import uuid4
from unittest.mock import patch

import psycopg
from dev_agent.main import connect, live, ready, status
from dev_agent.platform.models import model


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

    def test_dashboard_database_failure_has_no_fake_zero_counts(self):
        with patch("dev_agent.main.connect", side_effect=psycopg.OperationalError("secret")), \
                patch.object(model, "probe", return_value="unavailable"):
            result = status()
        self.assertEqual(result["api"]["status"], "ok")
        self.assertEqual(result["database"]["status"], "unavailable")
        self.assertEqual(result["document_model"]["status"], "unavailable")
        self.assertIsNone(result["statistics"])
        self.assertNotIn("secret", str(result))

    def test_dashboard_uses_real_rows_without_changing_pending(self):
        with patch.object(model, "probe", return_value="not_configured"):
            before = status()["statistics"]
            with connect() as db:
                project = db.execute("INSERT INTO interview_project(title) VALUES ('상황판 검증') RETURNING id").fetchone()[0]
                for state in ("pending", "completed", "failed"):
                    db.execute("""INSERT INTO interview_turn(request_id, project_id, content, answer, status, model, finished_at)
                        VALUES (%s, %s, '검증', %s, %s, %s, now())""", (uuid4(), project, "응답" if state == "completed" else None, state, model.MODEL))
            try:
                result = status()
                stats = result["statistics"]
                self.assertEqual(stats["projects"], before["projects"] + 1)
                self.assertEqual(stats["turns"], before["turns"] + 3)
                for key in ("pending", "completed", "failed"):
                    self.assertEqual(stats[key], before[key] + 1)
                self.assertIsNotNone(stats["last_response_at"])
                self.assertGreaterEqual(result["api"]["uptime_seconds"], 0)
                self.assertEqual(result["document_model"]["status"], "not_configured")
                self.assertEqual(status()["statistics"]["pending"], stats["pending"])
            finally:
                with connect() as db:
                    db.execute("DELETE FROM interview_turn WHERE project_id=%s", (project,))
                    db.execute("DELETE FROM interview_project WHERE id=%s", (project,))


if __name__ == "__main__":
    unittest.main()
