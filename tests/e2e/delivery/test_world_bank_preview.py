"""Exercise the public data contract and the preview's real HTTP listener."""
import base64
from email.message import Message
import http.client
import importlib
import ipaddress
from itertools import product
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts/runtime/preview"))
gateway = importlib.import_module("preview-worker")
adapter = importlib.import_module("world_bank_preview")

QUERY = "country=JPN&indicator=SP.DYN.LE00.IN&year=2020"
TARGET = f"{adapter.PATH}?{QUERY}"


class AdapterTests(unittest.TestCase):
    def test_fixed_destination_and_observation_shape(self):
        result = [{"total": 1}, [{"countryiso3code": "JPN", "indicator": {"id": "SP.DYN.LE00.IN"},
                                 "date": "2020", "value": 82.5}]]
        with patch.object(adapter.http.client, "HTTPSConnection") as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.headers = Message()
            response.headers["Content-Type"] = "application/json; charset=utf-8"
            response.read.return_value = json.dumps(result).encode()
            self.assertEqual(adapter.observations(QUERY), (200, {"observations": [
                {"country": "JPN", "indicator": "SP.DYN.LE00.IN", "year": "2020", "value": 82.5}]}))
            connect.assert_called_once_with("api.worldbank.org", timeout=5)
            conn.request.assert_called_once_with(
                "GET", "/v2/ko/country/JPN/indicator/SP.DYN.LE00.IN?date=2020&source=2&format=json&per_page=1",
                headers={"Accept": "application/json"})
            conn.close.assert_called_once()
            for body, expected in (
                (b'[{"total":0},null]', (200, {"observations": []})),
                (json.dumps([result[0], [{**result[1][0], "value": None}]]).encode(),
                 (200, {"observations": []})),
                (b"{", (502, {"error": "invalid_or_unavailable_upstream"})),
                (b"x" * (adapter.MAX_BYTES + 1), (502, {"error": "invalid_or_unavailable_upstream"})),
                (json.dumps([result[0], [{**result[1][0], "countryiso3code": "CAN"}]]).encode(),
                 (502, {"error": "invalid_or_unavailable_upstream"})),
            ):
                with self.subTest(expected=expected):
                    response.read.return_value = body
                    self.assertEqual(adapter.observations(QUERY), expected)
            response.status = 302
            conn.request.reset_mock()
            self.assertEqual(adapter.observations(QUERY)[0], 502)
            conn.request.assert_called_once()
            conn.request.side_effect = TimeoutError
            self.assertEqual(adapter.observations(QUERY), (504, {"error": "upstream_timeout"}))

    def test_invalid_queries_stop_before_a_connection(self):
        with patch.object(adapter.http.client, "HTTPSConnection") as connect:
            for query in (QUERY + "&country=CAN", QUERY + "&url=https://example.invalid",
                          QUERY.replace("JPN", "%2Ftmp"), QUERY.replace("2020", "2020%3A2021")):
                with self.subTest(query=query):
                    self.assertEqual(adapter.observations(query)[0], 400)
            connect.assert_not_called()


class PreviewTests(unittest.TestCase):
    def test_preview_embedding_is_opt_in_to_one_distinct_loopback_origin(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(gateway, "ROOT", Path(tmp)):
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(gateway.settings()[3], "'none'")
            allowed = "http://127.0.0.1:18546"
            with patch.dict(os.environ, {"PREVIEW_FRAME_ANCESTOR": allowed}, clear=True):
                self.assertEqual(gateway.settings()[3], allowed)
            for settings in ({"PREVIEW_FRAME_ANCESTOR": "*"},
                             {"PREVIEW_FRAME_ANCESTOR": "http://127.0.0.1:8089"},
                             {"PREVIEW_FRAME_ANCESTOR": "http://127.0.0.1:18546; default-src *"},
                             {"PREVIEW_FRAME_ANCESTOR": allowed, "BIND_ADDRESS": "0.0.0.0"}):
                with self.subTest(settings=settings), patch.dict(os.environ, settings, clear=True):
                    with self.assertRaises(ValueError):
                        gateway.settings()

    def test_worker_forwards_configured_ancestor_to_the_preview(self):
        identifier = str(uuid4())
        origin = "http://127.0.0.1:18546"
        with (patch.object(gateway.stop, "is_set", side_effect=[False, True]),
              patch.object(gateway, "cli", return_value=identifier),
              patch.object(gateway, "serve") as serve):
            gateway.work(Path("/workspace"), "127.0.0.1", 18549, None, origin)
        serve.assert_called_once_with(identifier, Path("/workspace") / identifier, "127.0.0.1", 18549, None, origin, frozenset())

    def test_tailnet_requires_configured_access_and_exact_origin(self):
        valid = {"BIND_ADDRESS": "100.64.0.1", "PREVIEW_PORT": "18579",
                 "PREVIEW_FRAME_ANCESTOR": "http://100.64.0.1:18576",
                 "PREVIEW_TAILNET_CLIENTS": "100.64.0.2, 100.64.0.3"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(gateway, "ROOT", Path(tmp)):
            with patch.dict(os.environ, valid, clear=True):
                self.assertEqual(gateway.settings(),
                    ("100.64.0.1", 18579, None, valid["PREVIEW_FRAME_ANCESTOR"],
                     frozenset(map(ipaddress.IPv4Address, ("100.64.0.2", "100.64.0.3")))))
            with patch.dict(os.environ, {**valid, "PREVIEW_TAILNET_CLIENTS": "all"}, clear=True):
                self.assertIs(gateway.settings()[4], gateway.TAILNET_IPV4)
            with patch.dict(os.environ, {**valid, "PREVIEW_TAILNET_CLIENTS": "all", "BIND_ADDRESS": "0.0.0.0"}, clear=True):
                with self.assertRaises(ValueError):
                    gateway.settings()
            for override in (
                    {"PREVIEW_TAILNET_CLIENTS": ""},
                    {"PREVIEW_TAILNET_CLIENTS": "192.168.0.10"},
                    {"PREVIEW_FRAME_ANCESTOR": ""},
                    {"PREVIEW_FRAME_ANCESTOR": "http://100.64.0.2:18576"},
                    {"PREVIEW_FRAME_ANCESTOR": "http://100.64.0.1:18579"},
                    {"PREVIEW_WORLD_BANK_GENERATION": str(uuid4())},
                    {"BIND_ADDRESS": "0.0.0.0"}):
                with self.subTest(override=override), patch.dict(os.environ, {**valid, **override}, clear=True):
                    with self.assertRaises(ValueError):
                        gateway.settings()

    def test_tailnet_session_listener_rejects_other_hosts_and_clients(self):
        origin = "http://100.64.0.1:18576"
        test_network = ipaddress.IPv4Network("127.0.0.0/30")
        access_cases = (
            (frozenset({ipaddress.IPv4Address("127.0.0.1")}), "127.0.0.1", "127.0.0.2"),
            (test_network, "127.0.0.2", "127.0.0.4"),
        )
        for storage, (clients, allowed, denied) in product((None, "localStorage"), access_cases):
            with self.subTest(storage=storage, clients=clients), tempfile.TemporaryDirectory() as temp:
                with socket.socket() as address:
                    address.bind(("127.0.0.1", 0))
                    port = address.getsockname()[1]
                ready = threading.Event()
                advertised = {}

                def cli(action, *args):
                    if action == "claim":
                        return {"id": str(uuid4()), "preview": {"token": str(uuid4())},
                                "implementation": {"storage": storage}}
                    if action == "ready":
                        advertised.update(args[-1])
                        ready.set()
                    return True

                def run(args, data=None, timeout=20):
                    if args[-1] == "--prepare-application":
                        return "python-3.12-stdlib"
                    if args[:3] == ["docker", "exec", "-i"]:
                        return json.dumps({"status": 200, "content_type": "text/plain", "body": "b2s="})
                    return "true"

                def request(host, source="127.0.0.1"):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3, source_address=(source, 0))
                    try:
                        conn.request("GET", "/", headers={"Host": f"{host}:{port}"})
                        response = conn.getresponse()
                        return response.status, response.getheader("Content-Security-Policy")
                    finally:
                        conn.close()

                with (patch.object(gateway, "run", side_effect=run),
                      patch.object(gateway, "cli", side_effect=cli),
                      patch.object(gateway.subprocess, "run"),
                      patch.object(gateway, "TAILNET_IPV4", test_network),
                      patch.object(gateway, "TAILNET_INTERFACE", b"lo\0"),
                      patch.object(gateway, "stop", threading.Event())):
                    # Exercise the real socket with loopback peers in the network-disabled CI container.
                    worker = threading.Thread(target=gateway.serve, daemon=True,
                        args=(uuid4(), Path(temp) / "preview", "127.0.0.1", port, None,
                              origin, clients))
                    worker.start()
                    try:
                        self.assertTrue(ready.wait(5))
                        host = advertised["hostname"]
                        self.assertRegex(host, r"^preview-[0-9a-f]{32}\.test$")
                        status, policy = request(host, source=allowed)
                        self.assertEqual(status, 200)
                        self.assertIn("frame-ancestors " + origin, policy)
                        self.assertEqual("allow-same-origin" in policy, bool(storage))
                        self.assertEqual(request("preview-" + uuid4().hex + ".test", source=allowed)[0], 421)
                        with self.assertRaises((ConnectionResetError, http.client.RemoteDisconnected)):
                            request(host, source=denied)
                    finally:
                        gateway.stop.set()
                        worker.join(6)
                    self.assertFalse(worker.is_alive())

    def test_preview_route_is_bound_to_generation_and_visible_to_the_browser(self):
        generation = str(uuid4())
        app = f"""<!doctype html><p id="result">Loading</p><script>
          fetch({json.dumps(TARGET)}).then(r => r.json()).then(data => {{
            document.getElementById('result').textContent = data.observations[0].value;
          }});
        </script>"""
        adapter_calls = []

        def run(args, data=None, timeout=20):
            if args[0] == sys.executable:
                adapter_calls.append((data, timeout))
                return json.dumps([200, {"observations": [{"value": 82.5}]}])
            if args[:3] == ["docker", "exec", "-i"]:
                self.assertEqual(data["path"], "/")
                return json.dumps({"status": 200, "content_type": "text/html",
                                   "body": base64.b64encode(app.encode()).decode()})
            if args[-1] == "--prepare-application":
                return "python-3.12-stdlib"
            if args[:2] == ["docker", "inspect"]:
                return "true"
            return "synthetic-container"

        for enabled in (False, True):
            with tempfile.TemporaryDirectory() as temp, socket.socket() as address:
                address.bind(("127.0.0.1", 0))
                port = address.getsockname()[1]
                address.close()
                ready = threading.Event()

                def cli(action, *args):
                    if action == "claim":
                        return {"id": generation, "preview": {"token": str(uuid4())}}
                    if action == "ready":
                        ready.set()
                    return True

                with (patch.object(gateway, "run", side_effect=run),
                      patch.object(gateway, "cli", side_effect=cli),
                      patch.object(gateway.subprocess, "run"),
                      patch.object(gateway, "stop", threading.Event())):
                    worker = threading.Thread(target=gateway.serve, daemon=True,
                                              args=(uuid4(), Path(temp) / "preview", "127.0.0.1", port,
                                                    generation if enabled else str(uuid4())))
                    worker.start()
                    try:
                        self.assertTrue(ready.wait(5))
                        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                        try:
                            conn.request("POST", TARGET)
                            self.assertEqual(conn.getresponse().status, 405 if enabled else 404)
                            conn.request("GET", TARGET, headers={"Host": "example.invalid"})
                            self.assertEqual(conn.getresponse().status, 421 if enabled else 404)
                        finally:
                            conn.close()
                        self.assertEqual(adapter_calls, [])
                        if enabled:
                            with sync_playwright() as playwright:
                                browser = playwright.chromium.launch()
                                try:
                                    page = browser.new_page()
                                    page.goto(f"http://127.0.0.1:{port}/")
                                    expect(page.locator("#result")).to_have_text("82.5")
                                finally:
                                    browser.close()
                            self.assertEqual(adapter_calls, [(QUERY, 8)])
                    finally:
                        gateway.stop.set()
                        worker.join(6)
                    self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
