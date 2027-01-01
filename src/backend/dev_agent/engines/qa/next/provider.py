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
    data = json.dumps(request).encode()
    if len(data) > 16_000_000:
        raise ValueError("request too large")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), model.NoRedirect()
    )
    req = urllib.request.Request(
        base + "/chat/completions", data, {"Content-Type": "application/json"}
    )
    from dev_agent.platform.models.timing import measure
    # Dedicated endpoints stay independent. Explicit aliases share the managed DGX.
    managed = "DOCUMENT" if vision else "CODE"
    if key == managed or base.rstrip("/") == os.getenv(managed + "_MODEL_URL", "").rstrip("/"):
        model_runtime.prepare(managed.lower())
    with measure("inference_http", role), opener.open(req, timeout=300) as reply:
        result = json.loads(reply.read(1_000_001))
    if result["model"] != selected or result["choices"][0]["finish_reason"] != "stop":
        raise ValueError("model or completion mismatch")
    return result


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
