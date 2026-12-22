import json
import unittest
from unittest.mock import Mock

from dev_agent.qa_next.planner import PlanHeld, generate_plan, validate_plan


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.cases = [
            dict(kind="normal", steps=["Open", "Export"], expected="Downloaded"),
            dict(kind="exception", steps=["Export empty"], expected="No records"),
            dict(kind="permission", steps=["Guest exports"], expected="HTTP 403"),
        ]
        self.approved = {"requirements": [dict(id="R1", title="Exports",
                                               description="Invoices", scenarios=self.cases)]}
        self.rows = [
            dict(case="R1:1", source_step=1, engine="browser", action="Click Invoices",
                 condition="Invoices link visible", expected="Export visible"),
            dict(case="R1:1", source_step=2, engine="browser", action="Click Export",
                 condition="Export visible", expected="Downloaded"),
            dict(case="R1:2", source_step=1, engine="api", action="Request empty export",
                 method="GET", path="/export", expected="No records", status_code=200,
                 assertions={"$.count": 0}),
            dict(case="R1:3", source_step=1, engine="api", action="Request as guest",
                 method="GET", path="/export", expected="HTTP 403", status_code=403),
        ]

    def test_bounded_regeneration_and_replay(self):
        model = Mock(side_effect=["not JSON", json.dumps(self.rows[:-1]), json.dumps(self.rows)])
        plan = generate_plan(self.approved, model)
        self.assertEqual(model.call_count, 3)
        self.assertEqual(plan[-1]["id"], "R1:3:1")
        self.assertEqual(validate_plan(self.approved, plan), plan)
        plan[0]["kind"] = "permission"
        with self.assertRaises(PlanHeld):
            validate_plan(self.approved, plan)

    def test_invalid_plans_never_execute(self):
        for rows in (self.rows[1:], self.rows + self.rows,
                     [*self.rows[:-1], dict(self.rows[0], case="R1:3", expected="HTTP 403")],
                     *([*self.rows[:-1], dict(self.rows[-1], **changes)] for changes in (
                         dict(status_code=404), dict(expected="Allowed"), dict(path="//remote"),
                         dict(path="/../api"), dict(headers={"Authorization": "token"})))):
            with self.subTest(rows=rows):
                model = Mock(return_value=json.dumps(rows))
                with self.assertRaises(PlanHeld):
                    generate_plan(self.approved, model)
                self.assertEqual(model.call_count, 3)

    def test_role_unavailable_does_not_switch_model(self):
        model = Mock(side_effect=TimeoutError())
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, model)
        model.assert_called_once()

    def test_rejects_omitted_requirement_category_before_inference(self):
        self.cases.pop()
        model = Mock()
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, model)
        model.assert_not_called()

    def test_explicit_http_operation_bound_on_generation_and_replay(self):
        self.cases[-1]["steps"] = ["POST /reports"]
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, Mock(return_value=json.dumps(self.rows)))
        self.rows[-1].update(method="POST", path="/reports")
        plan = generate_plan(self.approved, Mock(return_value=json.dumps(self.rows)))
        substitute = [*self.rows, dict(self.rows[-1], path="/unrelated")]
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, Mock(return_value=json.dumps(substitute)))
        plan[-1]["path"] = "/unrelated"
        with self.assertRaises(PlanHeld):
            validate_plan(self.approved, plan)

    def test_unrelated_denial_cannot_cover_successful_guest_access(self):
        self.cases[-1]["expected"] = self.rows[-1]["expected"] = "접근 거부"
        rows = [*self.rows, dict(self.rows[-1], status_code=200, assertions={"$.ok": True})]
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, Mock(return_value=json.dumps(rows)))

    def test_server_failure_not_accepted_as_expected_exception(self):
        self.rows[2].update(status_code=500, assertions={})
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, Mock(return_value=json.dumps(self.rows)))

    def test_terminal_api_status_must_match_explicit_status(self):
        self.rows[2].update(expected="HTTP 422", status_code=400)
        self.cases[1]["expected"] = "HTTP 422"
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, Mock(return_value=json.dumps(self.rows)))

    def test_approved_contract_bound_without_exposing_headers(self):
        self.cases[2]["http_checks"] = [dict(source="Guest exports", request=dict(
            method="POST", path="/downloads", headers={"X-Role": "private-value"},
            body={"name": {"$sample_text": 4}},
            expected=dict(status=403, content_type="text/plain", format="text", body="Denied")))]
        self.rows[-1] = dict(case="R1:3", source_step=1, engine="api",
                             action="Request as guest", expected="HTTP 403")
        model = Mock(return_value=json.dumps(self.rows))
        plan = generate_plan(self.approved, model)
        self.assertNotIn("private-value", model.call_args.args[0])
        self.assertEqual(plan[-1]["json"], {"name": "0123"})
        self.assertEqual(plan, validate_plan(self.approved, plan))
        plan[-1]["response_body"] = ""
        with self.assertRaises(PlanHeld):
            validate_plan(self.approved, plan)
