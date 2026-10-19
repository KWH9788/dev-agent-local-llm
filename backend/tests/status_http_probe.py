"""Check monitoring through nginx, including a deliberately stopped test DB."""
import json
import sys
import urllib.request

with urllib.request.urlopen("http://frontend/api/status", timeout=10) as response:
    result = json.load(response)
assert result["api"]["status"] == "ok"
assert result["api"]["uptime_seconds"] >= 0
assert result["document_model"]["status"] == "not_configured"
if sys.argv[1] == "outage":
    assert result["database"]["status"] == "unavailable"
    assert result["statistics"] is None
else:
    assert result["database"]["status"] == "ok"
    assert result["statistics"]["projects"] >= 0
    stats = result["statistics"]
    assert stats["turns"] == stats["pending"] + stats["completed"] + stats["failed"]
print("PASS: status HTTP " + sys.argv[1])
