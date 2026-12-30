"""Unit tests for the pstack-style verification & evidence collector."""

import importlib.util
import json
import pathlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]


def load_module():
    spec = importlib.util.spec_from_file_location(
        "verify_and_collect", REPO_ROOT / "scripts/verify-and-collect.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VerifyAndCollectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def test_detect_changed_domains_maps_engine_and_platform_paths(self):
        domains = self.mod.detect_changed_domains(
            [
                "src/backend/dev_agent/engines/requirements/conversation/service.py",
                "src/frontend/src/engines/qa/next/QaConsole.jsx",
                "config/compose/compose.yaml",
                "README.md",
            ]
        )
        self.assertEqual(domains, ["config", "docs", "frontend", "qa", "requirements"])

    def test_full_plan_adds_domain_docker_runners(self):
        plan = self.mod.build_verification_plan(
            REPO_ROOT, ["development", "qa"], mode="full"
        )
        names = [step["name"] for step in plan]
        self.assertIn("guardrails", names)
        self.assertIn("docker-interview", names)
        self.assertIn("docker-code-runner", names)
        self.assertIn("docker-preview-dns", names)
        self.assertNotIn("docker-model-lifecycle", names)

    def test_live_surface_probe_verifies_endpoints_and_revision_mismatch(self):
        state = {"web_rev": "abc1234"}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api/health/live":
                    self._send(200, "application/json", json.dumps({"status": "ok"}))
                elif self.path == "/api/health/ready":
                    self._send(200, "application/json", json.dumps({"status": "ok", "database": "ok"}))
                elif self.path == "/api/status":
                    self._send(
                        200,
                        "application/json",
                        json.dumps({"api": {"status": "ok", "revision": "abc1234"}}),
                    )
                elif self.path == "/api/model-runtime":
                    self._send(200, "application/json", json.dumps({"mode": "direct"}))
                elif self.path == "/revision.txt":
                    self._send(200, "text/plain", state["web_rev"] + "\n")
                elif self.path in ("/", "/qa-next"):
                    self._send(200, "text/html", "<!doctype html><html><body>ok</body></html>")
                else:
                    self._send(404, "text/plain", "not found")

            def _send(self, code, ctype, body):
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                ok_out = pathlib.Path(td) / "ok"
                result = self.mod.probe_live_surface(f"http://127.0.0.1:{port}", ok_out)
                self.assertEqual(result["status"], "passed")
                self.assertTrue(result["revision_match"])
                self.assertTrue((ok_out / "probes/status.json").is_file())
                self.assertTrue((ok_out / "probes/home_page.html").is_file())

                state["web_rev"] = "old9999"
                bad_out = pathlib.Path(td) / "mismatch"
                mismatch = self.mod.probe_live_surface(f"http://127.0.0.1:{port}", bad_out)
                self.assertEqual(mismatch["status"], "failed")
                self.assertFalse(mismatch["revision_match"])
        finally:
            server.shutdown()
            server.server_close()

    def test_render_markdown_separates_skipped_checks_from_passed(self):
        md = self.mod.render_markdown(
            {
                "generated_at": "2026-12-31T00:00:00+00:00",
                "git_sha": "abc1234",
                "branch": "codex/test",
                "mode": "quick",
                "changed_domains": ["platform"],
                "overall_status": "passed",
                "checks": [
                    {
                        "name": "guardrails",
                        "command": "python scripts/check-guardrails.py",
                        "status": "passed",
                        "exit_code": 0,
                        "duration_ms": 50,
                        "output_tail": "",
                    },
                    {
                        "name": "oxlint",
                        "command": "npx oxlint",
                        "status": "skipped",
                        "exit_code": None,
                        "duration_ms": 0,
                        "reason": "npx executable not found on PATH",
                        "output_tail": "",
                    },
                ],
                "live_probe": None,
            }
        )
        self.assertIn("| `guardrails` | **passed** | 0 |", md)
        self.assertIn("미실행 항목 (통과로 간주하지 않음)", md)
        self.assertIn("`oxlint`", md)
