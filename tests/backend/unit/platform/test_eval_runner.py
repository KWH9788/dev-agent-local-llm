"""Unit tests for the EVAL-001 dataset schema and automated benchmark runner."""

import importlib.util
import json
import pathlib
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
CASES_PATH = REPO_ROOT / "config/evals/eval-001-cases.json"


def load_runner():
    spec = importlib.util.spec_from_file_location(
        "eval_runner", REPO_ROOT / "scripts/eval/run-eval.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EvalRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner = load_runner()

    def test_eval_001_dataset_covers_all_stages_and_splits_without_code_leaks(self):
        data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["spec"], "EVAL-001")
        cases = data["cases"]
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))

        for stage in (1, 2, 3, 4):
            stage_cases = [c for c in cases if c["stage"] == stage]
            splits = {c["split"] for c in stage_cases}
            self.assertEqual(splits, {"dev", "eval"}, f"stage {stage} must have both dev and eval splits")

        # Natural-language briefs must never smuggle HTTP specs or test code (EVAL-001).
        for c in cases:
            text = c["brief"] + " " + c.get("clarification", "")
            self.assertNotIn("http_checks", text)
            self.assertNotIn("assertEqual", text)
            self.assertNotIn("schema_version", text)

    def test_runner_executes_full_flow_honest_denominators_and_regression_diff(self):
        state = {
            "next_project": 0,
            "projects": {},
            "drafts": {},
            "generations": {},
            "gen_to_mode": {},
            "qa_runs": {},
            "mode_by_case": {
                "s1-counter": "qa_passed",
                "s1-timer": "qa_held",
                "s2-todo": "generation_failed",
                "s2-reading-log": "blocked_open_questions",
            },
        }

        class MockServer(BaseHTTPRequestHandler):
            def _json(self, code, payload):
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_body(self):
                length = int(self.headers.get("Content-Length", "0"))
                return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

            def do_GET(self):
                if self.path == "/api/status":
                    return self._json(200, {"api": {"status": "ok", "revision": "test-sha"}, "document_model": {"name": "mock-doc"}})
                if self.path == "/api/model-runtime":
                    return self._json(200, {"mode": "direct"})
                if self.path == "/api/qa-next/runs/config":
                    return self._json(200, {"active": True})
                m = re.fullmatch(r"/api/projects/(\d+)/requirements/([^/]+)", self.path)
                if m:
                    return self._json(200, state["drafts"][m.group(2)])
                m = re.fullmatch(r"/api/projects/(\d+)/requirements/([^/]+)/review", self.path)
                if m:
                    draft = state["drafts"][m.group(2)]
                    proj = state["projects"][int(m.group(1))]
                    blocked = proj["mode"] == "blocked_open_questions"
                    return self._json(
                        200,
                        {
                            "can_approve": not blocked,
                            "blockers": ["미정 질문 1건 남아 있음"] if blocked else [],
                            "version": draft["version"],
                        },
                    )
                m = re.fullmatch(r"/api/projects/(\d+)/generations/([^/]+)", self.path)
                if m:
                    return self._json(200, state["generations"][m.group(2)])
                m = re.fullmatch(r"/api/qa-next/runs/([^/]+)", self.path)
                if m:
                    return self._json(200, state["qa_runs"][m.group(1)])
                return self._json(404, {"detail": f"unknown GET {self.path}"})

            def do_POST(self):
                body = self._read_body()
                if self.path == "/api/projects":
                    state["next_project"] += 1
                    pid = state["next_project"]
                    case_id = body["title"].split()[1]
                    state["projects"][pid] = {
                        "id": pid,
                        "case_id": case_id,
                        "mode": state["mode_by_case"][case_id],
                        "turns": 0,
                    }
                    return self._json(200, {"id": pid, "title": body["title"]})
                m = re.fullmatch(r"/api/projects/(\d+)/interview/turns", self.path)
                if m:
                    pid = int(m.group(1))
                    state["projects"][pid]["turns"] += 1
                    return self._json(200, {"status": "completed", "answer": "확인했습니다."})
                m = re.fullmatch(r"/api/projects/(\d+)/requirements", self.path)
                if m:
                    pid = int(m.group(1))
                    did = str(uuid4())
                    ver = state["projects"][pid]["turns"]
                    draft = {
                        "id": did,
                        "version": ver,
                        "status": "completed",
                        "content": {
                            "requirements": [
                                {"id": "REQ-001", "scenarios": [{"kind": "normal"}, {"kind": "exception"}]}
                            ]
                        },
                    }
                    state["drafts"][did] = draft
                    return self._json(200, draft)
                m = re.fullmatch(r"/api/projects/(\d+)/requirements/([^/]+)/approval", self.path)
                if m:
                    return self._json(200, {"approved": True})
                m = re.fullmatch(r"/api/projects/(\d+)/generations", self.path)
                if m:
                    pid = int(m.group(1))
                    gid = str(uuid4())
                    mode = state["projects"][pid]["mode"]
                    gen = {
                        "id": gid,
                        "model": "mock-coder",
                        "status": "failed" if mode == "generation_failed" else "completed",
                        "error": "invalid_json_response" if mode == "generation_failed" else None,
                    }
                    state["generations"][gid] = gen
                    state["gen_to_mode"][gid] = mode
                    return self._json(200, gen)
                if self.path == "/api/qa-next/runs":
                    gid = body["generation_id"]
                    rid = str(uuid4())
                    mode = state["gen_to_mode"][gid]
                    row = {
                        "id": rid,
                        "status": "passed" if mode == "qa_passed" else "held",
                        "reason": "" if mode == "qa_passed" else "repair_limit",
                        "builds": [{"id": 1}] if mode == "qa_passed" else [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}],
                    }
                    state["qa_runs"][rid] = row
                    return self._json(200, row)
                return self._json(404, {"detail": f"unknown POST {self.path}"})

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), MockServer)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                out1 = pathlib.Path(td) / "run1"
                rc = self.runner.main(
                    [
                        "--base-url",
                        f"http://127.0.0.1:{port}",
                        "--stages",
                        "1,2",
                        "--poll-interval",
                        "0.01",
                        "--timeout",
                        "5",
                        "--out",
                        str(out1),
                    ]
                )
                self.assertEqual(rc, 0)
                report1 = json.loads((out1 / "eval-report.json").read_text(encoding="utf-8"))
                self.assertTrue((out1 / "eval-report.md").is_file())
                # Honest denominator: 1 passed out of 4 total (25.0%), 1 out of 2 QA-executed (50.0%)
                self.assertEqual(report1["summary"]["total_cases"], 4)
                self.assertEqual(report1["summary"]["qa_executed"], 2)
                self.assertEqual(report1["summary"]["passed"], 1)
                self.assertEqual(report1["summary"]["held"], 1)
                self.assertEqual(report1["summary"]["pre_qa_blocked_or_failed"], 2)
                self.assertEqual(report1["summary"]["pass_rate_over_total"], 0.25)
                self.assertEqual(report1["summary"]["pass_rate_over_executed"], 0.5)
                self.assertEqual(report1["summary"]["total_repair_attempts"], 3)

                # Regression check: compare current run where s1-counter regressed against baseline where it passed
                baseline = json.loads(json.dumps(report1))
                regressed_run = json.loads(json.dumps(report1))
                regressed_run["results"][0]["outcome"] = "qa_failed"
                regressed_run["summary"] = self.runner.summarize_results(regressed_run["results"])
                comp = self.runner.compare_reports(regressed_run, baseline)
                self.assertEqual(comp["regressed"], ["s1-counter"])
                self.assertEqual(comp["pass_rate_delta"], -0.25)
        finally:
            server.shutdown()
            server.server_close()
