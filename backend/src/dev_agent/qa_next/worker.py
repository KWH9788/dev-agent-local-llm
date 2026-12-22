"""Private worker protocol via docker compose exec. No public result submission."""

import base64
from datetime import datetime, timezone
import hashlib
import json
import sys
from uuid import uuid4

from psycopg.types.json import Jsonb
from dev_agent.features.conversation.service import connection
from dev_agent.features.generation.code_model import repair_artifact
from .routes import approved, digest, expire, origin_hash
from .planner import generate_plan, validate_plan
from .provider import infer, plan_text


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
            plan = validate_plan(content, generate_plan(content, plan_text))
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
        if op == "repair":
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
            fixes, _ = repair_artifact(
                generation["document"], files, generation["implementation"], failures
            )
            if digest(fixes) in {
                digest(v) for v in [generation["files"], *row["builds"]]
            }:
                raise ValueError("unchanged or reverted")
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
        return bool(
            db.execute(
                """UPDATE qa_next_run SET status=%s,reason=%s,token=NULL
                  WHERE id=%s AND token=%s AND status='running'
                  AND build_hash=%s AND plan_hash=%s AND steps=%s""",
                (status, reason, *args, build, row["plan_hash"], Jsonb(row["steps"])),
            ).rowcount
        )


if __name__ == "__main__":
    print(json.dumps(handle(sys.argv[1], json.load(sys.stdin))))
