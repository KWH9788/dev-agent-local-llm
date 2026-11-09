"""Extract only the fixed filenames from a completed generation result."""
import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID, uuid4

result = json.load(sys.stdin)
files = result.get("files")
expected = {"app.py", "test_app.py", "README.md"}
if result.get("status") != "completed" or not isinstance(files, dict) or set(files) != expected:
    raise SystemExit("Expected a completed generation with exactly the three supported files")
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
if any(not isinstance(value, str) or not value.strip() or len(value) > 50000 for value in files.values()):
    raise SystemExit("Invalid file content")
output = Path("/output")
hashes = {name: hashlib.sha256(text.encode("utf-8")).hexdigest() for name, text in files.items()}
if result.get("files_sha256") != hashes:
    raise SystemExit("File content does not match the recorded hashes")
for name, text in files.items():
    content = text.encode("utf-8")
    path = output / name
    path.write_bytes(content)
    path.chmod(0o600)
metadata = {"check_id": str(uuid4()), "generation_id": result["id"], "project_id": result["project_id"],
            "document_id": result["document_id"], "document_version": result["document_version"],
            "requirement_ids": ids,
            "model": result["model"], "sha256": hashes}
metadata_path = output / "metadata.json"
metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
metadata_path.chmod(0o600)
