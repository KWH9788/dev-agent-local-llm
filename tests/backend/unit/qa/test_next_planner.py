import json
import unittest
from unittest.mock import Mock

from dev_agent.engines.qa.next.policy import bind_requirement, browser_action, described_control
from dev_agent.engines.qa.next.planner import PlanHeld, generate_plan, validate_plan


class PlannerTests(unittest.TestCase):
    def test_approved_names_shared_without_implementation_or_unapproved_examples(self):
        from dev_agent.engines.development.generation.ui_contract import control_names
        doc = {"out_of_scope": ["‘비밀’ 버튼"], "requirements": [{"scenarios": [
            {"steps": ["‘받는 사람’ 입력란에 값을 넣는다.", "‘전송’ 버튼을 누른다.", "‘전송’ 버튼을 누른다."]}]}]}
        self.assertEqual(control_names(doc), {"field": ["받는 사람"], "button": ["전송"]})

    def test_input_visibility_is_not_a_line_or_an_input_value(self):
        from dev_agent.engines.qa.next.policy import visible_field
        for text in ("The 연락처 입력창 is visible.", "‘연락처’ 입력란이 보인다."):
            self.assertEqual(bind_requirement(None, text), dict(scope="visible_field", key="연락처", value=""))
        self.assertIsNone(bind_requirement(None, "The 연락처 입력창 is not visible."))
        self.assertEqual(visible_field("연락처", [{"key": "연락처:", "value": ""}])["status"], "pass")
        for names in ([], ["연락처", "연락처"], ["추가 연락처"]):
            with self.assertRaises(ValueError):
                visible_field("연락처", [{"key": name} for name in names])

    def test_delta_requires_a_single_named_value_before_and_after(self):
        from dev_agent.engines.qa.next.policy import numeric_change, compare_change
        spec = numeric_change("수량 값이 2 증가한다.")
        self.assertIsNone(numeric_change("수량 값이 2 증가하고 안내가 표시된다."))
        self.assertIsNone(numeric_change("수량 값이 2 증가하지 않는다."))
        def page(*lines):
            return {"lines": list(lines), "field": []}
        before = page("수량: 3", "비용: 3")
        self.assertEqual(compare_change(spec, before, page("수량: 5"))["status"], "pass")
        self.assertEqual(compare_change(spec, before, page("수량: 4"))["status"], "fail")
        for incomplete in (page("5"), page("비용: 5"), page("수량: 5", "수량: 5")):
            with self.assertRaises(ValueError):
                compare_change(spec, before, incomplete)

    def test_server_status_schema_isolated_by_approved_scenario(self):
        from dev_agent.engines.qa.next.plan_format import Slot, plan_schema
        slots = {"S1": Slot("a", 1, "mixed", None), "S2": Slot("a", 2, "mixed", "HTTP 503"),
                 "S3": Slot("b", 1, "mixed", None)}
        schema = plan_schema(slots)
        for slot in ("S1", "S2", "S3"):
            shape = schema["$defs"][schema["properties"][slot]["$ref"].split("/")[-1]]
            actions = shape["properties"]["before"] if slot == "S2" else shape
            codes = actions["items"]["anyOf"][-1]["properties"]["status_code"]["enum"]
            self.assertIn(204, codes)
            self.assertNotIn(500, codes)
            self.assertEqual(503 in codes, slot != "S3")

    def test_retry_only_truncated_response_from_configured_model(self):
        from dev_agent.engines.qa.next.provider import complete, CompletionRejected
        def reply(model, reason):
            return {"model": model, "choices": [{"finish_reason": reason}]}
        send = Mock(side_effect=[reply("local", "length"), reply("local", "stop")])
        self.assertEqual(complete(send, {"max_tokens": 2048}, "local"), reply("local", "stop"))
        self.assertEqual([call.args[0]["max_tokens"] for call in send.call_args_list], [2048, 4096])
        for model, reason in (("other", "length"), ("local", "blocked")):
            send = Mock(return_value=reply(model, reason))
            with self.assertRaises(CompletionRejected):
                complete(send, {"max_tokens": 2048}, "local")
            send.assert_called_once()

    def test_state_transition_is_not_an_exact_control_name(self):
        from dev_agent.engines.qa.next.policy import grounded_scope
        self.assertFalse(grounded_scope("button", "타이머 실행"))
        self.assertTrue(grounded_scope("button", "시작 버튼이 보인다."))
        self.assertFalse(grounded_scope("message", "The value increases by one."))

    def test_unicode_predicate_and_message_are_readable_by_local_model(self):
        from dev_agent.engines.qa.next.policy import predicate_request, request_payload
        for payload in (predicate_request("이름 필드에 새 값이 표시됨"),
                        request_payload("judge", "verify", {"messages": ["이름 오류"]})):
            self.assertIn("이름", payload["messages"][1]["content"])

    def test_nonterminal_input_checkpoint_requires_its_own_fill_action(self):
        from dev_agent.engines.qa.next.plan_format import PlanFormatError, Slot, decode_plan
        slots = {"S1": Slot("a", 1, "browser", "이름 입력 완료")}
        row = dict(engine="browser", op="Observe", condition="Page ready")
        for action in (row, dict(row, op="Click", label="이름"), dict(row, op="Fill", label="주소", value="x")):
            group = dict(before=[dict(action, expected="이름 입력 완료")], last=row)
            with self.assertRaisesRegex(PlanFormatError, "Fill"):
                decode_plan(json.dumps({"S1": group}), slots)
        group = dict(before=[dict(row, op="Fill", label="이름", value="x", expected="이름 입력 완료")], last=row)
        result = json.loads(decode_plan(json.dumps({"S1": group}), slots))
        self.assertEqual(result[-1]["expected"], "이름 입력 완료")

    def test_literal_korean_control_visibility_is_scoped(self):
        for role, name in (("버튼", "button"), ("탭", "tab"), ("제목", "heading")):
            self.assertEqual(bind_requirement(None, f"‘검색’ {role}이 표시된다."),
                             dict(scope=name, key="", value="검색"))
        self.assertIsNone(bind_requirement(None, "검색 버튼이 표시되지 않는다."))

    def test_input_checkpoint_requires_matching_label_and_value(self):
        from dev_agent.engines.qa.next.policy import prepare_predicates
        judge = Mock(return_value={"choices": [{"message": {"content": '{"scope":"unknown"}'}}]})
        step = dict(engine="browser", action="Fill City = Oslo", expected="City 입력 완료")
        other = dict(step, action="Fill Country = Oslo")
        rows = prepare_predicates([step, other, dict(step, action="Fill City = Lima")], judge)
        self.assertEqual(rows[0]["predicate"], dict(scope="field", key="City", value="Oslo"))
        self.assertEqual(rows[1]["predicate"]["scope"], "unknown")
        self.assertEqual(rows[2]["predicate"]["value"], "Lima")

    def test_tab_is_not_an_entire_line_of_text(self):
        self.assertEqual(bind_requirement(None, "The History tab is visible."),
                         dict(scope="tab", key="", value="History"))

    def test_prepare_predicates_before_browser_without_mutating_approved_plan(self):
        from dev_agent.engines.qa.next.policy import prepare_predicates
        inferred = {"scope": "field", "key": "Name", "value": "Sky"}
        judge = Mock(return_value={"choices": [{"message": {"content": json.dumps(inferred)}}]})
        step = {"engine": "browser", "expected": "Name field contains Sky."}
        api = {"engine": "api", "expected": "Success"}
        plan = [step, api, dict(step), dict(step, expected="The Save button is visible.")]
        prepared = prepare_predicates(plan, judge)
        self.assertTrue(all("predicate" not in item for item in plan))
        self.assertEqual(prepared[1], api)
        self.assertEqual(prepared[0]["predicate"], inferred)
        self.assertEqual(prepared[2]["predicate"], inferred)
        self.assertEqual(prepared[3]["predicate"]["scope"], "button")
        judge.assert_called_once()
        role, payload = judge.call_args.args
        self.assertEqual(role, "judge")
        self.assertEqual(json.loads(payload["messages"][1]["content"]), step["expected"])

    def test_literal_predicates_skip_judge_and_other_forms_call_once(self):
        from dev_agent.engines.qa.next.policy import resolve_predicate
        judge = Mock(return_value={"scope": "unknown"})
        for text, scope in [("The Archive heading is visible.", "heading"),
                            ("The list contains Birch.", "items"),
                            ("The Save button is visible.", "button")]:
            self.assertEqual(resolve_predicate(text, judge)["scope"], scope)
        judge.assert_not_called()
        self.assertEqual(resolve_predicate("A warning appears.", judge), judge.return_value)
        judge.assert_called_once_with("A warning appears.")

    def test_list_evidence_cannot_come_from_a_table(self):
        from dev_agent.engines.qa.next.policy import item_values
        evidence = {"table": [{"rows": [["wrong"]]}], "lists": [["right"]]}
        self.assertEqual(item_values(evidence), ["right"])
        for lists in ([], [[], ["right"]]):
            with self.assertRaises(ValueError):
                item_values(dict(evidence, lists=lists))

    def test_inference_prepares_shared_roles_before_request(self):
        from unittest.mock import patch
        from dev_agent.engines.qa.next import provider
        import os
        env = {"CODE_MODEL_URL": "http://127.0.0.1:8001/v1", "QA_VISION_MODEL_URL": "",
               "VERIFICATION_MODEL_URL": "http://127.0.0.1:8001/v1/"}
        with patch.dict(os.environ, env), patch.object(provider.model, "base_url", return_value="http://127.0.0.1:8001/v1"), \
                patch("dev_agent.platform.models.model_runtime.prepare") as prepare, \
                patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = OSError("offline")
            for role, target in (("vision", "document"), ("judge", "code"), ("click", "document"),
                                 ("planner", "code"), ("gen", "document")):
                prepare.reset_mock()
                with self.assertRaises(OSError):
                    provider.infer(role, {"messages": []})
                prepare.assert_called_once_with(target)
            with patch.dict(os.environ, QA_VISION_MODEL_URL="http://127.0.0.1:8002/v1"):
                prepare.reset_mock()
                with self.assertRaises(OSError):
                    provider.infer("vision", {"messages": []})
                prepare.assert_not_called()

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

    def test_explicit_control_mismatch_is_regenerated_before_execution(self):
        self.cases[0]["steps"][1] = "‘Export’ 버튼을 클릭한다."
        wrong = [self.rows[0], dict(self.rows[1], action="Click Download"), *self.rows[2:]]
        model = Mock(side_effect=[json.dumps(wrong), json.dumps(self.rows)])
        self.assertEqual(generate_plan(self.approved, model)[1]["action"], "Click Export")
        self.assertEqual(model.call_count, 2)
        self.assertIn('"button": ["Export"]', model.call_args.args[0])

    def test_control_caption_requires_role_exact_token_and_unique_target(self):
        from dev_agent.engines.qa.next.policy import caption_target
        controls = [{"name": "−2", "role": "button"}, {"name": "+2", "role": "button"}]
        self.assertEqual(caption_target("확대(+2) 버튼", controls), controls[1])
        self.assertEqual(caption_target("확대 버튼", [{"name": "확대", "role": "button"}])["name"], "확대")
        for invalid in (controls + controls, [{"name": "+2", "role": "link"}],
                        [{"name": "+20", "role": "button"}], controls + [{"name": "확대", "role": "button"}]):
            with self.assertRaises(ValueError):
                caption_target("확대(+2) 버튼", invalid)
        self.assertIsNone(caption_target("보고서", controls))
        self.assertIsNone(caption_target("보기(삭제) 버튼", controls))

    def test_requirement_title_is_not_a_visible_heading_contract(self):
        wrong = [dict(self.rows[0], action="Observe", expected="The Exports title is visible."), *self.rows[1:]]
        model = Mock(side_effect=[json.dumps(wrong), json.dumps(self.rows)])
        self.assertEqual(generate_plan(self.approved, model)[0]["action"], "Click Invoices")
        self.assertEqual(model.call_count, 2)

    def test_role_suffix_requires_unique_exact_field_and_preserves_literal(self):
        from dev_agent.engines.qa.next.policy import visible_field, input_checkpoint
        fields = [{"key": "항목:", "value": "A"}]
        self.assertEqual(visible_field("항목 입력란", fields)["quote"], "항목:")
        self.assertEqual(visible_field("항목 입력란", fields + [{"key": "항목 입력란"}])["quote"], "항목 입력란")
        with self.assertRaises(ValueError):
            visible_field("항목 입력란", fields * 2)
        for other in ("다른 항목 입력란", "항목 입력란을 선택", "항목 드롭다운"):
            with self.assertRaises(ValueError):
                visible_field(other, fields)
        self.assertEqual(input_checkpoint('FillExact 항목 입력란 = ""', "항목 입력란을 비워두고")["value"], "")
        self.assertIsNone(input_checkpoint("Fill 항목 입력란 = A", "항목 입력란을 비워두고"))
        self.assertIsNone(input_checkpoint("Fill 항목 입력란 = A", "항목 입력란에 B 입력"))

    def test_initial_readiness_observes_approved_next_button_not_invented_title(self):
        self.cases[0]["steps"] = ["앱 초기화", "확대(+2) 버튼 클릭"]
        rows = [dict(self.rows[0], action="Observe", condition="Page ready", expected="The Exports title is visible."),
                dict(self.rows[1], action="Click 확대(+2) 버튼"), *self.rows[2:]]
        plan = generate_plan(self.approved, Mock(return_value=json.dumps(rows)))
        self.assertEqual(plan[0]["expected"], "The +2 button is visible.")
        self.assertEqual(plan[1]["expected"], self.cases[0]["expected"])
        self.assertEqual(validate_plan(self.approved, plan), plan)

    def test_readiness_binds_only_the_actual_next_approved_action(self):
        from dev_agent.engines.qa.next.planner import _initial_control
        row = dict(id="a:1", action="Observe", condition="Page ready", source_step=1)
        following = dict(id="a:2", action="Click 보내기", source_step=2, engine="browser")
        case = {"steps": ["페이지 열기", "‘보내기’ 버튼을 누른다."]}
        self.assertEqual(_initial_control(row, case, following), "The 보내기 button is visible.")
        self.assertIsNone(_initial_control(row, case, dict(following, action="Click 취소")))
        self.assertIsNone(_initial_control(row, case, dict(following, id="b:2")))
        case["steps"][0] = "페이지 제목 확인"
        self.assertIsNone(_initial_control(row, case, following))

    def test_approved_tab_role_corrects_only_generated_checkpoints(self):
        self.cases[0]["steps"] = ["화면 열기", "‘주문 탭’으로 이동한다."]
        self.cases[0]["expected"] = "The 결제 button is visible."
        rows = [dict(self.rows[0], action="Observe", condition="Page ready", expected="The 주문 탭 button is visible."),
                dict(self.rows[1], action="Click 주문 탭", condition="The 주문 탭 button is visible.",
                     expected=self.cases[0]["expected"]), *self.rows[2:]]
        plan = generate_plan(self.approved, Mock(return_value=json.dumps(rows)))
        self.assertEqual(plan[0]["expected"], "The 주문 탭 tab is visible.")
        self.assertEqual(plan[1]["condition"], plan[0]["expected"])
        self.assertEqual(plan[1]["expected"], self.cases[0]["expected"])
        self.assertEqual(validate_plan(self.approved, plan), plan)

    def test_starting_state_is_preserved_not_replaced_by_title_or_next_control(self):
        self.cases[0]["steps"] = ["현재 수량이 12일 때", "감소(−2) 버튼 클릭"]
        rows = [dict(self.rows[0], action="Observe", condition="Page ready", expected="The Exports heading is visible."),
                dict(self.rows[1], action="Click 감소(−2) 버튼", condition="The 감소(−2) 버튼 button is visible."),
                *self.rows[2:]]
        plan = generate_plan(self.approved, Mock(return_value=json.dumps(rows)))
        self.assertEqual(plan[0]["expected"], "현재 수량이 12일 때")
        self.assertEqual(plan[1]["expected"], "Downloaded")
        self.assertEqual(validate_plan(self.approved, plan), plan)

    def test_missing_starting_value_never_becomes_a_confirmed_defect(self):
        from dev_agent.engines.qa.next.policy import initial_number
        spec = bind_requirement(None, "현재 수량이 12일 때")
        for lines in [[], ["정원: 12"], ["수량: 10"], ["수량: 12", "수량: 12"]]:
            with self.assertRaises(ValueError):
                initial_number(spec, dict(lines=lines, field=[], numeric_outputs=["12"]))
        self.assertEqual(initial_number(spec, dict(lines=["수량: 12"], field=[]))["status"], "pass")

    def test_structured_transport_binds_steps_and_replays(self):
        from dev_agent.engines.qa.next import provider
        from unittest.mock import patch

        groups = {}
        for i, row in enumerate(self.rows, 1):
            action = {k: v for k, v in row.items() if k not in ("case", "source_step")}
            if row["engine"] == "browser":
                action["op"] = "Click"
                action["label"] = action.pop("action").split()[1]
            if i == 1:
                groups["S1"] = [action]
            else:
                action.pop("expected")
                groups[f"S{i}"] = {"before": [], "last": action}

        def answer(value):
            return {"choices": [{"message": {"content": json.dumps(value)}}]}

        with patch.object(provider, "infer", return_value=answer(groups)) as infer:
            plan = generate_plan(self.approved, provider.plan_text)
            self.assertEqual(validate_plan(self.approved, plan), plan)
            schema = infer.call_args.args[1]["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["required"], list(groups))
            self.assertFalse(schema["additionalProperties"])
            self.assertNotIn("Upload", json.dumps(schema))
            self.assertIn("Uncheck", json.dumps(schema))
            self.assertEqual(plan[0]["action"], "Click Invoices")
            self.assertEqual(plan[1]["expected"], self.cases[0]["expected"])

        with self.subTest("direct denial"):
            key = schema["properties"]["S4"]["$ref"].split("/")[-1]
            terminal = schema["$defs"][key]["properties"]["last"]["anyOf"]
            self.assertEqual(len(terminal), 1)
            self.assertEqual(terminal[0]["properties"]["engine"]["enum"], ["api"])
            self.assertEqual(terminal[0]["properties"]["status_code"]["enum"], [403])

        with self.subTest("per-engine final checkpoints"):
            mixed = dict(groups, S4={"before": [groups["S1"][0]], "last": groups["S4"]["last"]})
            with patch.object(provider, "infer", return_value=answer(mixed)):
                plan = generate_plan(self.approved, provider.plan_text)
            self.assertEqual(plan[0]["expected"], "Export visible")
            self.assertEqual([row["expected"] for row in plan[-2:]], ["HTTP 403"] * 2)
            self.assertEqual(validate_plan(self.approved, plan), plan)
            plan[-2]["expected"] = "Changed"
            with self.assertRaises(PlanHeld):
                validate_plan(self.approved, plan)

        forged = dict(groups, S2={"before": [], "last": dict(groups["S2"]["last"], expected="Changed")})
        for invalid in (forged, {**groups, "extra": []}, {**groups, "S2": []}, {"S1": groups["S1"]},
                        *({**groups, "S1": [dict(groups["S1"][0], **change)]} for change in (
                            dict(op="Upload"), dict(op="Observe"), dict(label="A then click B"),
                            dict(source_step=1), dict(action="Click Invoices"), dict(value="hidden")))):
            with self.subTest(invalid=invalid), patch.object(provider, "infer", return_value=answer(invalid)) as infer:
                with self.assertRaises(PlanHeld):
                    generate_plan(self.approved, provider.plan_text)
                self.assertEqual(infer.call_count, 3)

    def test_denial_codes_are_scoped_and_enforced_without_schema_support(self):
        from dev_agent.engines.qa.next.plan_format import PlanFormatError, Slot, decode_plan, plan_schema

        slots = {"S1": Slot("a", 1, "mixed", "Denied", (401, 403)),
                 "S2": Slot("b", 1, "mixed", "HTTP 404", (404,))}
        schema = plan_schema(slots)
        self.assertNotEqual(schema["properties"]["S1"], schema["properties"]["S2"])
        denial = dict(engine="api", action="Guest access", method="GET", path="/private", status_code=403)
        for wrong in (dict(denial, status_code=200), denial,
                      dict(engine="browser", op="Observe", condition="Ready")):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(PlanFormatError, "S2.*API denial"):
                decode_plan(json.dumps({"S1": dict(before=[], last=denial),
                                        "S2": dict(before=[], last=wrong)}), slots)

    def test_api_checkpoint_bound_across_steps_when_browser_finishes(self):
        from dev_agent.engines.qa.next.plan_format import Slot, decode_plan

        slots = {"S1": Slot("a", 1, "mixed", None), "S2": Slot("a", 2, "mixed", "Approved")}
        api = dict(engine="api", action="Submit", method="POST", path="/save", status_code=204)
        ui = dict(engine="browser", condition="Ready", op="Observe")
        groups = {"S1": [dict(api, expected="First"), dict(api, expected="Paraphrased")],
                  "S2": dict(before=[], last=ui)}
        rows = json.loads(decode_plan(json.dumps(groups), slots))
        self.assertEqual([r["expected"] for r in rows], ["First", "Approved", "Approved"])

    def test_slot_decoder_rejects_duplicates_and_preserves_literals(self):
        from dev_agent.engines.qa.next.plan_format import PlanFormatError, Slot, decode_plan, plan_schema
        slots = {"S1": Slot("sample:1", 1, "browser", None), "S2": Slot("sample:2", 1, "contract", None)}
        schema = plan_schema(slots)
        self.assertNotIn("api", json.dumps(schema["$defs"]["browser"]))
        self.assertNotIn("method", json.dumps(schema["$defs"]["contract"]))
        field = dict(engine="browser", op="FillExact", label="사유", value="  ", condition="ready", expected="blank")
        check = dict(engine="api", action="Submit", expected="HTTP 400")
        raw = json.dumps({"S2": [check], "S1": [field]})
        first, second = json.loads(decode_plan(raw, slots))
        self.assertEqual(browser_action(first["action"]), ("fill", "사유", "  "))
        self.assertEqual(second["case"], "sample:2")
        for literal in ("   ", "a=b", ""):
            raw_fill = json.dumps({"S1": [dict(field, op="Fill", value=literal)], "S2": [check]})
            action = json.loads(decode_plan(raw_fill, slots))[0]["action"]
            self.assertEqual(browser_action(action), ("fill", "사유", literal))
        with self.assertRaisesRegex(PlanFormatError, "S1.*label"):
            decode_plan(json.dumps({"S1": [dict(field, label=" ")], "S2": [check]}), slots)
        for bad in ('{"S1":[],' + raw[1:], json.dumps({"S1": [check], "S2": [check]})):
            with self.assertRaises(PlanFormatError):
                decode_plan(bad, slots)

    def test_korean_fields_and_click_are_separate_replayable_actions(self):
        self.cases[0]["steps"][0] = "이름에 민수 입력, 지역에서 서울 선택 후 조회"
        actions = ["Fill 이름 = 민수", "Select 지역 = 서울", "Click 조회."]
        rows = [dict(self.rows[0], action=a, condition=c, expected=e)
                for a, c, e in zip(actions, ["이름 표시", "지역 표시", "조회 표시"],
                                   ["이름에 민수 표시", "서울 선택", "조회 결과 표시"])]
        plan = generate_plan(self.approved, Mock(return_value=json.dumps(rows + self.rows[1:])))
        self.assertEqual(validate_plan(self.approved, plan), plan)
        self.assertEqual([browser_action(row["action"]) for row in plan[:3]],
                         [("fill", "이름", "민수"), ("select", "지역", "서울"),
                          ("click", "조회", None)])
        self.assertEqual(bind_requirement({}, '"출력 내역" 제목이 보인다.'),
                         dict(scope="heading", key="", value="출력 내역"))

    def test_description_requires_complete_control_noun_and_verb(self):
        self.assertEqual(described_control("저장 후 닫기 버튼 클릭"), ("저장 후 닫기", "button"))
        self.assertEqual(described_control('"More info" 링크를 클릭한다'), ("More info", "link"))
        self.assertIsNone(described_control("취소 버튼"))
        self.assertIsNone(described_control("제출 버튼 클릭 취소"))

    def test_observe_is_read_only_and_cannot_replace_a_required_click(self):
        self.assertEqual(browser_action("Observe"), ("observe", "", None))
        self.cases[0]["steps"][0] = "내역 버튼 클릭"
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, lambda *_: json.dumps([dict(self.rows[0], action="Observe"), *self.rows[1:]]))

    def test_reload_is_required_on_the_correct_step_and_cannot_be_invented(self):
        rows = [dict(self.rows[0], action="Reload"), *self.rows[1:]]
        with self.assertRaises(PlanHeld):
            generate_plan(self.approved, lambda *_: json.dumps(rows))
        self.cases[0]["steps"][0] = "페이지를 새로고침합니다."
        plan = generate_plan(self.approved, lambda *_: json.dumps(rows))
        self.assertEqual(validate_plan(self.approved, plan), plan)
        for action in ("Observe", "Click Refresh", "Reload /other"):
            with self.subTest(action=action), self.assertRaises(PlanHeld):
                validate_plan(self.approved, [dict(plan[0], action=action), *plan[1:]])

    def test_exact_input_and_checkbox_actions(self):
        self.assertEqual(browser_action('FillExact 이름 = "   "'), ("fill", "이름", "   "))
        self.assertEqual(browser_action('FillExact 이름 = ""'), ("fill", "이름", ""))
        self.assertEqual(browser_action("Check 공개"), ("check", "공개", None))
        self.assertEqual(browser_action("Uncheck 공개"), ("uncheck", "공개", None))
        for action in ('FillExact 이름 = 3', 'FillExact 이름 = "a" then click Save',
                       "Check A then reload", "Uncheck A; Click B", "Click A and check B"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                browser_action(action)

    def test_unsupported_actions_never_fall_back_to_click(self):
        for action in ("Enter amount", "Click Save then click Close", "Select Region",
                       "Fill Name = ", "Upload file", "Click A; Click B"):
            with self.subTest(action=action), self.assertRaises(PlanHeld):
                rows = [dict(self.rows[0], action=action), *self.rows[1:]]
                generate_plan(self.approved, Mock(return_value=json.dumps(rows)))

    def test_separate_optional_lookup_does_not_turn_local_grant_into_denial(self):
        from dev_agent.engines.qa.next.planner import _browser_grant
        role = dict(name="단일 사용자", permissions=["로그인 없이 앱 접근", "문서 생성, 편집, 보관", "API 조회 (선택적)"])
        approved = dict(roles=[role], out_of_scope=["로그인 기능"])
        case = dict(kind="permission", steps=["단일 사용자가 문서 편집"], expected="본문이 변경된다.")
        self.assertTrue(_browser_grant(approved, case))
        for action in ("문서 반출", "API 조회", "문서 편집 HTTP POST /files"):
            self.assertFalse(_browser_grant(approved, dict(case, steps=["단일 사용자가 " + action])))
        role["permissions"].append("문서 편집 금지")
        self.assertFalse(_browser_grant(approved, case))

    def test_single_user_grant_is_exercised_in_browser_and_rebound(self):
        self.approved.update(roles=[dict(name="단일 사용자", permissions=["내보내기"])],
                             out_of_scope=["로그인 기능"])
        self.cases[-1].update(steps=["단일 사용자가 내보내기 버튼을 클릭한다."], expected="파일이 저장된다.")
        self.rows[-1] = dict(self.rows[0], case="R1:3", action="Click 내보내기", expected="파일이 저장된다.")
        model = Mock(return_value=json.dumps(self.rows))
        plan = generate_plan(self.approved, model)
        self.assertEqual(validate_plan(self.approved, plan), plan)
        self.assertIn('"source_step": 2', model.call_args.args[0])
        for expected in ("접근 거부", "다른 자료는 볼 수 없습니다.", "HTTP 403", "Access denied"):
            self.cases[-1]["expected"] = self.rows[-1]["expected"] = expected
            with self.subTest(expected=expected), self.assertRaises(PlanHeld):
                generate_plan(self.approved, Mock(return_value=json.dumps(self.rows)))
        self.cases[-1]["expected"] = "파일이 저장된다."
        for value in (["조회"], []):
            self.approved["roles"][0]["permissions"] = value
            with self.assertRaises(PlanHeld):
                validate_plan(self.approved, plan)
        self.approved["roles"][0]["permissions"] = ["내보내기"]
        self.cases[-1]["steps"] = ["로그인 없이 내보내기를 수행한다."]
        self.assertEqual(validate_plan(self.approved, plan), plan)
        for changes in (dict(action="Observe"), dict(action="Click 다른기능"), dict(engine="api", method="GET", path="/", status_code=403)):
            altered = [*plan[:-1], dict(plan[-1], **changes)]
            with self.assertRaises(PlanHeld):
                validate_plan(self.approved, altered)
        self.approved["roles"].append(dict(name="관리자", permissions=["관리"]))
        with self.assertRaises(PlanHeld):
            validate_plan(self.approved, plan)

    def test_final_failure_retains_safe_validation_reason(self):
        with self.assertRaisesRegex(PlanHeld, "Missing approved scenario"):
            generate_plan(self.approved, Mock(return_value=json.dumps(self.rows[:-1])))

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


class StabilityTests(unittest.TestCase):
    def test_select_and_field_contract(self):
        from dev_agent.engines.development.generation.ui_contract import required_actions
        assert list(required_actions("‘지역’ 드롭다운에서 서울을 선택한다")) == [("select", "지역")]
        assert list(required_actions("‘지역’ 필드에 서울을 입력한다")) == [("fill", "지역")]


    def test_numeric_target_needs_actual_change_and_unique_evidence(self):
        from dev_agent.engines.qa.next.policy import prepare_predicates, compare_change
        step = dict(engine="browser", action="Observe", expected="화면 중앙의 숫자가 12로 변경된다.")
        spec = prepare_predicates([step], lambda *_: 1 / 0)[0]["predicate"]
        def snap(*values):
            return {"center_numbers": list(values)}
        assert compare_change(spec, snap("8"), snap("12"))["status"] == "pass"
        assert compare_change(spec, snap("12"), snap("12"))["status"] == "fail"
        with unittest.TestCase().assertRaises(ValueError):
            compare_change(spec, snap("8"), snap("12", "11"))

    def test_selection_checkpoint_never_infers_or_substitutes_label(self):
        from dev_agent.engines.qa.next.policy import prepare_predicates, input_checkpoint
        step = dict(engine="browser", action="Select 분류 드롭다운 = 과일", expected="분류 드롭다운에서 '과일' 선택")
        assert prepare_predicates([step], lambda *_: 1 / 0)[0]["predicate"]["scope"] == "selection"
        assert input_checkpoint(step["action"], "분류 드롭다운에서 '채소' 선택") is None
