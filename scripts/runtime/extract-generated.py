"""Extract only the fixed filenames from a completed generation result."""
import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID, uuid4
from artifacts import RUNTIMES, application_files, validate

result = json.load(sys.stdin)
files = result.get("files")
if result.get("status") != "completed":
    raise SystemExit("Expected a completed generation")
runtime = validate(files, result.get("implementation"))
UUID(result["id"])
UUID(result["document_id"])
snapshot = result["document"]
if snapshot["document_id"] != result["document_id"] or snapshot["version"] != result["document_version"]:
    raise SystemExit("Document references do not match")
requirements = snapshot.get("content", {}).get("requirements", [])
ids = [item.get("id") for item in requirements if isinstance(item, dict)]
if (not ids or len(ids) != len(requirements) or any(not isinstance(item, str) or not item for item in ids)
        or len(set(ids)) != len(ids)):
    raise SystemExit("Requirement references are missing or duplicated")
hashes = {name: hashlib.sha256(text.encode("utf-8")).hexdigest() for name, text in files.items()}
if result.get("files_sha256") != hashes:
    raise SystemExit("File content does not match the recorded hashes")
prepare = len(sys.argv)>1 and sys.argv[1] in ('--prepare','--prepare-application')
application_only = len(sys.argv)>1 and sys.argv[1] in ('--application','--prepare-application')
if len(sys.argv) > 1 and not application_only and not prepare:
    if sys.argv[1] == "--runtime":
        print(runtime)
    elif sys.argv[1] == "--token":
        print(UUID(result["execution"]["token"]))
    else:
        raise SystemExit("Unknown artifact query")
    raise SystemExit(0)
output = Path('/output/application') if application_only else Path('/output')
output.mkdir(parents=True,exist_ok=True)
for name, text in (application_files(files,runtime) if application_only else files).items():
    content = text.encode("utf-8")
    path = output / name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o600)
if application_only:
    if prepare: print(runtime)
    raise SystemExit(0)
metadata = {"check_id": str(uuid4()), "generation_id": result["id"], "project_id": result["project_id"],
            "document_id": result["document_id"], "document_version": result["document_version"],
            "requirement_ids": ids,
            "model": result["model"], "sha256": hashes, "runtime": runtime,
            "implementation": result.get("implementation"),
            "run_command": RUNTIMES[runtime]["run_command"], "test_command": RUNTIMES[runtime]["test_command"]}
metadata_path = output / "metadata.json"
metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
metadata_path.chmod(0o600)

if prepare: print(runtime)
