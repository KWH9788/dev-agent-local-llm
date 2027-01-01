import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import qa_sandbox


class SandboxTests(unittest.TestCase):
    @patch("qa_sandbox._docker")
    def test_app_only_mount_and_cleanup_on_failure(self, docker):
        files = {"app.py": "print(1)", "README.md": "private", "test_app.py": "private",
                 "static/nested/page.html": "<h1>Hello</h1>", "../outside": "ignored"}
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with qa_sandbox.sandbox(files, "api") as execute:
                app, worker, ready = [item.args for item in docker.call_args_list]
                self.assertEqual(app[app.index("--network") + 1], "none")
                self.assertEqual(worker[worker.index("--network") + 1], f"container:{app[3]}")
                self.assertNotIn("--mount", worker)
                self.assertEqual(ready[:2], ("exec", worker[3]))
                directory = Path(app[app.index("--mount") + 1].split("src=")[1].split(",")[0])
                self.assertEqual({p.relative_to(directory).as_posix() for p in directory.rglob("*")
                                  if p.is_file()}, {"app.py", "static/nested/page.html"})
                with self.assertRaises(ValueError):
                    execute({"engine": "browser"})
                docker.return_value = b'{"status":"passed","actual":"HTTP 204"}'
                self.assertEqual(execute({"engine": "api"})["status"], "passed")
                raise RuntimeError("abort")
        self.assertFalse(directory.exists())
        self.assertEqual([item.args for item in docker.call_args_list[-2:]],
                         [("rm", "-f", worker[3]), ("rm", "-f", app[3])])

    @patch("qa_sandbox.threading.Timer")
    def test_browser_budget_excludes_managed_inference_only(self, timer):
        process = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(
            b'{"infer":"vision","payload":{}}\n{"status":"passed","actual":"visible"}\n'))
        def infer(role, payload):
            timer.return_value.cancel.assert_called_once()
            return {}
        with patch("qa_sandbox.time.monotonic", side_effect=[0, 10, 610]):
            qa_sandbox._browser(process, {}, infer)
        self.assertEqual([call.args[0] for call in timer.call_args_list], [360, 350])

    @patch("qa_sandbox.subprocess.Popen")
    @patch("qa_sandbox._docker")
    def test_persistent_browser_protocol(self, docker, popen):
        process = popen.return_value
        process.stdin = io.BytesIO()
        process.stdout = io.BytesIO(
            b'{"infer":"vision","payload":{"messages":[]}}\n'
            b'{"status":"passed","actual":"Screen","png":"YWJj"}\n'
            b'{"status":"failed","actual":"Missing"}\n'
            b'{"infer":"other","payload":{}}\n'
        )
        infer = Mock(return_value={"choices": []})
        with qa_sandbox.sandbox({"app.mjs": "void 0"}, "browser", infer=infer) as execute:
            step = {"engine": "browser"}
            self.assertEqual(execute(step)["png"], "YWJj")
            self.assertEqual(execute(step)["status"], "failed")
            self.assertEqual([json.loads(line) for line in process.stdin.getvalue().splitlines()],
                             [step, {"choices": []}, step])
            with self.assertRaises(ValueError):
                execute(step)
        infer.assert_called_once_with("vision", {"messages": []})
        popen.assert_called_once()
        process.kill.assert_called_once()

    @patch("qa_sandbox._docker")
    def test_bad_entrypoint_never_reaches_docker(self, docker):
        with self.assertRaises(ValueError):
            with qa_sandbox.sandbox({"app.py": "", "app.mjs": ""}, "api"):
                self.fail("ambiguous runtime")
        docker.assert_not_called()
