"""Print hashes for the fixed code-model snapshot so both nodes can be compared."""
import hashlib
import json
from pathlib import Path

snapshot = Path('/cache/models--Qwen--Qwen3-Coder-30B-A3B-Instruct/snapshots/b2cff646eb4bb1d68355c01b18ae02e7cf42d120')
index = json.loads((snapshot / 'model.safetensors.index.json').read_text())
shards = sorted(set(index['weight_map'].values()))
if len(shards) != 16:
    raise SystemExit('Expected 16 model shards')
manifest = []
for name in shards:
    path = snapshot / name
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    manifest.append({'name': name, 'size': path.stat().st_size, 'sha256': digest})
print(json.dumps(manifest, sort_keys=True))
