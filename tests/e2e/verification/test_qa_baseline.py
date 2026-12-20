import unittest

from qa_baseline import CONTROLS, report
from qa_repeat import compare, resources
from time import sleep
from copy import deepcopy


def sample():
    rows = {}
    for _, _, normal, size, defects in CONTROLS:
        for name in [normal, *defects]:
            rows[name] = dict(plan="same", files={"a": name}, seconds=2, results=[
                dict(id=f"REQ-001:{i}", passed=True, mismatch_steps=[], incomplete_steps=[])
                for i in range(1, size + 1)])
    return dict(report(rows), browser="test", viewport=[960, 640], timeout_seconds=420,
                retries=0, revision="same")


def run_row(steps, missing=()):
    return dict(plan="same", seconds=2, results=[
        dict(id="REQ-001:1", passed=not (steps or missing),
             mismatch_steps=steps, incomplete_steps=missing)])


class BaselineTest(unittest.TestCase):
    def test_host_sample(self):
        row = {}
        with resources(row):
            sleep(.2)
        self.assertGreater(row["peak_host_kib"], 0)
        self.assertIn("gpu_pct", row["host_samples"][0])

    def test_repeat(self):
        first = sample()
        second = deepcopy(first)
        for row in second["attempts"].values():
            row["seconds"] += 3
        second["attempts"]["setup-checkpoints"]["results"][0].update(passed=False, mismatch_steps=[2])
        second["attempts"]["storage-fixed"]["results"] = []
        result = compare(first, second)
        self.assertEqual(len(result["regressions"]), 6)
        self.assertEqual(result["paired"]["coverage"]["apps"], 3)
        self.assertEqual(result["paired"]["median_seconds"]["interval95"], [3, 3])
        self.assertIsNone(result["paired"]["severe"]["interval95"])
        second["attempts"]["storage-fixed"]["files"] = {}
        with self.assertRaises(ValueError):
            compare(first, second)

    def test_storage_includes_public_check(self):
        normal = run_row([])
        normal["results"] = [dict(normal["results"][0], id=f"REQ-001:{i}") for i in range(1, 6)]
        data = report({"storage-fixed": normal})["overall"]
        self.assertEqual(data["false_positive"]["total"], 7)
        self.assertEqual(data["coverage"]["total"], 15)
        normal["results"].pop()
        with self.assertRaises(ValueError):
            report({"storage-fixed": normal})

    def test_empty(self):
        data = report({})
        self.assertEqual(data["overall"]["reasons"], {"not_run": 7})
        self.assertEqual(data["overall"]["detection"]["rate"], 0)
        self.assertIsNone(data["stages"]["api"]["detection"]["rate"])
        self.assertIsNone(data["overall"]["seconds"]["p95"])

    def test_duplicate_wrong_step_and_incomplete(self):
        rows = {"setup-checkpoints": run_row([3]),
                "setup-help-hidden": run_row([7, 11]),
                "setup-export-stuck": run_row([5], [6])}
        data = report(rows)["apps"]["setup"]
        self.assertEqual(data["detection"]["rate"], .5)
        self.assertEqual(data["coverage"]["rate"], 2/3)
        self.assertEqual(data["false_positive"]["rate"], 1)
        self.assertEqual(data["false_share"]["rate"], 1/3)
        self.assertEqual(data["unresolved"], 1)
        self.assertEqual(data["unavailable"]["rate"], 1/3)

    def test_pair_integrity(self):
        rows = {"replacement-checkpoints": run_row([]),
                "replacement-stale-prefill": run_row([8])}
        self.assertEqual(report(rows)["apps"]["location"]["detection"]["rate"], 1)
        rows["replacement-checkpoints"]["plan"] = "changed"
        with self.assertRaises(ValueError):
            report(rows)


if __name__ == "__main__":
    unittest.main()
