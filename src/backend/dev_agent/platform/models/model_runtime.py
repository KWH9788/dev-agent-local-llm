"""Ask the trusted host to prepare a fixed role before one inference call."""

import json
import http.client
import os
import time
import urllib.error
import urllib.request

from dev_agent.platform.models import model

PREPARATION_TIMEOUT = 600


def request(path, payload=None):
    base = model.base_url("MODEL_MANAGER_URL", "MODEL_MANAGER_ALLOWED_IP")
    token = os.environ.get("MODEL_MANAGER_TOKEN", "")
    if len(token) < 32:
        raise model.ModelError("model_manager_configuration")
    request = urllib.request.Request(base + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), model.NoRedirect())
    try:
        with opener.open(request, timeout=5) as response:
            raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError()
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except urllib.error.HTTPError as error:
        if error.code == 409:
            return {"status": "busy"}
        raise model.ModelError("model_manager_unavailable") from None
    except (OSError, http.client.HTTPException, ValueError, TypeError):
        raise model.ModelError("model_manager_unavailable") from None


def prepare(role):
    from dev_agent.platform.models.timing import measure
    with measure("prepare", role):
        return _prepare(role)


def _prepare(role):
    if role not in ("document", "code"):
        raise ValueError("Unknown model role")
    if not os.environ.get("MODEL_MANAGER_URL"):
        return
    deadline = time.monotonic() + PREPARATION_TIMEOUT
    state = request("/prepare", {"role": role})
    token = state.get("transition_id")
    while time.monotonic() < deadline:
        if state.get("status") not in ("idle", "ready", "busy", "preparing", "restoring", "failed"):
            raise model.ModelError("model_manager_unavailable")
        if token and state.get("failed_transition") == token:
            raise model.ModelError("model_preparation_failed")
        if state.get("status") == "ready" and state.get("active_role") == role:
            return
        if state.get("status") == "failed":
            raise model.ModelError("model_preparation_failed")
        time.sleep(1)
        if state.get("status") == "busy":
            state = request("/prepare", {"role": role})
            token = state.get("transition_id")
            continue
        state = request("/status")
        if state.get("transition_id") != token:
            raise model.ModelError("model_preparation_interrupted")
    raise model.ModelError("model_preparation_timeout")


def status():
    if not os.environ.get("MODEL_MANAGER_URL"):
        return {"mode": "direct"}
    try:
        state = request("/status")
        # Never expose credentials, host paths, or arbitrary controller fields.
        return {"mode": "automatic",
                "status": state.get("status") if state.get("status") in ("idle", "ready", "preparing", "restoring", "failed") else "unavailable",
                "active_role": state.get("active_role") if state.get("active_role") in ("document", "code") else None,
                "target_role": state.get("target_role") if state.get("target_role") in ("document", "code") else None,
                "error": state.get("error") if state.get("error") in ("model_preparation_failed", "model_recovery_failed", "model_configuration_changed") else None}
    except model.ModelError:
        return {"mode": "automatic", "status": "unavailable", "error": "model_manager_unavailable"}


if __name__ == "__main__":
    import sys
    prepare(sys.argv[1])
    print(json.dumps({"ready": sys.argv[1]}))
