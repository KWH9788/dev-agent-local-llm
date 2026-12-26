"""Offline contract test using upstream BAML types, Chromium and a local model stub."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from playwright.sync_api import sync_playwright
from webtestpilot import Config, Session
from webtestpilot.utils import get_screenshot, pil_to_baml


requests = []


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        content = json.dumps(dict(name="test", description="test", layout="<Page/>"))
        response = json.dumps({
            "id": "stub", "object": "chat.completion", "created": 1,
            "model": requests[-1]["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


with HTTPServer(("127.0.0.1", 8001), Model) as server, sync_playwright() as playwright:
    Thread(target=server.serve_forever, daemon=True).start()
    browser = playwright.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page()
    page.set_content('<button>First</button><input value="secret-value">')
    session = Session(page, Config.load(None))
    assert session.config.mode == "som"
    assert len(requests) == 1
    assert requests[0]["model"] == "Qwen/Qwen3-Coder-30B-A3B-Instruct"
    prompt = json.dumps(requests[0]["messages"])
    assert "First" in prompt and "accessibility" in prompt
    assert "secret-value" not in prompt and "image_url" not in prompt and "base64," not in prompt
    first = session.history[0].page.screenshot
    page.set_content('<button aria-label="Second">Next</button>')
    second = get_screenshot(page)
    assert "Second" in pil_to_baml(second)
    assert "Second" not in pil_to_baml(first)
    assert "First" in pil_to_baml(first.crop((0, 0, 100, 100)))
    browser.close()
    server.shutdown()
    print("PASS WebTestPilot Session, Chromium, text-only model request and capture history")
