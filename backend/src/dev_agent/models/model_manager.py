"""Trusted Docker-host service; accepts roles, never customer data or commands."""

import argparse
import hashlib
import http.client
import hmac
import ipaddress
import json
import logging
import shlex
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from dev_agent.models import model

MODELS = {"document": model.MODEL, "code": "Qwen/Qwen3-Coder-30B-A3B-Instruct"}


def private_address(value):
    ip = ipaddress.ip_address(value)
    return not ip.is_unspecified and not ip.is_multicast and any(
        ip in ipaddress.ip_network(network) for network in (
            "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
            "100.64.0.0/10", "fc00::/7", "::1/128"))


class FixedModels:
    def __init__(self, config):
        self.roles = config["roles"]
        if set(self.roles) != set(MODELS):
            raise ValueError("Both fixed model roles are required")
        for role, settings in self.roles.items():
            address = urllib.parse.urlsplit(settings["url"])
            if (address.scheme != "http" or not private_address(address.hostname or "") or address.path != "/v1"
                    or not address.port or address.username or address.password or address.query or address.fragment):
                raise ValueError("Use the fixed private model API")
            if len(settings["nodes"]) != 2:
                raise ValueError("Two model nodes are required")
            for node in settings["nodes"]:
                if not all(Path(node[key]).is_absolute() for key in ("compose", "environment")):
                    raise ValueError("Use absolute operator configuration paths")
                if len(node["sha256"]) != 64:
                    raise ValueError("Pin each approved Compose file")

    def run(self, node, arguments):
        command = arguments
        if node.get("ssh"):
            command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", node["ssh"], shlex.join(arguments)]
        return subprocess.run(command, check=True, capture_output=True, timeout=60).stdout

    def validate(self):
        for settings in self.roles.values():
            for node in settings["nodes"]:
                raw = self.run(node, ["cat", node["compose"]])
                if hashlib.sha256(raw).hexdigest() != node["sha256"]:
                    raise ValueError("Model configuration differs from the approved Compose file")
                self.run(node, self.command(node) + ["config", "--quiet"])

    @staticmethod
    def command(node):
        return ["docker", "compose", "--env-file", node["environment"], "-f", node["compose"]]

    def stop(self, role):
        for node in self.roles[role]["nodes"]:
            self.run(node, self.command(node) + ["stop", "--timeout", "30", "model"])

    def start(self, role):
        for node in self.roles[role]["nodes"]:
            self.run(node, self.command(node) + ["up", "-d", "--pull", "never", "model"])

    def ready(self, role):
        base = self.roles[role]["url"]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), model.NoRedirect())
        try:
            with opener.open(base.removesuffix("/v1") + "/health", timeout=2) as response:
                if response.status != 200:
                    return False
            with opener.open(base + "/models", timeout=2) as response:
                raw = response.read(262145)
            if len(raw) > 262144:
                return False
            data = json.loads(raw)
            return any(item["id"] == MODELS[role] for item in data["data"])
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
            return False


class Manager:
    def __init__(self, operations, *, ready_timeout=450, poll_seconds=2):
        self.operations = operations
        self.ready_timeout = ready_timeout
        self.poll_seconds = poll_seconds
        self.lock = threading.Lock()
        self.state = {"status": "idle", "active_role": None, "target_role": None,
                      "transition_id": None, "failed_transition": None, "error": None}

    def status(self):
        with self.lock:
            return dict(self.state)

    def prepare(self, role):
        if role not in MODELS:
            raise ValueError("Unknown model role")
        with self.lock:
            if self.state["status"] in ("preparing", "restoring"):
                if self.state["status"] == "preparing" and self.state["target_role"] == role:
                    return dict(self.state)
                raise BlockingIOError("A model transition is already in progress")
            if self.operations.ready(role):
                self.state.update(status="ready", active_role=role, target_role=None, transition_id=None, error=None)
                return dict(self.state)
            previous = self.state["active_role"]
            if previous is None or previous == role:
                previous = "code" if role == "document" else "document"
            self.state.update(status="preparing", target_role=role, transition_id=str(uuid4()), error=None)
            result = dict(self.state)
            threading.Thread(target=self.switch, args=(role, previous, result["transition_id"]), daemon=True).start()
            return result

    def wait(self, role):
        deadline = time.monotonic() + self.ready_timeout
        while time.monotonic() < deadline:
            if self.operations.ready(role):
                return
            time.sleep(self.poll_seconds)
        raise TimeoutError("Model readiness deadline exceeded")

    def switch(self, role, previous, token):
        validated = False
        try:
            self.operations.validate()
            validated = True
            self.operations.stop("code" if role == "document" else "document")
            self.operations.stop(role)
            with self.lock:
                self.state["active_role"] = None
            self.operations.start(role)
            self.wait(role)
            with self.lock:
                self.state.update(status="ready", active_role=role, target_role=None)
        except Exception:
            logging.exception("Model preparation failed for %s", role)
            if not validated:
                with self.lock:
                    self.state.update(status="failed", target_role=None, failed_transition=token,
                                      error="model_configuration_changed")
                return
            with self.lock:
                self.state.update(status="restoring", target_role=previous, failed_transition=token,
                                  error="model_preparation_failed")
            try:
                self.operations.stop(role)
                self.operations.start(previous)
                self.wait(previous)
                with self.lock:
                    self.state.update(status="ready", active_role=previous, target_role=None)
            except Exception:
                logging.exception("Model recovery failed for %s", previous)
                with self.lock:
                    self.state.update(status="failed", active_role=None, target_role=None, error="model_recovery_failed")


def handler(manager, token):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, data):
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def authorized(self):
            return hmac.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode())

        def do_GET(self):
            if not self.authorized():
                return self.reply(401, {"error": "unauthorized"})
            if self.path != "/v1/status":
                return self.reply(404, {"error": "not_found"})
            self.reply(200, manager.status())

        def do_POST(self):
            if not self.authorized():
                return self.reply(401, {"error": "unauthorized"})
            if self.path != "/v1/prepare":
                return self.reply(404, {"error": "not_found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 100:
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or set(data) != {"role"} or data["role"] not in MODELS:
                    raise ValueError()
                self.reply(200, manager.prepare(data["role"]))
            except BlockingIOError:
                self.reply(409, {"error": "model_transition_busy"})
            except (ValueError, TypeError):
                self.reply(400, {"error": "invalid_role"})

        def log_message(self, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    if len(config["token"]) < 32:
        raise ValueError("Set a private model-manager token of at least 32 characters")
    if not private_address(config["bind"]):
        raise ValueError("Bind the manager only to a private numeric IP")
    operations = FixedModels(config)
    operations.validate()
    server = ThreadingHTTPServer((config["bind"], config["port"]), handler(Manager(operations), config["token"]))
    server.serve_forever()


if __name__ == "__main__":
    main()
