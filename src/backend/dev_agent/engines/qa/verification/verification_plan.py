"""A fixed HTTP test language; no model-selected code, commands or destinations."""

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Expected(Strict):
    status: int = Field(ge=100, le=599)
    content_type: str = Field(min_length=1, max_length=200)
    format: Literal["json", "text"]
    body: Any


class Step(Strict):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    path: str = Field(min_length=1, max_length=2000)
    headers: dict[str, str] = Field(max_length=30)
    body: Any
    expected: Expected

    @field_validator("path")
    @classmethod
    def local_path(cls, value):
        if not value.startswith("/") or value.startswith("//") or any(ord(c) < 32 for c in value):
            raise ValueError("Only a local HTTP request path is supported")
        return value

    @field_validator("headers")
    @classmethod
    def safe_headers(cls, values):
        for key, value in values.items():
            if (not re.fullmatch(r"[A-Za-z0-9-]+", key) or "\r" in value or "\n" in value
                    or len(value) > 4000 or key.lower() in ("host", "content-length", "transfer-encoding", "connection")):
                raise ValueError("Unsupported HTTP header")
        return values


class Coverage(Strict):
    source_step: int = Field(ge=1)
    request_indices: list[int] = Field(min_length=1, max_length=20)
    rationale: str = Field(min_length=1, max_length=2000)


class Case(Strict):
    id: str
    steps: list[Step] = Field(min_length=1, max_length=20)
    coverage: list[Coverage] | None = None


class Plan(Strict):
    schema_version: Literal[1, 2, 3, 4]
    contract_sha256: str | None = None
    cases: list[Case] = Field(min_length=1, max_length=200)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def scenarios(document):
    return {f'{requirement["id"]}:{index}': {"requirement_id": requirement["id"], **scenario}
            for requirement in document["content"]["requirements"]
            for index, scenario in enumerate(requirement["scenarios"], 1)}


def approved_denials(scenario):
    explicit = sorted({int(value) for value in re.findall(r"(?<!\d)(401|403|404)(?!\d)", scenario["expected"])})
    return explicit or [401, 403, 404]


def required_lengths(scenario):
    return sorted({int(value) for step in scenario["steps"]
                   for value in re.findall(r"(?<!\d)([1-9]\d{0,3})\s*(?:자|characters?\b)", step)})


def materialize_body(value):
    if isinstance(value, dict):
        if set(value) == {"$sample_text"}:
            length = value["$sample_text"]
            if type(length) is not int or not 1 <= length <= 9999:
                raise ValueError("Sample text length must be an integer from 1 through 9999")
            return ("0123456789abcdefghijklmnopqrstuvwxyz" * (length // 36 + 1))[:length]
        return {key: materialize_body(item) for key, item in value.items()}
    if isinstance(value, list):
        return [materialize_body(item) for item in value]
    return value


def materialize_case(case, *, sampled):
    if not sampled:
        return case
    return {**case, "steps": [{**step, "body": materialize_body(step["body"]),
        "expected": {**step["expected"], "body": materialize_body(step["expected"]["body"])}}
        for step in case["steps"]]}


def body_lengths(value):
    if isinstance(value, str):
        return {len(value)}
    if isinstance(value, dict):
        return set().union(*(body_lengths(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(body_lengths(item) for item in value))
    return set()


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
    plan = Plan.model_validate(payload).model_dump()
    if plan["contract_sha256"] is None:
        plan.pop("contract_sha256")
    # Older immutable plans keep their original JSON and digest.
    if plan['schema_version'] < 4:
        for case in plan['cases']:
            if case['coverage'] is None:
                case.pop('coverage')
    source = scenarios(document)
    contracted = any(scenario.get("http_checks") for scenario in source.values())
    if contracted:
        if digest(plan) != digest(approved_plan(document)):
            raise ValueError("Plan must preserve every approved HTTP obligation and contract hash")
    elif plan["schema_version"] == 3 or "contract_sha256" in plan:
        raise ValueError("No approved HTTP contract exists")
    ids = [case["id"] for case in plan["cases"]]
    if len(ids) != len(set(ids)) or set(ids) != set(source):
        raise ValueError("Every approved scenario must appear exactly once")
    if sum(len(case["steps"]) for case in plan["cases"]) > 300 or len(json.dumps(plan)) > 200000:
        raise ValueError("HTTP plan exceeds the execution limit")
    for case in plan["cases"]:
        scenario = source[case["id"]]
        if plan['schema_version'] == 4:
            coverage = case.get('coverage') or []
            if ([entry['source_step'] for entry in coverage] != list(range(1, len(scenario['steps']) + 1))
                    or any(not entry['rationale'].strip() or len(set(entry['request_indices'])) != len(entry['request_indices'])
                           or any(index < 1 or index > len(case['steps']) for index in entry['request_indices'])
                           for entry in coverage)):
                raise ValueError('Every approved source step needs ordered, valid executed request references')
        concrete = materialize_case(case, sampled=plan["schema_version"] >= 2)
        expected_codes = {int(value) for value in re.findall(r"(?<!\d)([1-5]\d{2})(?!\d)", scenario["expected"])}
        for length in required_lengths(scenario):
            if not any(length in body_lengths(step["body"]) and
                       (not expected_codes or step["expected"]["status"] in expected_codes) for step in concrete["steps"]):
                raise ValueError(f'{case["id"]}: approved {length}-character request and expected status are missing')
        if scenario["kind"] == "permission":
            denials = [step["expected"]["status"] for step in case["steps"] if step["expected"]["status"] in (401, 403, 404)]
            if not denials or any(status not in approved_denials(scenario) for status in denials):
                raise ValueError("Permission scenarios require the approved direct API denial status")
    return plan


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


def approved_plan(document):
    """Compile only checks already included in the immutable approved document."""
    cases = []
    for identifier, scenario in scenarios(document).items():
        checks = scenario.get("http_checks")
        if not checks:
            raise ValueError(f"{identifier}: every scenario needs approved HTTP checks")
        cases.append({"id": identifier, "steps": [check["request"] for check in checks]})
    return {"schema_version": 3, "contract_sha256": digest(document), "cases": cases}
