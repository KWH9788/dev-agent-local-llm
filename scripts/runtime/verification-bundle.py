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
public_data = (generation.get('official_api_context') or {}).get('public_data_transport')
plan = validate_plan(manifest["plan"], generation["document"],generation['implementation'],public_data=public_data)
if digest(plan) != manifest["plan_sha256"]:
    raise SystemExit("Verification plan hash mismatch")
def prepared_case(case):
    if plan['schema_version'] in (5,6):
        from dev_agent.engines.qa.verification.browser_plan import concrete, PUBLIC_DATA_ACTIONS
        prepared = concrete(case)
        if any(step['op'] in PUBLIC_DATA_ACTIONS for step in prepared['steps']):
            prepared['public_data_path'] = public_data['path']
        return prepared
    return materialize_case(case,sampled=plan['schema_version']>=2)


def extract_application():
    for name,text in application_files(generation['files'],runtime).items():
        path=Path('/output/application')/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text,encoding='utf-8')


action = sys.argv[1]
if action == "runtime":
    print(runtime)
elif action == 'interface':
    print('browser' if plan['schema_version'] in (5,6) else 'http')
elif action == "prepare":
    cases=[prepared_case(case) for case in plan['cases']]
    extract_application()
    print(json.dumps({'runtime':runtime,'interface':'browser' if plan['schema_version'] in (5,6) else 'http',
                      'count':len(cases),'cases':cases},ensure_ascii=False))
elif action == "extract":
    extract_application()
elif action == "count":
    print(len(plan["cases"]))
elif action == "case":
    print(json.dumps(prepared_case(plan['cases'][int(sys.argv[2])]),ensure_ascii=False))
elif action == "evidence":
    output = Path("/output")
    observations = {"cases": [json.loads((output / f"case-{index}.json").read_text()) for index in range(len(plan["cases"]))]}
    print(json.dumps({"attempt_id": manifest["attempt_id"], "generation_id": generation["id"],
        "files_sha256": generation["files_sha256"], "plan_sha256": manifest["plan_sha256"], "exit_code": 0,
        "observations": observations, "log": (output / "runner.log").read_bytes()[:262144].decode("utf-8", errors="replace").replace("\x00", "\\0")}, ensure_ascii=False))
else:
    raise SystemExit("Unknown bundle command")
