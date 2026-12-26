"""Check a deployed local document model without sending customer data."""

import argparse
import json
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    model = "Qwen/Qwen3.6-35B-A3B"
    started = time.monotonic()
    with urllib.request.urlopen(base + "/health", timeout=15) as response:
        assert response.status == 200
    with urllib.request.urlopen(base + "/v1/models", timeout=15) as response:
        models = json.load(response)
    assert model in [entry["id"] for entry in models["data"]], models
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with only the word READY."}],
        "max_tokens": 32,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    request = urllib.request.Request(
        base + "/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.load(response)
    assert result["model"] == model, result
    answer = result["choices"][0]["message"]["content"].strip()
    assert answer == "READY", result
    assert result["choices"][0]["finish_reason"] == "stop", result
    assert result["usage"]["completion_tokens"] > 0, result
    body["model"] = "unapproved-model"
    request.data = json.dumps(body).encode()
    try:
        urllib.request.urlopen(request, timeout=15)
    except urllib.error.HTTPError as error:
        assert error.code == 404, error.code
    else:
        raise AssertionError("Unknown model must be rejected")
    print(json.dumps({
        "model": model,
        "answer": answer,
        "usage": result["usage"],
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "unknown_model_status": 404,
    }))


if __name__ == "__main__":
    main()
