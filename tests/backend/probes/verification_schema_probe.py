"""Export the production response schema with synthetic cases; no database or model calls."""
import json

from dev_agent.engines.qa.verification import verification_model
from tests.fixtures.verification_fixture import PLAN, content

document = {"content": content()}
document["content"]["requirements"][0]["id"] = "REQ-001"
print(json.dumps({"schema": verification_model.output_schema(document), "good": PLAN}, ensure_ascii=False))
