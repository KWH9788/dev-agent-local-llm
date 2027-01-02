"""Only the trusted backend can choose endpoints and model IDs."""

import json
import os
import urllib.request
from dev_agent.platform.models import model, model_runtime


def infer(role, payload):
    if role not in {"vision", "click", "gen", "judge", "planner"}:
        raise ValueError("unknown role")
    vision = role in {"vision", "gen", "click"}
    if vision:
        key = "QA_VISION" if os.getenv("QA_VISION_MODEL_URL") else "DOCUMENT"
        selected = model.configured_id(key, model.MODEL)
    else:
        key = "VERIFICATION" if os.getenv("VERIFICATION_MODEL_URL") else "CODE"
        selected = model.VERIFICATION_MODEL
    base = model.base_url(key + "_MODEL_URL", key + "_MODEL_ALLOWED_IP")
    request = {
        k: v
        for k, v in payload.items()
        if k in ("messages", "response_format", "temperature", "max_tokens")
    }
    request.update(model=selected, chat_template_kwargs={"enable_thinking": False})
    request.setdefault("max_tokens", 2048)
    if not 0 < request["max_tokens"] <= 8192:
        raise ValueError("token limit")
    for message in request["messages"]:
        if isinstance(message["content"], list):
            for item in message["content"]:
                if item["type"] == "text":
                    continue
                if not (
                    vision
                    and item["type"] == "image_url"
                    and item["image_url"]["url"].startswith("data:image/")
                ):
                    raise ValueError("external media")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), model.NoRedirect()
    )
    from dev_agent.platform.models.timing import measure
    # Dedicated endpoints stay independent. Explicit aliases share the managed DGX.
    managed = "DOCUMENT" if vision else "CODE"
    if key == managed or base.rstrip("/") == os.getenv(managed + "_MODEL_URL", "").rstrip("/"):
        model_runtime.prepare(managed.lower())
    def send(payload):
        data = json.dumps(payload).encode()
        if len(data) > 16_000_000:
            raise ValueError("request too large")
        req = urllib.request.Request(
            base + "/chat/completions", data, {"Content-Type": "application/json"}
        )
        with measure("inference_http", role), opener.open(req, timeout=300) as reply:
            return json.loads(reply.read(1_000_001))

    return complete(send, request, selected)


class CompletionRejected(ValueError):
    """Only constant diagnostics may cross the worker boundary."""


def complete(send, request, selected):
    for attempt in range(2):
        result = send(request)
        if result.get("model") != selected:
            raise CompletionRejected("configured model mismatch")
        choices = result.get("choices")
        reason = choices[0].get("finish_reason") if choices else None
        if reason == "stop":
            return result
        if reason != "length":
            raise CompletionRejected("incomplete model response")
        if attempt or request["max_tokens"] >= 8192:
            raise CompletionRejected("output token limit")
        request = dict(request, max_tokens=min(8192, request["max_tokens"] * 2))


def plan_text(prompt, slots):
    from .plan_format import decode_plan, plan_schema

    raw = infer(
        "planner",
        dict(
            messages=[dict(role="user", content=prompt)], temperature=0, max_tokens=8192,
            response_format=dict(type="json_schema", json_schema=dict(name="steps", strict=True,
                                                                      schema=plan_schema(slots))),
        ),
    )["choices"][0]["message"]["content"]
    return decode_plan(raw, slots)
