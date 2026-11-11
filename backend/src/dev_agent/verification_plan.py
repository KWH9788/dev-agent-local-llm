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


class Case(Strict):
    id: str
    steps: list[Step] = Field(min_length=1, max_length=20)


class Plan(Strict):
    schema_version: Literal[1]
    cases: list[Case] = Field(min_length=1, max_length=200)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def scenarios(document):
    return {f'{requirement["id"]}:{index}': {"requirement_id": requirement["id"], **scenario}
            for requirement in document["content"]["requirements"]
            for index, scenario in enumerate(requirement["scenarios"], 1)}


def validate(payload, document):
    plan = Plan.model_validate(payload).model_dump()
    source = scenarios(document)
    ids = [case["id"] for case in plan["cases"]]
    if len(ids) != len(set(ids)) or set(ids) != set(source):
        raise ValueError("Every approved scenario must appear exactly once")
    if sum(len(case["steps"]) for case in plan["cases"]) > 300 or len(json.dumps(plan)) > 200000:
        raise ValueError("HTTP plan exceeds the execution limit")
    for case in plan["cases"]:
        if source[case["id"]]["kind"] == "permission" and not any(
                step["expected"]["status"] in (401, 403, 404) for step in case["steps"]):
            raise ValueError("Permission scenarios require a direct API denial check")
    return plan


def evaluate(plan, evidence):
    """Compute outcomes from responses. Never accept a model's pass/fail flag."""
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
        for step, actual in zip(case["steps"], row["responses"]):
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
