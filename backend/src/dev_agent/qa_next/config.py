"""Only the deployment can choose the engine for new reservations."""

import os


def active() -> bool:
    value = os.getenv("QA_NEXT_ACTIVE", "1")
    if value not in ("0", "1"):
        raise ValueError("QA_NEXT_ACTIVE must be 0 or 1")
    return value == "1"
