import asyncio
import json
import sys
import unittest
from functools import partial
from types import SimpleNamespace
from unittest.mock import patch

from dev_agent.qa_engines import browser_check, hurl_batch, render_hurl
from dev_agent.qa_runner import Check, Engine, Run, Verdict, Worker, run_checks

RUN = Run("approval", "plan", "build", "seed", "attempt")
REQUEST = {"method": "GET", "path": "/items", "status": 200}
STEP = {"condition": "ready", "action": "open", "expectation": "visible"}


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def test_unsafe_plan_is_rejected(self):
        for change in [
            {"path": "//example.com"}, {"path": "/\nGET /"}, {"status": True},
            {"json": {"input": "{{secret}}"}}, {"headers": {}},
            {"assertions": {'$.a"\n': 1}}, {"method": "GET\n"},
        ]:
            with self.assertRaises(ValueError):
                render_hurl([{**REQUEST, **change}], 80)

    async def test_hurl_binary(self):
        captured = []

        async def respond(reader, writer):
            captured.append(await reader.readuntil(b"\r\n\r\n"))
            body = b'{"data":[{"active":true}]}'
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                         b"Connection: close\r\n\r\n" + body)
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(respond, "127.0.0.1", 0)
        execute = partial(hurl_batch, port=server.sockets[0].getsockname()[1])
        worker = Worker(RUN, Engine.API, "local")

        async def verify(value):
            step = {**REQUEST, "assertions": {"$.data[0].active": value}}
            check = Check("R", "case", Engine.API, json.dumps([REQUEST, step]))
            return await run_checks(RUN, (check,), frozenset(), (worker,), execute, timeout=5)

        async with server:
            report = await verify(True)
            if report.verdict != Verdict.PASS:
                # Synthetic fixture only. Never print real worker output.
                probe = await asyncio.create_subprocess_exec(
                    "hurl", "--max-time", "15", "-", stdin=asyncio.subprocess.PIPE
                )
                await probe.communicate(render_hurl([REQUEST], execute.keywords["port"]).encode())
            self.assertEqual(report.verdict, Verdict.PASS, report)
            self.assertEqual((await verify(1)).verdict, Verdict.DEFECT)
            self.assertEqual(len(captured), 4)
        self.assertEqual((await verify(True)).verdict, Verdict.HOLD)

    def test_browser_hook_screenshots_and_errors(self):
        worker = Worker(RUN, Engine.BROWSER, "local")
        session = SimpleNamespace(page=object())
        shots = []

        def capture(page, index, when):
            self.assertIs(page, session.page)
            shots.append((index, when))
            return f"{index}/{when}"

        def execute(current, steps, assertion, hooks):
            self.assertTrue(assertion)
            self.assertIs(current, session)
            if steps[0].action == "report":
                hooks[0](object())
            if steps[0].action == "error":
                raise RuntimeError()

        def verify(step):
            check = Check("R", "case", Engine.BROWSER, json.dumps([step, STEP]))
            return browser_check(worker, check, session, capture)

        fake = SimpleNamespace(Step=SimpleNamespace, WebTestPilot=SimpleNamespace(run=execute))
        with patch.dict(sys.modules, webtestpilot=fake):
            with self.assertRaises(ValueError):
                verify({**STEP, "expectation": " "})
            self.assertFalse(shots)
            self.assertEqual(verify(STEP).verdict, Verdict.PASS)
            self.assertEqual(shots, [(0, "before"), (0, "after"), (1, "before"), (1, "after")])
            shots.clear()
            self.assertEqual(verify({**STEP, "action": "report"}).verdict, Verdict.HOLD)
            self.assertEqual(len(shots), 2)
            with self.assertRaises(RuntimeError):
                verify({**STEP, "action": "error"})
            self.assertEqual(shots[-1], (0, "after"))
