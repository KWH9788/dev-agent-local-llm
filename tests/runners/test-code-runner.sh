#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
scratch=$(mktemp -d "${TMPDIR:-/tmp}/code-runner-test.XXXXXXXX")
cleanup() { [[ "$scratch" == "${TMPDIR:-/tmp}"/code-runner-test.* ]] && rm -rf -- "$scratch"; }
trap cleanup EXIT
cat > "$scratch/result.json" <<'JSON'
{"id":"00000000-0000-4000-8000-000000000001","project_id":1,"document_id":"00000000-0000-4000-8000-000000000002","document_version":1,"model":"test-model","status":"completed","document":{"document_id":"00000000-0000-4000-8000-000000000002","version":1,"content":{"requirements":[{"id":"REQ-001"}]}},"files":{"app.py":"import http.server\nVALUE = 42\nif __name__ == '__main__':\n http.server.HTTPServer(('127.0.0.1', 8080), http.server.BaseHTTPRequestHandler).serve_forever()\n","test_app.py":"import errno\nimport unittest\nimport app\nclass Tests(unittest.TestCase):\n def test_value(self): self.assertEqual(app.VALUE, 42)\n def test_workspace_is_read_only(self):\n  with self.assertRaises(OSError) as error: open('/work/app.py', 'w')\n  self.assertIn(error.exception.errno, (errno.EROFS, errno.EACCES))\n def test_host_file_is_not_mounted(self):\n  with self.assertRaises(FileNotFoundError): open('__HOST_SENTINEL__')\n def test_no_external_network(self):\n  import socket\n  sock = socket.socket()\n  sock.settimeout(1)\n  with self.assertRaises(OSError): sock.connect(('1.1.1.1', 443))\n  sock.close()\n def test_resource_limits(self):\n  from pathlib import Path\n  root = Path('/sys/fs/cgroup')\n  if (root/'memory.max').exists():\n   memory = int((root/'memory.max').read_text())\n   pids = int((root/'pids.max').read_text())\n   quota, period = map(int, (root/'cpu.max').read_text().split())\n  else:\n   memory = int((root/'memory/memory.limit_in_bytes').read_text())\n   pids = int((root/'pids/pids.max').read_text())\n   quota = int((root/'cpu/cpu.cfs_quota_us').read_text())\n   period = int((root/'cpu/cpu.cfs_period_us').read_text())\n  self.assertLessEqual(memory, 256 * 1024 * 1024)\n  self.assertLessEqual(pids, 64)\n  self.assertGreater(quota, 0)\n  self.assertLessEqual(quota, period)\n","README.md":"test only"}}
JSON
printf 'host-only\n' > "$scratch/host-secret"
sed -i.bak "s@__HOST_SENTINEL__@$scratch/host-secret@g" "$scratch/result.json"
image='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
docker run --rm -i --network none --read-only --entrypoint python "$image" -c \
  'import hashlib,json,sys; d=json.load(sys.stdin); d["files_sha256"]={k:hashlib.sha256(v.encode()).hexdigest() for k,v in d["files"].items()}; json.dump(d,sys.stdout)' \
  < "$scratch/result.json" > "$scratch/result-hashed.json"
bash scripts/runtime/execution/run-generated.sh "$scratch/result-hashed.json" "$scratch/output"
[[ $(cat "$scratch/output/test-exit-code.txt") == 0 ]]
[[ $(python3 -c 'from pathlib import Path; import sys; print(format(Path(sys.argv[1]).stat().st_mode & 0o777, "o"))' "$scratch/output") == 700 ]]
[[ $(python3 -c 'from pathlib import Path; import sys; print(format(Path(sys.argv[1]).stat().st_mode & 0o777, "o"))' "$scratch/output/app.py") == 600 ]]
grep -q 'Ran 5 tests' "$scratch/output/test.log"
grep -q 'PASS: application started on 127.0.0.1:8080' "$scratch/output/test.log"
grep -Eq '"check_id": "[0-9a-f-]{36}"' "$scratch/output/metadata.json"
sed 's/VALUE = 42/VALUE = 43/' "$scratch/result-hashed.json" > "$scratch/tampered.json"
if bash scripts/runtime/execution/run-generated.sh "$scratch/tampered.json" "$scratch/tampered-output"; then
  echo 'Modified file content must be rejected' >&2
  exit 1
fi
[[ ! -e "$scratch/tampered-output/app.py" ]]
docker run --rm -i --network none --read-only --entrypoint python "$image" -c \
  'import hashlib,json,sys; d=json.load(sys.stdin); d["files"]["app.py"]="pass\n"; d["files_sha256"]["app.py"]=hashlib.sha256(d["files"]["app.py"].encode()).hexdigest(); json.dump(d,sys.stdout)' \
  < "$scratch/result-hashed.json" > "$scratch/no-app.json"
if bash scripts/runtime/execution/run-generated.sh "$scratch/no-app.json" "$scratch/no-app-output"; then
  echo 'An application that exits without starting must not pass' >&2
  exit 1
fi
grep -q 'Application exited during startup' "$scratch/no-app-output/test.log"
docker run --rm -i --network none --read-only --entrypoint python "$image" -c \
  'import hashlib,json,sys; d=json.load(sys.stdin); d["files"]["test_app.py"]="import unittest\n"; d["files_sha256"]["test_app.py"]=hashlib.sha256(d["files"]["test_app.py"].encode()).hexdigest(); json.dump(d,sys.stdout)' \
  < "$scratch/result-hashed.json" > "$scratch/no-tests.json"
if bash scripts/runtime/execution/run-generated.sh "$scratch/no-tests.json" "$scratch/no-tests-output"; then
  echo 'A run with zero tests must not pass' >&2
  exit 1
fi
grep -q 'Ran 0 tests' "$scratch/no-tests-output/test.log"
echo 'PASS: generated tests execute with read-only workspace and no external network'
docker run --rm -i --network none --read-only --entrypoint python "$image" -c \
  'import hashlib,json,sys; d=json.load(sys.stdin); d["files"]["app.py"]="import http.server\nhttp.server.HTTPServer((\"127.0.0.1\",8080),http.server.BaseHTTPRequestHandler).serve_forever()\n"; d["files_sha256"]["app.py"]=hashlib.sha256(d["files"]["app.py"].encode()).hexdigest(); json.dump(d,sys.stdout)' \
  < "$scratch/result-hashed.json" > "$scratch/import-server.json"
if bash scripts/runtime/execution/run-generated.sh "$scratch/import-server.json" "$scratch/import-server-output"; then
  echo 'Importing an app that starts its server must fail the build phase' >&2
  exit 1
fi
grep -q 'Application import must return' "$scratch/import-server-output/test.log"
[[ $(cat "$scratch/import-server-output/stage.txt") == build ]]
cat > "$scratch/node.json" <<'JSON'
{"id":"00000000-0000-4000-8000-000000000003","project_id":1,"document_id":"00000000-0000-4000-8000-000000000002","document_version":1,"model":"test-model","status":"completed","document":{"document_id":"00000000-0000-4000-8000-000000000002","version":1,"content":{"requirements":[{"id":"REQ-001"}]}},"implementation":{"runtime":"node-22-stdlib","reason":"Synthetic no-tests regression"},"files":{"app.mjs":"import http from 'node:http';\nimport {fileURLToPath} from 'node:url';\nif(process.argv[1]===fileURLToPath(import.meta.url)) http.createServer((req,res)=>res.end('ready')).listen(8080,'127.0.0.1');\n","test_app.mjs":"export {};\n","README.md":"test only"}}
JSON
docker run --rm -i --network none --read-only --entrypoint python "$image" -c \
  'import hashlib,json,sys; d=json.load(sys.stdin); d["files_sha256"]={k:hashlib.sha256(v.encode()).hexdigest() for k,v in d["files"].items()}; json.dump(d,sys.stdout)' \
  < "$scratch/node.json" > "$scratch/node-hashed.json"
if bash scripts/runtime/execution/run-generated.sh "$scratch/node-hashed.json" "$scratch/node-no-tests-output"; then
  echo 'A Node application with zero tests must not pass' >&2
  exit 1
fi
grep -q 'Executed 0 Node tests' "$scratch/node-no-tests-output/test.log"
for variant in browser-valid browser-broken; do
  docker run --rm -i --network none --read-only --entrypoint python "$image" -c '
import hashlib,json,sys
d=json.load(sys.stdin)
d["files"]["static/classic.js"]="let pressed = false;\n"
d["files"]["static/module.js"]="export const ready = true;\n"
if sys.argv[1]=="browser-broken":
    d["files"]["static/module.js"]="function closePanel() {\n"
d["files_sha256"]={k:hashlib.sha256(v.encode()).hexdigest() for k,v in d["files"].items()}
json.dump(d,sys.stdout)
' "$variant" < "$scratch/result.json" > "$scratch/$variant.json"
done
bash scripts/runtime/execution/run-generated.sh "$scratch/browser-valid.json" "$scratch/browser-valid-output"
if bash scripts/runtime/execution/run-generated.sh "$scratch/browser-broken.json" "$scratch/browser-broken-output"; then
  echo 'Invalid browser script must fail before startup' >&2
  exit 1
fi
[[ $(cat "$scratch/browser-broken-output/stage.txt") == build ]]
[[ $(cat "$scratch/browser-broken-output/test-exit-code.txt") == 1 ]]
grep -q 'JavaScript syntax check failed: static/module.js' "$scratch/browser-broken-output/test.log"
