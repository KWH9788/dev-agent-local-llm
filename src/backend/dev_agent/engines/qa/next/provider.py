"""Only the trusted backend can choose endpoints and model IDs."""

import json
import os
import urllib.request
from dev_agent.platform.models import model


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
    with measure("inference_http", role), opener.open(req, timeout=300) as reply:
        result = json.loads(reply.read(1_000_001))
    if result["model"] != selected or result["choices"][0]["finish_reason"] != "stop":
        raise ValueError("model or completion mismatch")
    return result


def plan_text(prompt):
    string = {"type": "string"}
    def shape(engine, required, optional=None):
        fields = dict(case=string, source_step={"type":"integer"},
                      engine={"enum":[engine]}, action=string, expected=string, **required)
        return dict(type="object",properties={**fields, **(optional or {})},
                    required=list(fields),additionalProperties=False)

    choices = [
        shape("browser",dict(condition=string)),
        shape("api",dict(method={"enum":["GET","POST","PUT","PATCH","DELETE"]},
                         path=string,status_code={"type":"integer"}),
              dict(json={"type":["object","array"]},assertions={"type":"object"})),
    ]
    if '"http_checks": [{' in prompt:
        choices.append(shape("api",{}))
    schema=dict(type="array",items={"anyOf":choices})
    return infer(
        "planner",
        dict(
            messages=[dict(role="user", content=prompt)], temperature=0, max_tokens=8192,
            response_format=dict(type="json_schema",json_schema=dict(name="steps",schema=schema))
        ),
    )["choices"][0]["message"]["content"]
