"""Select one candidate from a saved product observation without executing it."""
import json
import sys

from .observation import select_observed_button


def main():
    raw = sys.stdin.buffer.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Observation request too large")
    request = json.loads(raw)
    choice = select_observed_button(request["step"], request["snapshot"], request["source"])
    print(json.dumps({"generation_id": request["snapshot"]["generation_id"],
                      "element_id": choice.id if choice is not None else None}))


if __name__ == "__main__":
    main()
