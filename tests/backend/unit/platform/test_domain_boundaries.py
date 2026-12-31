"""Exercise the CI guardrails on temporary source trees without touching production files."""
from pathlib import Path
import runpy
import tempfile
import unittest


class DomainBoundaries(unittest.TestCase):
    def test_ownership(self):
        checks = runpy.run_path(str(Path(__file__).resolve().parents[4] / "scripts/check-guardrails.py"))
        for area, source, allowed in [
            ("qa", "from dev_agent.engines.development import storage", True),
            ("qa", "from dev_agent.engines.requirements.conversation import service", False),
            ("qa", "db.execute('UPDATE public.code_generation SET status=%s')", False),
            ("qa", "db.execute('ALTER TABLE IF EXISTS execution_run ADD COLUMN x int')", False),
            ("qa", "db.execute('INSERT INTO generated_check VALUES (%s)')", False),
            ("requirements", "db.execute('SELECT * FROM qa_next_run')", False),
            ("development", "lifecycle.register_initializer(initialize)", False),
            ("development", "from dev_agent.application import projects", False),
            ("development", "db.execute('UPDATE execution_run SET status=%s')", True),
        ]:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "src/backend/dev_agent/engines" / area / "example.py"
                path.parent.mkdir(parents=True)
                path.write_text(source, encoding="utf-8")
                failures = []
                checks["check_backend_isolation_and_boundaries"](Path(tmp), set(), failures)
                self.assertEqual(not failures, allowed, failures)

    def test_frontend_reservation(self):
        checks = runpy.run_path(str(Path(__file__).resolve().parents[4] / "scripts/check-guardrails.py"))
        for area in ("platform", "engines/requirements", "engines/development"):
            with self.subTest(area=area), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "src/frontend/src" / area / "requests.js"
                path.parent.mkdir(parents=True)
                path.write_text("api('/api/projects/1/generations')", encoding="utf-8")
                failures = []
                checks["check_frontend_boundaries"](Path(tmp), set(), failures)
                self.assertEqual(not failures, area == "engines/development", failures)
