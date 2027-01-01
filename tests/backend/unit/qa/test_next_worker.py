import unittest
from unittest.mock import patch
from dev_agent.engines.qa.next import provider, worker


class NextWorkerTest(unittest.TestCase):
    def test_invalid_plan_is_a_structured_hold(self):
        import io
        with patch.object(worker, "handle", side_effect=[worker.PlanHeld("Unapproved server error"), True]) as handle, \
                patch("sys.argv", ["worker", "prepare"]), patch("sys.stdin", io.StringIO("{}")), \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            worker.main()
            self.assertEqual(handle.call_args.args[0], "hold")
            self.assertIn("서버 오류", handle.call_args.args[1]["reason"])
            self.assertIn('"held": true', out.getvalue())

    def test_mode_is_explicit_and_defaults_to_independent(self):
        import os
        from dev_agent.engines.qa.next.config import active
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(active())
            os.environ["QA_NEXT_ACTIVE"] = "0"
            self.assertFalse(active())
            os.environ["QA_NEXT_ACTIVE"] = "invalid"
            with self.assertRaises(ValueError):
                active()

    def test_generation_bound_to_approval_and_file_contents(self):
        generation = dict(
            document_id="D", document_version=2, document={"content": "v2"},
            files={"a": "a"},
            files_sha256={"a": "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb"},
        )
        row = {"origin_hash": worker.origin_hash(generation)}
        worker.check_origin(row, generation)
        for changes in [{"document_version": 3}, {"files": {"a": "z"}}, {"document_id": "E"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                worker.check_origin(row, generation | changes)

    def test_ordering_per_engine_and_replay(self):
        first = dict(id="R:1:1", engine="browser", actual="ready", image="1.png",
                     status="passed", repeat=False)
        second = first | dict(id="R:1:2", status="failed")
        api = dict(id="R:1:3", engine="api", actual="HTTP 204", status="passed", repeat=False)
        plan = [first, second, api]
        repeat = [first | {"repeat": True}, second | {"repeat": True}]
        worker.check_sequence(plan, [api, first, second, *repeat])
        worker.check_sequence(plan, [first, api, second, *repeat])
        invalid = [
            [second], [first, first], [first, *repeat], [first, second, second],
            [first, second, *repeat, *repeat], [first | {"image": ""}],
            [api | {"actual": " "}], [api | {"repeat": 0}], [api | {"status": "ok"}],
            [first | {"status": "held"}, second],
        ]
        for records in invalid:
            with self.subTest(records=records), self.assertRaises(ValueError):
                worker.check_sequence(plan, records)

    def test_build_identity(self):
        self.assertEqual(
            worker.digest({"x": "1", "y": "2"}), worker.digest({"y": "2", "x": "1"})
        )
        self.assertNotEqual(worker.digest({"x": "1"}), worker.digest({"x": "2"}))

    def test_no_remote_image(self):
        with patch.object(
            provider.model, "base_url", return_value="http://127.0.0.1:9000/v1"
        ):
            with self.assertRaises(ValueError):
                provider.infer(
                    "vision",
                    {
                        "messages": [
                            {
                                "content": [
                                    {
                                        "type": "image_url",
                                        "image_url": {"url": "https://example.org/"},
                                    }
                                ]
                            }
                        ]
                    },
                )

    def test_unknown_role(self):
        with self.assertRaises(ValueError):
            provider.infer("unassigned", {})
