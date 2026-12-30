"""A fixed HTTP test language; no model-selected code, commands or destinations."""

import json

from dev_agent.platform.shared.http_contract import (
    Case,
    Coverage,
    Expected,
    Plan,
    Step,
    Strict,
    approved_denials,
    approved_plan,
    body_lengths,
    digest,
    materialize_body,
    materialize_case,
    required_lengths,
    scenarios,
    validate_http,
)


def validate(payload, document, implementation=None, *, public_data=None, require_public_data=False):
    browser=isinstance(payload,dict) and payload.get('schema_version') in (5,6)
    if implementation is not None:
        ui=implementation.get('interface') in ('browser-ui','browser-static')
        if ui!=browser:
            raise ValueError('Verification interface does not match the generated application')
    if browser:
        from dev_agent.engines.qa.verification import browser_plan
        return browser_plan.validate(payload,document,allow_storage=(implementation or {}).get('storage')=='localStorage',
                                     public_data=public_data,require_public_data=require_public_data)
    return validate_http(payload, document)


def evaluate(plan, evidence):
    """Compute outcomes from responses. Never accept a model's pass/fail flag."""
    if plan['schema_version'] in (5,6):
        from dev_agent.engines.qa.verification import browser_plan
        return browser_plan.evaluate(plan,evidence)
    if not isinstance(evidence, dict) or set(evidence) != {"cases"} or not isinstance(evidence["cases"], list):
        raise ValueError("Missing executed HTTP evidence")
    rows = evidence["cases"]
    if len(rows) != len(plan["cases"]):
        raise ValueError("Unexecuted scenarios cannot pass")
    results = []
    for case, row in zip(plan["cases"], rows):
        if not isinstance(row, dict) or set(row) != {"id", "responses"} or row["id"] != case["id"]:
            raise ValueError("Evidence scenario mismatch")
        if not isinstance(row["responses"], list) or len(row["responses"]) != len(case["steps"]):
            raise ValueError("Unexecuted requests cannot pass")
        matches = []
        concrete = materialize_case(case, sampled=plan["schema_version"] >= 2)
        for step, actual in zip(concrete["steps"], row["responses"]):
            if (not isinstance(actual, dict) or set(actual) != {"status", "content_type", "body", "error"}
                    or not isinstance(actual["body"], str) or len(actual["body"]) > 65536
                    or not isinstance(actual["content_type"], str) or len(actual["content_type"]) > 200
                    or not isinstance(actual["error"], str) or len(actual["error"]) > 1000
                    or type(actual["status"]) is not int):
                raise ValueError("Invalid HTTP observation")
            expected = step["expected"]
            body = actual["body"]
            try:
                if expected["format"] == "json":
                    body = json.loads(body)
                equal = digest(body) == digest(expected["body"])
            except (ValueError, TypeError):
                equal = False
            matches.append(not actual["error"] and actual["status"] == expected["status"]
                           and actual["content_type"].split(";")[0].strip().lower() == expected["content_type"].lower()
                           and equal)
        results.append({"id": case["id"], "passed": all(matches), "responses": row["responses"]})
    return results


__all__ = [
    "Strict",
    "Expected",
    "Step",
    "Coverage",
    "Case",
    "Plan",
    "digest",
    "scenarios",
    "approved_denials",
    "required_lengths",
    "materialize_body",
    "materialize_case",
    "body_lengths",
    "approved_plan",
    "validate",
    "evaluate",
]
