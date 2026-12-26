"""OpenAI-compatible loopback bridge. The host selects the local provider."""

import http.server
import json
import secrets
import sys
import threading
import os

lock = threading.Lock()
secret = secrets.token_hex(32)
out = sys.stdout
sys.stdout = sys.stderr


def emit(data):
    print(json.dumps(data), file=out, flush=True)


class Bridge(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        routes = {
            f"/{secret}/{role}/chat/completions": role
            for role in ("vision", "judge", "click", "gen")
        }
        size = int(self.headers.get("Content-Length", "0"))
        if self.path not in routes or not 0 < size <= 16000000:
            self.send_error(403)
            return
        with lock:
            payload = json.loads(self.rfile.read(size))
            emit({"infer": routes[self.path], "payload": payload})
            response = sys.stdin.buffer.readline()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)


def start():
    server = http.server.HTTPServer(("127.0.0.1", 0), Bridge)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    gateway = f"http://127.0.0.1:{server.server_port}/{secret}/"
    os.environ.update(
        OPENAI_BASE_URL=gateway + "vision",
        OPENAI_MODEL_NAME="configured-vision",
        OPENAI_API_KEY="local-only",
    )
    return gateway
