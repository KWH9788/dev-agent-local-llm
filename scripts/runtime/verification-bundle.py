"""Trusted artifact extraction and observation packaging; runs without customer code."""

import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

from artifacts import application_files, validate
from verification_plan import digest, materialize_case, validate as validate_plan

manifest = json.load(sys.stdin)
generation = manifest["generation"]
UUID(manifest["attempt_id"])
UUID(manifest["session_id"])
UUID(generation["id"])
runtime = validate(generation["files"], generation["implementation"])
if generation["status"] != "completed" or generation["files_sha256"] != {
        name: hashlib.sha256(text.encode()).hexdigest() for name, text in generation["files"].items()}:
    raise SystemExit("Generation files or hashes are invalid")
plan = validate_plan(manifest["plan"], generation["document"],generation['implementation'])
if digest(plan) != manifest["plan_sha256"]:
    raise SystemExit("Verification plan hash mismatch")
action = sys.argv[1]
if action == "runtime":
    print(runtime)
elif action == 'interface':
    print('browser' if plan['schema_version'] in (5,6) else 'http')
elif action == "extract":
    for name,text in application_files(generation['files'],runtime).items():
        path=Path('/output/application')/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text,encoding='utf-8')
elif action == "count":
    print(len(plan["cases"]))
elif action == "case":
    case=plan['cases'][int(sys.argv[2])]
    if plan['schema_version'] in (5,6):
        from dev_agent.features.verification.browser_plan import concrete
        case=concrete(case)
    else:case=materialize_case(case,sampled=plan['schema_version']>=2)
    print(json.dumps(case,ensure_ascii=False))
elif action == "evidence":
    output = Path("/output")
    observations = {"cases": [json.loads((output / f"case-{index}.json").read_text()) for index in range(len(plan["cases"]))]}
    print(json.dumps({"attempt_id": manifest["attempt_id"], "generation_id": generation["id"],
        "files_sha256": generation["files_sha256"], "plan_sha256": manifest["plan_sha256"], "exit_code": 0,
        "observations": observations, "log": (output / "runner.log").read_bytes()[:262144].decode("utf-8", errors="replace").replace("\x00", "\\0")}, ensure_ascii=False))
else:
    raise SystemExit("Unknown bundle command")
