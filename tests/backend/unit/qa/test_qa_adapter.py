import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from pydantic import ValidationError

from dev_agent.engines.qa.verification.webtestpilot import Element, select_element, select_observed_button
from dev_agent.platform.models.model import ModelError


MODEL = "Qwen/Qwen3-Coder-30B-A3B-Instruct"


def element(identifier, text="저장", **kwargs):
    return Element(id=identifier, textContent=text, tagName="button",
                   x=10, y=20, width=40, height=30, **kwargs)


class LocalHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body))
        if self.server.redirect:
            self.send_response(307)
            self.send_header("Location", "/other")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({
            "model": self.server.model,
            "choices": [{"finish_reason": "stop", "message": {
                "content": json.dumps(self.server.answer)}}],
        }).encode())


class AdapterTests(unittest.TestCase):
    def setUp(self):
        server = self.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        server.calls, server.answer = [], {"element_id": 1}
        server.model, server.redirect = MODEL, False
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.shutdown)
        self.enterContext(patch.dict(os.environ, {
            "CODE_MODEL_URL": f"http://127.0.0.1:{server.server_port}/v1",
            "CODE_MODEL_ALLOWED_IP": "127.0.0.1",
            "HTTP_PROXY": "http://127.0.0.1:1", "NO_PROXY": "",
        }))
        self.prepare = self.enterContext(patch("dev_agent.platform.models.model_runtime.prepare"))
        self.item = element(1, visible=True, outerHTML="private", attributes={"value": "secret"})

    def test_separate_verification_route(self):
        from dev_agent.platform.models import model
        from dev_agent.engines.development.generation import code_model
        with patch.dict(os.environ, {
            "VERIFICATION_MODEL_URL": os.environ["CODE_MODEL_URL"],
            "VERIFICATION_MODEL_ALLOWED_IP": "127.0.0.1",
            "VERIFICATION_MODEL_ID": "local/vision-v2",
        }):
            chosen = model.configured_id("VERIFICATION", MODEL)
            self.assertEqual(chosen, "local/vision-v2")
            with patch.object(model, "VERIFICATION_MODEL", chosen):
                self.server.model = chosen
                self.assertIs(select_element("저장 선택", [self.item]), self.item)
                self.assertEqual(self.server.calls[-1][1]["model"], chosen)
                self.server.model = MODEL
                with self.assertRaises(ModelError):
                    select_element("저장 선택", [self.item])
                self.assertEqual(len(self.server.calls), 2)
                self.prepare.assert_not_called()
                code_model.request_json("generate", {})
                self.assertEqual(self.server.calls[-1][1]["model"], MODEL)
                self.prepare.assert_called_once_with("code")

    def test_partial_or_external_verification_route_is_rejected(self):
        for url in ("", "https://8.8.8.8:8000/v1"):
            with patch.dict(os.environ, {"VERIFICATION_MODEL_URL": url,
                                         "VERIFICATION_MODEL_ALLOWED_IP": "8.8.8.8"}):
                with self.assertRaises(ModelError):
                    select_element("저장 선택", [self.item])
        self.assertFalse(self.server.calls)

    def test_local_request(self):
        items = [element(3, "저장 취소", visible=True), self.item, element(2, visible=False)]
        self.assertIs(select_element("저장 선택", items), self.item)
        self.prepare.assert_called_once_with("code")
        (path, body), = self.server.calls
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["model"], MODEL)
        data = json.loads(body["messages"][1]["content"])
        self.assertEqual([e["id"] for e in data["elements"]], [3, 1])
        self.assertEqual(data["elements"][1]["textContent"], "저장")
        self.assertNotIn("outerHTML", data["elements"][1])
        self.assertNotIn("attributes", data["elements"][1])
        schema = body["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["element_id"]["enum"], [3, 1, None])

    def test_hold_and_invalid_observation(self):
        self.assertIsNone(select_element("검색", [element(7, visible=False)]))
        with self.assertRaises(ValueError):
            select_element("검색", [self.item, self.item])
        with self.assertRaises(ValidationError):
            element(True, visible=True)
        self.prepare.assert_not_called()
        self.server.answer = {"element_id": None}
        self.assertIsNone(select_element("검색", [self.item]))

    def test_duplicate_names_require_unique_scope_even_if_model_guesses(self):
        first = element(1, "열기", visible=True, context="A.1")
        second = element(2, "  열기 ", visible=True, context="A.10")
        for step in ("열기", "A.10 열기", "A.1 A.10 열기", "Ax1 열기"):
            with self.subTest(step=step):
                self.assertIsNone(select_element(step, [first, second]))
        self.assertIs(select_element("Ａ.１ 열기", [second, first]), first)
        for context in (None, "A.1", " "):
            peer = element(3, "열기", visible=True, context=context)
            self.assertIsNone(select_element("A.1 열기", [first, peer]))
        hidden = element(4, "열기", visible=False)
        self.assertIs(select_element("열기", [first, hidden]), first)

    def test_observation_binding_and_incomplete_screen(self):
        source = {"id": "g", "files_sha256": {"index.html": "a" * 64}}
        snapshot = dict(schema_version=1, generation_id="g", files_sha256=source["files_sha256"],
                        complete=True, elements=[self.item.model_dump(by_alias=True)])
        for change in ({"generation_id": "other"}, {"files_sha256": {}}):
            with self.assertRaises(ValueError):
                select_observed_button("저장", {**snapshot, **change}, source)
        self.assertIsNone(select_observed_button("저장", {**snapshot, "complete": False}, source))
        self.prepare.assert_not_called()
        self.assertEqual(select_observed_button("저장", snapshot, source), self.item)
        snapshot["elements"].append(element(2, visible=False).model_dump(by_alias=True))
        self.assertIsNone(select_observed_button("저장", snapshot, source))

    def test_bad_answers(self):
        for answer in ({}, {"element_id": True}, {"element_id": 2},
                       {"element_id": "1"}, {"element_id": 1, "passed": True}):
            with self.subTest(answer=answer), self.assertRaises(ModelError):
                self.server.answer = answer
                select_element("선택", [self.item, element(2, visible=False)])

    def test_endpoint_and_response_policy(self):
        for ip, allowed in [("8.8.8.8", "8.8.8.8"), ("127.0.0.1", "10.0.0.1")]:
            with patch.dict(os.environ, {"CODE_MODEL_URL": f"http://{ip}:8000/v1",
                                         "CODE_MODEL_ALLOWED_IP": allowed}), self.assertRaises(ModelError):
                select_element("선택", [self.item])
        self.prepare.assert_not_called()
        self.server.model = "other"
        with self.assertRaises(ModelError):
            select_element("선택", [self.item])
        self.server.redirect = True
        with self.assertRaises(ModelError):
            select_element("선택", [self.item])
        self.assertEqual(len(self.server.calls), 2)
        self.assertEqual(self.prepare.call_count, 2)
