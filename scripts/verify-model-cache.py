"""Print a deterministic manifest to compare the two offline model caches."""

import hashlib
import json
from pathlib import Path

snapshot = Path(
    "/root/.cache/huggingface/hub/models--Qwen--Qwen3.6-35B-A3B/snapshots/"
    "995ad96eacd98c81ed38be0c5b274b04031597b0"
)
index = json.loads((snapshot / "model.safetensors.index.json").read_text())
shards = sorted(set(index["weight_map"].values()))
manifest = []
for name in shards:
    path = snapshot / name
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    manifest.append({"name": name, "size": path.stat().st_size, "sha256": digest})
print(json.dumps(manifest, sort_keys=True))
