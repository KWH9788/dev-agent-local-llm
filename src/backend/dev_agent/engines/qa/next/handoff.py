"""Bind a completed QA run to the exact files eligible for operator review."""

import hashlib
import re
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.engines.development.generation import code_model
from dev_agent.engines.qa.verification import service as verification
from dev_agent.platform.shared import artifacts
from .planner import validate_plan
from .routes import digest, origin_hash


def assess_feedback(db, row, generation, plan):
    from dev_agent.engines.qa.delivery import preview_feedback
    feedback = db.execute("SELECT * FROM preview_feedback WHERE id=%s AND generation_id=%s",
                          (row["feedback_id"], generation["id"])).fetchone()
    if not feedback or feedback["files_sha256"] != generation["files_sha256"]:
        raise ValueError("stale report")
    grouped = {}
    for step in plan:
        grouped.setdefault(step["id"].rsplit(":", 1)[0], []).append(step)
    assessment = preview_feedback.assess(feedback, generation["document"], {
        "schema_version": "qa-next",
        "cases": [{"id": key, "steps": steps} for key, steps in grouped.items()],
    })
    preview_feedback.record_assessment(db, feedback["id"], assessment)


def reported_step(db, feedback_id):
    assessment = db.execute("SELECT assessment FROM preview_feedback WHERE id=%s",
                            (feedback_id,)).fetchone()["assessment"]
    if not assessment or assessment["decision"] != "reproduce":
        return None
    return f'{assessment["scenario_id"]}:{assessment["step"]}'


def promote(db, row, generation):
    # Called within the same transaction as the final token/step comparison.
    interview.acquire(db)
    gid = generation["id"]
    current = verification.current(db, generation["project_id"], gid)
    if origin_hash(current) != row["origin_hash"]:
        raise ValueError("stale origin")
    if row["builds"]:
        gid = create_revision(db, current, row["builds"][-1])
    db.execute("UPDATE qa_next_run SET result_generation_id=%s WHERE id=%s", (gid, row["id"]))


def repair_implementation(source):
    """Preserve the runtime but allow a real server for approved server behavior."""
    implementation = source["implementation"]
    if (implementation or {}).get("interface") != "browser-static":
        return implementation
    for requirement in source["document"]["content"]["requirements"]:
        for scenario in requirement["scenarios"]:
            procedure = " ".join(scenario["steps"])
            if (scenario.get("http_checks")
                    or re.search(r"\b(POST|PUT|PATCH|DELETE)\s+/", procedure, re.I)
                    or (scenario["kind"] == "permission"
                        and re.search(r"\bHTTP\s+(401|403)(?!\d)", scenario["expected"], re.I))):
                return dict(implementation, interface="browser-ui",
                            reason="승인된 HTTP 동작에 서버 처리가 필요합니다. 기존 정적 호스트를 대체할 "
                                   "app.py와 호환되는 테스트를 작성하고 기존 화면과 검사 의미를 유지하세요.")
    return implementation


def create_revision(db, current, files):
    implementation = repair_implementation(current)
    if implementation != current["implementation"] and files["app.py"] == current["files"]["app.py"]:
        raise ValueError("server implementation missing")
    artifacts.validate(files, implementation)
    hashes = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()}
    gid = uuid4()
    db.execute(
        """INSERT INTO code_generation
        (id,project_id,document_id,document_version,document,model,status,parent_generation_id,
         files,files_sha256,implementation,official_api_context,finished_at)
        SELECT %s,project_id,document_id,document_version,document,%s,'completed',id,
               %s,%s,%s,official_api_context,clock_timestamp()
        FROM code_generation WHERE id=%s""",
        (gid, code_model.MODEL, Jsonb(files), Jsonb(hashes), Jsonb(implementation) if implementation else None, current["id"]),
    )
    db.execute(
        """UPDATE app_preview SET status='stopped' WHERE generation_id=%s
        AND status IN ('queued','starting','ready')""", (current["id"],)
    )
    db.execute(
        """INSERT INTO qa_next_budget(generation_id,attempts)
        SELECT %s,attempts FROM qa_next_budget WHERE generation_id=%s""", (gid, current["id"])
    )
    db.execute("INSERT INTO execution_run(id,generation_id,status) VALUES (%s,%s,'queued')",
               (uuid4(), gid))
    return gid


def passed(db, source):
    row = db.execute(
        """SELECT * FROM qa_next_run WHERE cutover AND (generation_id=%s OR result_generation_id=%s)
        ORDER BY created_at DESC,id DESC LIMIT 1""", (source["id"], source["id"])
    ).fetchone()
    if not row or row["status"] != "passed" or row["result_generation_id"] != source["id"]:
        raise HTTPException(409, "현재 코드의 최신 독립 검사가 통과해야 합니다.")
    try:
        plan = validate_plan(source["document"]["content"], row["plan"])
        build = digest(source["files"])
        if digest(plan) != row["plan_hash"] or build != row["build_hash"]:
            raise ValueError("stale evidence")
        records = [step for step in row["steps"] if step["build"] == build]
        if len(records) != len(plan):
            raise ValueError("incomplete")
        by_id = {item["id"]: item for item in records}
        for spec in plan:
            step = by_id[spec["id"]]
            if (step["status"] != "passed" or step["repeat"] is not False or not step["actual"].strip()
                    or any(step[key] != spec[key] for key in ("engine", "expected", "action", "requirement"))):
                raise ValueError("mismatch")
            if spec["engine"] == "browser" and not db.execute(
                "SELECT 1 FROM qa_next_image WHERE run_id=%s AND name=%s AND octet_length(png)>8",
                (row["id"], step["image"]),
            ).fetchone():
                raise ValueError("missing image")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(409, "현재 파일·검사 버전의 단계별 증거가 필요합니다.") from None
    return {"id": row["id"], "plan_sha256": row["plan_hash"]}, records
