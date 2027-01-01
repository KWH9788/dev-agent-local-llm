"""Standalone API probe for an empty, disposable qa_next_test Postgres database."""

import base64
from hashlib import sha256
from io import BytesIO
import json
import os
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from dev_agent.engines.qa.next import routes


@patch.dict(os.environ, {"QA_NEXT_ACTIVE": "0"})
def main():
    if os.environ.get("PGDATABASE") != "qa_next_test":
        raise RuntimeError("Requires isolated PGDATABASE=qa_next_test")
    check = TestCase()
    gid, did = uuid4(), uuid4()
    document = {"content": "Approved workflow", "schema_version": 1}
    with routes.connection() as db:
        check.assertEqual(db.info.dbname, "qa_next_test")
        check.assertFalse(db.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_schema='public' LIMIT 1"
        ).fetchone(), "Refusing to use a non-empty database")
        db.execute("CREATE TABLE execution_run (id uuid PRIMARY KEY, generation_id uuid, retry_of uuid)")
        db.execute("CREATE TABLE preview_feedback (id uuid PRIMARY KEY)")
        db.execute("CREATE TABLE app_preview (id uuid PRIMARY KEY)")
        db.execute("""CREATE TABLE code_generation (
            id uuid PRIMARY KEY, project_id integer, document_id uuid,
            document_version integer, document jsonb, status text)""")
        db.execute("INSERT INTO code_generation VALUES (%s,1,%s,2,%s,'completed')",
                   (gid, did, Jsonb(document)))
    routes.initialize()
    app = FastAPI()
    app.include_router(routes.router)
    root = "/api/qa-next/runs"
    body = {"generation_id": str(gid)}
    with patch.object(routes, "require_approved_document", return_value=(document, None)) as approval, \
            TestClient(app) as client:
        def start():
            result = client.post(root, json=body)
            check.assertEqual(result.status_code, 200, result.text)
            check.assertEqual(result.json()["status"], "queued")
            return root + "/" + result.json()["id"]

        check.assertEqual(client.post(root, json={**body, "status": "passed"}).status_code, 422)
        check.assertEqual(client.post(root, json={"generation_id": str(uuid4())}).status_code, 409)
        approval.return_value = ({**document, "content": "new revision"}, None)
        check.assertEqual(client.post(root, json=body).status_code, 409)
        approval.return_value = (document, None)
        first = start()
        check.assertEqual(approval.call_args.args[1:], (1, did, 2))
        check.assertEqual(client.post(root, json=body).status_code, 409)
        check.assertEqual(client.post(first + "/pause").status_code, 409)
        check.assertEqual(client.post(first + "/pass").status_code, 404)
        check.assertEqual(client.get(first + "/report.pdf").status_code, 409)
        check.assertEqual(client.get(first + "/evidence.zip").status_code, 409)
        check.assertEqual(client.post(first + "/stop").json()["status"], "stopped")
        check.assertEqual(client.post(first + "/resume").status_code, 409)
        second = start()
        rid = second.split("/")[-1]
        with routes.connection() as db:
            db.execute("UPDATE qa_next_run SET status='running',token=%s WHERE id=%s", (uuid4(), rid))
        check.assertEqual(client.post(second + "/pause").json()["status"], "paused")
        check.assertEqual(client.post(second + "/pause").status_code, 409)
        check.assertEqual(client.post(root, json=body).status_code, 409)
        check.assertEqual(client.post(second + "/resume").json()["status"], "running")
        with routes.connection() as db:
            db.execute("UPDATE qa_next_run SET updated_at=now()-interval '1 day' WHERE id=%s", (rid,))
        check.assertEqual(client.get(second).json()["status"], "held")
        with routes.connection() as db:
            check.assertIsNone(db.execute("SELECT token FROM qa_next_run WHERE id=%s", (rid,)).fetchone()["token"])

        last = start()
        rid = last.split("/")[-1]
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        step = dict(id="s1", requirement="R1", engine="browser", action="Open",
                    expected="Ready", actual="Missing", status="failed", image="step.png")
        with routes.connection() as db:
            db.execute("INSERT INTO qa_next_image VALUES (%s,'step.png',%s)", (rid, png))
            db.execute("UPDATE qa_next_run SET status='failed',steps=%s WHERE id=%s",
                       (Jsonb([step]), rid))
        check.assertEqual(client.get(first + "/images/step.png").status_code, 404)
        check.assertEqual(client.get(last + "/images/step.png").content, png)
        check.assertEqual(client.post(last + "/stop").status_code, 409)
        detail = client.get(last).json()
        check.assertEqual(detail["steps"], [step])
        check.assertEqual(client.get(root).json()[0], detail)
        events = client.get(last + "/events")
        check.assertEqual(events.headers["x-accel-buffering"], "no")
        check.assertEqual(json.loads(events.text.removeprefix("data: ")), detail)
        pdf = client.get(last + "/report.pdf")
        check.assertTrue(pdf.content.startswith(b"%PDF-"))
        with ZipFile(BytesIO(client.get(last + "/evidence.zip").content)) as archive:
            check.assertEqual(archive.read("images/step.png"), png)
            check.assertEqual(archive.read("report.pdf"), pdf.content)
            report = json.loads(archive.read("report.json"))
            check.assertEqual(report["steps"][0]["actual"], "Missing")
            check.assertEqual(report["missing_images"], [])
            for line in archive.read("SHA256SUMS").decode().splitlines():
                digest, name = line.split("  ")
                check.assertEqual(digest, sha256(archive.read(name)).hexdigest())
    print("PASS: isolated QA Next routes, controls, stale run, terminal stream and evidence")


if __name__ == "__main__":
    main()
