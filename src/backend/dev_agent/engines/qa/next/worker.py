"""Private worker protocol via docker compose exec. No public result submission."""

import base64
from datetime import datetime, timezone
import hashlib
import json
import sys
from uuid import uuid4

from psycopg.types.json import Jsonb
from dev_agent.platform.shared.database import connection
from dev_agent.engines.development.generation.code_model import repair_artifact
from .routes import approved, digest, expire, origin_hash
from .planner import PlanHeld, generate_plan, validate_plan
from .provider import CompletionRejected, infer, plan_text
from .config import active


def check_origin(row, generation):
    files = generation["files"]
    if not files or row["origin_hash"] != origin_hash(generation) or {
        k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()
    } != generation["files_sha256"]:
        raise ValueError("stale generation")


def check_sequence(plan, records):
    # Each engine runs independently. Only a failed prefix may be replayed.
    groups = {}
    for spec in plan:
        group = (spec["engine"], spec["id"].rsplit(":", 1)[0])
        groups.setdefault(group, []).append(spec["id"])
    active = {}
    for (lane, _), ids in groups.items():
        active.setdefault(lane, []).append((ids, 0, False))
    for item in records:
        engine = item["engine"]
        if (
            type(item["repeat"]) is not bool
            or item["status"] not in ("passed", "failed", "held")
            or not isinstance(item["actual"], str)
            or not item["actual"].strip()
            or (engine == "browser" and item["status"] != "held" and not item.get("image"))
        ):
            raise ValueError("mandatory evidence")
        queue = active.get(engine)
        if not queue:
            raise ValueError("duplicate step")
        order, index, replay = queue[0]
        if replay != item["repeat"] or order[index] != item["id"]:
            raise ValueError("step order")
        if item["status"] == "failed" and not replay:
            queue[0] = (order, 0, True)
        elif item["status"] != "passed" or index + 1 == len(order):
            queue.pop(0)
        else:
            queue[0] = (order, index + 1, replay)


def handle(op, body):
    with connection() as db:
        if op == "claim":
            expire(db)
            if active():
                from dev_agent.engines.development.execution.service import recover
                recover(db)
                # Never start browser/API work on a failed or untested generation.
                db.execute("""UPDATE qa_next_run q SET status='held',reason='빌드·기동·테스트 미통과'
                    WHERE cutover AND status='queued' AND execution_failure_id IS NULL
                    AND NOT EXISTS (SELECT 1 FROM execution_run WHERE generation_id=q.generation_id
                                    AND status IN ('queued','running'))
                    AND NOT COALESCE((SELECT status='completed' AND stage='tests' AND exit_code=0
                        FROM execution_run WHERE generation_id=q.generation_id
                        ORDER BY created_at DESC,id DESC LIMIT 1),false)""")
                if db.execute("SELECT 1 FROM execution_run WHERE status IN ('queued','running')").fetchone():
                    return None
            db.execute(
                """UPDATE qa_next_run SET status='held',token=NULL,reason='QA 설정 변경'
                WHERE cutover<>%s AND status IN ('queued','running','paused')""",
                (active(),),
            )
            row = db.execute(
                """UPDATE qa_next_run SET token=%s,status='running',updated_at=now()
                WHERE status='queued' RETURNING id,token""",
                (uuid4(),),
            ).fetchone()
            return {k: str(v) for k, v in row.items()} if row else None
        args = body["id"], body["token"]
        row = db.execute(
            """UPDATE qa_next_run SET updated_at=now()
            WHERE id=%s AND token=%s AND status IN ('running','paused') RETURNING *""",
            args,
        ).fetchone()
        if not row:
            return {"status": "stopped"} if op == "state" else None
        if row["cutover"] != active():
            db.execute(
                """UPDATE qa_next_run SET status='held',token=NULL,reason='QA 설정 변경'
                WHERE id=%s AND token=%s""", args,
            )
            return {"status": "stopped"} if op == "state" else None
        if op == "state":
            return {"status": row["status"]}
        if op == "hold":
            db.execute(
                """UPDATE qa_next_run SET status='held',reason=%s,token=NULL
                WHERE id=%s AND token=%s AND status IN ('running','paused')""",
                (body["reason"][:200], *args),
            )
            return True
        generation = approved(db, row["generation_id"])
        check_origin(row, generation)
        content = generation["document"]["content"]
        if op == "infer":
            return infer(body["role"], body["payload"])
        plan = row["plan"]
        if plan is not None and digest(plan) != row["plan_hash"]:
            raise ValueError("plan changed")
        if op == "prepare":
            if plan is not None or row["builds"] or row["steps"]:
                raise ValueError("already prepared")
            from . import execution_repair
            if row.get("execution_failure_id"):
                return execution_repair.repair(db, row, generation)
            fixed = execution_repair.fixed_plan(db, generation) if row["cutover"] else None
            plan = validate_plan(content, fixed if fixed is not None else generate_plan(content, plan_text))
            if row["feedback_id"]:
                from .handoff import assess_feedback
                assess_feedback(db, row, generation, plan)
            files = generation["files"]
            check_origin(row, approved(db, row["generation_id"]))
            if not db.execute(
                """UPDATE qa_next_run SET plan=%s,plan_hash=%s,build_hash=%s
                WHERE id=%s AND token=%s AND plan IS NULL AND status IN ('running','paused')""",
                (Jsonb(plan), digest(plan), digest(files), *args),
            ).rowcount:
                raise ValueError("stopped or prepared")
            return dict(plan=plan, files=files, build=digest(files))
        plan = validate_plan(content, plan)
        files = row["builds"][-1] if row["builds"] else generation["files"]
        build = digest(files)
        if body["build"] != build or build != row["build_hash"]:
            raise ValueError("stale build")
        if op == "step":
            spec = next(s for s in plan if s["id"] == body["step"])
            item = {
                key: spec[key]
                for key in ("id", "engine", "requirement", "action", "expected")
            }
            item.update(
                at=datetime.now(timezone.utc).isoformat(),
                build=build,
                status=body["status"],
                actual=body["actual"][:1000],
                repeat=body["repeat"],
            )
            with db.transaction():
                latest = db.execute(
                    """SELECT steps FROM qa_next_run WHERE id=%s AND token=%s
                    AND build_hash=%s AND plan_hash=%s AND status IN ('running','paused')
                    FOR UPDATE""",
                    (*args, build, row["plan_hash"]),
                ).fetchone()
                if not latest:
                    raise ValueError("stopped or stale")
                if body.get("png"):
                    png = base64.b64decode(body["png"], validate=True)
                    if len(png) > 2_000_000 or not png.startswith(b"\x89PNG\r\n\x1a\n"):
                        raise ValueError("image")
                    item["image"] = uuid4().hex + ".png"
                    db.execute(
                        "INSERT INTO qa_next_image VALUES (%s,%s,%s)",
                        (args[0], item["image"], png),
                    )
                check_sequence(plan, [s for s in latest["steps"] if s["build"] == build] + [item])
                if not db.execute(
                    """UPDATE qa_next_run SET steps=steps || %s
                      WHERE id=%s AND token=%s AND status IN ('running','paused')""",
                    (Jsonb([item]), *args),
                ).rowcount:
                    raise ValueError("stopped")
            return True
        records = [s for s in row["steps"] if s["build"] == build]
        check_sequence(plan, records)
        images = {s["image"] for s in records if s.get("image")}
        if images:
            available = db.execute(
                """SELECT name FROM qa_next_image WHERE run_id=%s AND name=ANY(%s)
                   AND octet_length(png)>8""",
                (args[0], list(images)),
            ).fetchall()
            if images != {r["name"] for r in available}:
                raise ValueError("missing captured evidence")
        failures = []
        for s in plan:
            matching = [v for v in records if v["id"] == s["id"]]
            if (
                len(matching) == 2
                and all(v["status"] == "failed" for v in matching)
                and (
                    matching[0]["actual"] == matching[1]["actual"]
                    and {v["repeat"] for v in matching} == {False, True}
                )
            ):
                failures.append(matching[0])
        unreproduced = False
        if row["feedback_id"] and not row["builds"]:
            from .handoff import reported_step
            target = reported_step(db, row["feedback_id"])
            failures = [s for s in failures if s["id"] == target]
            unreproduced = not failures
        if op == "repair":
            if unreproduced:
                return {"limit": True}
            if not failures or row["status"] != "running":
                raise ValueError("unconfirmed")
            reserved = db.execute(
                """INSERT INTO qa_next_budget(generation_id,attempts)
                VALUES (%s,1) ON CONFLICT(generation_id) DO UPDATE
                SET attempts=qa_next_budget.attempts+1 WHERE qa_next_budget.attempts<3
                RETURNING attempts""",
                (row["generation_id"],),
            ).fetchone()
            if not reserved:
                return {"limit": True}
            from .handoff import repair_implementation
            implementation = repair_implementation(generation) if row["cutover"] else generation["implementation"]
            if reserved["attempts"] > 1:
                failures = [dict(item, repair_feedback="Do not return unchanged or previously rejected code. Address the reproduced failure.") for item in failures]
            fixes, _ = repair_artifact(
                generation["document"], files, implementation, failures,
                replace_static_host=implementation != generation["implementation"] and not row["builds"],
            )
            if digest(fixes) in {
                digest(v) for v in [generation["files"], *row["builds"]]
            }:
                from .execution_repair import duplicate_revision
                return duplicate_revision(db, args, reserved["attempts"])
            check_origin(row, approved(db, row["generation_id"]))
            if not db.execute(
                """UPDATE qa_next_run SET builds=builds || %s,build_hash=%s
                    WHERE id=%s AND token=%s AND status IN ('running','paused')
                    AND build_hash=%s AND plan_hash=%s AND steps=%s""",
                (Jsonb([fixes]), digest(fixes), *args, build, row["plan_hash"], Jsonb(row["steps"])),
            ).rowcount:
                raise ValueError("stopped")
            return dict(files=fixes, build=digest(fixes))
        if op != "finish":
            raise ValueError("operation")
        ok = (
            plan
            and not unreproduced
            and len(records) == len(plan)
            and {s["id"] for s in records} == {s["id"] for s in plan}
            and all(s["status"] == "passed" and not s["repeat"] for s in records)
        )
        status = "passed" if ok else ("failed" if failures else "held")
        reason = {
            "held": "필수 증거 부족 또는 검사 불일치",
            "failed": "수정 한도 도달",
            "passed": "",
        }[status]
        if unreproduced:
            reason = "미리보기 제보와 일치하는 결함을 재현하지 못했습니다."
        with db.transaction():
            changed = db.execute(
                """UPDATE qa_next_run SET status=%s,reason=%s,token=NULL
                  WHERE id=%s AND token=%s AND status='running'
                  AND build_hash=%s AND plan_hash=%s AND steps=%s""",
                (status, reason, *args, build, row["plan_hash"], Jsonb(row["steps"])),
            ).rowcount
            if changed and ok and row["cutover"]:
                from .handoff import promote
                promote(db, row, generation)
            return bool(changed)


def main():
    body = json.load(sys.stdin)
    try:
        result = handle(sys.argv[1], body)
    except CompletionRejected as exc:
        if sys.argv[1] != "infer":
            raise
        result = {"inference_error": str(exc)}
    except PlanHeld as exc:
        if sys.argv[1] != "prepare":
            raise
        reason = "QA 계획 검증 실패: 승인되지 않은 서버 오류" if "Unapproved server error" in str(exc) else "QA 계획 검증 실패: 승인 절차와 실행 계획 불일치"
        handle("hold", dict(body, reason=reason))
        result = {"held": True}
    print(json.dumps(result))
