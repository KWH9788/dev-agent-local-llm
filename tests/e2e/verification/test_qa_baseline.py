import unittest

from qa_baseline import report


def run_row(steps, missing=()):
    return dict(plan="same", seconds=2, results=[
        dict(id="REQ-001:1", passed=not (steps or missing),
             mismatch_steps=steps, incomplete_steps=missing)])


class BaselineTest(unittest.TestCase):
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
