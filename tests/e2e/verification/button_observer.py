"""Run the product discovery entry point, not an evaluation DOM extractor."""
import hashlib
import json
from pathlib import Path
import subprocess


def check(generation, root, backend):
    generation = dict(generation, files=dict(generation["files"]))
    html = """<!doctype html><meta charset="utf-8">
        <table>
          <tr><th>오전반</th><td><button>신청</button></td></tr>
          <tr><th>오후반</th><td><button><span>신청</span></button></td></tr>
        </table>
        <article><h2>정기권</h2><p>private-body</p><button aria-label="갱신"></button></article>
        <section><h2 hidden>private-title</h2><button>정보</button></section>
        <button disabled>잠김</button><button hidden>private-hidden</button>
        <button style="pointer-events:none">가림</button>
        <input value="private-value"><output>private-output</output>
        <button style="position:absolute;top:4000px">하단</button>"""
    generation["files"]["static/index.html"] = html
    generation["files_sha256"] = {
        name: hashlib.sha256(text.encode()).hexdigest()
        for name, text in generation["files"].items()
    }
    source = Path(root) / "button-generation.json"
    source.write_text(json.dumps(generation))
    directory = Path(root) / "button-interface"
    inventory = json.loads(subprocess.check_output(
        ["bash", "scripts/runtime/verification/run-ui-interface.sh", str(source), str(directory)],
        timeout=180))
    assert "buttons" not in inventory and "오후반" not in json.dumps(inventory, ensure_ascii=False)
    assert "buttons" not in json.loads((directory / "observed.json").read_text())
    raw = (directory / "buttons.json").read_text()
    assert "private-" not in raw
    snapshot = json.loads(raw)
    assert snapshot["complete"]
    assert [(e["textContent"], e["context"], e["visible"]) for e in snapshot["elements"]] == [
        ("신청", "오전반", True), ("신청", "오후반", True), ("갱신", "정기권", True),
        ("정보", None, True), ("잠김", None, False), ("가림", None, False), ("하단", None, False),
    ]
    verify = """
import json, sys
from unittest.mock import patch
from dev_agent.engines.qa.verification.webtestpilot import select_observed_button
snapshot, source = json.load(sys.stdin)
with patch('dev_agent.engines.development.generation.code_model.request_json', return_value={'element_id':1}):
    assert select_observed_button('오후반 신청', snapshot, source).context == '오후반'
    assert select_observed_button('신청', snapshot, source) is None
"""
    identity = {key: generation[key] for key in ("id", "files_sha256")}
    subprocess.run(backend + ["python", "-c", verify], check=True,
                   input=json.dumps([snapshot, identity]).encode(), timeout=30)
