from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dev_agent.engines.qa.next.http_checks import run_http


BASE = dict(method="GET", path="/orders?limit=2", status_code=200,
            assertions={"$.orders[0].ready": True})


class HttpTests(unittest.TestCase):
    @patch("dev_agent.engines.qa.next.http_checks.subprocess.run")
    def test_invalid_request_never_executes(self, execute):
        for change in (
            {"method": "GET\nPOST"}, {"path": "//host/"}, {"path": "/../admin?x=1"},
            {"path": "/test\nGET /"}, {"status_code": True}, {"assertions": {}},
            {"assertions": {'$.a"\n': 1}}, {"json": {"item": "{{secret}}"}},
            {"headers": {"Host": "remote"}}, {"headers": {"X-Key": "a\r\nGET /"}},
            {"content_type": "application/json"}, {"response_body": "text"},
        ):
            with self.subTest(change=change):
                self.assertEqual(run_http(BASE | change)["status"], "held")
        execute.assert_not_called()

    @patch("dev_agent.engines.qa.next.http_checks.subprocess.run")
    def test_exit_classification_and_request_scope(self, execute):
        for code, status in [(0, "passed"), (4, "failed"), (3, "held"), (-9, "held")]:
            execute.return_value = SimpleNamespace(returncode=code)
            self.assertEqual(run_http(BASE)["status"], status)
        args, options = execute.call_args
        self.assertNotIn("--location", args[0])
        self.assertNotIn("HTTP_PROXY", options["env"])
        self.assertEqual(options["input"], (
            b'GET http://127.0.0.1:8080/orders?limit=2\nHTTP 200\n'
            b'[Asserts]\njsonpath "$.orders[0].ready" == true\n'
        ))
        execute.side_effect = FileNotFoundError()
        self.assertEqual(run_http(BASE)["status"], "held")

    def test_exact_response_and_no_credentials_in_result(self):
        def execute(args, **options):
            self.assertIn(b"X-API-Key: private", options["input"])
            self.assertIn(b'header "Content-Type" matches', options["input"])
            options["stdout"].write(b'{"active":true,"n":3}')
            return SimpleNamespace(returncode=0)

        step = dict(method="POST", path="/items", headers={"X-API-Key": "private"},
                    json={"active": True}, status_code=201, content_type="application/json",
                    response_format="json", response_body={"n": 3, "active": True})
        with patch("dev_agent.engines.qa.next.http_checks.subprocess.run", side_effect=execute):
            result = run_http(step)
            self.assertNotIn("private", str(result))
            self.assertEqual(result["status"], "passed")
            step["response_body"]["active"] = 1
            mismatch = run_http(step)
            self.assertEqual(mismatch["status"], "failed")
            self.assertIn("HTTP 201, json body $.sorted#1 type bool, expected int", mismatch["actual"])

    def test_status_evidence_never_echoes_diagnostics(self):
        def execute(args, **options):
            self.assertIn("--verbose", args)
            options["stderr"].write(
                b"> Authorization: Bearer secret\n< HTTP/1.1 100 Continue\n"
                b"< HTTP/1.0 404 File not found\n< Set-Cookie: private\n"
                b"error: expected secret\n"
            )
            return SimpleNamespace(returncode=4)

        with patch("dev_agent.engines.qa.next.http_checks.subprocess.run", side_effect=execute):
            self.assertEqual(run_http(BASE), {
                "status": "failed", "actual": "HTTP 404, expected HTTP 200, status mismatch",
            })
            assertion = run_http(BASE | {"status_code": 404})
            self.assertEqual(assertion["actual"], "HTTP 404, JSONPath assertion mismatch")

    def test_ambiguous_diagnostics_do_not_invent_status(self):
        def execute(args, **options):
            options["stderr"].write(b"< HTTP/1.1 401\n< HTTP/1.1 500\n")
            return SimpleNamespace(returncode=4)

        with patch("dev_agent.engines.qa.next.http_checks.subprocess.run", side_effect=execute):
            self.assertIn("status unconfirmed", run_http(BASE)["actual"])

    @patch("dev_agent.engines.qa.next.http_checks.subprocess.run")
    def test_permission_denial_requires_direct_request(self, execute):
        execute.return_value = SimpleNamespace(returncode=0)
        result = run_http(dict(method="GET", path="/private", status_code=403))
        self.assertEqual(result["status"], "passed")
        self.assertIn(b"HTTP 403", execute.call_args.kwargs["input"])
