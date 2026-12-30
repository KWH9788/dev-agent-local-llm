import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from dev_agent.engines.qa.delivery import service as delivery
from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.platform.models import model_runtime
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.engines.qa.verification import service as verification
from dev_agent.platform.shared.database import connect
from dev_agent.engines.qa.next import routes as qa_next
from dev_agent import wiring

wiring.wire()


@asynccontextmanager
async def lifespan(app):
    interview.initialize(connect)
    qa_next.initialize()
    yield


app = FastAPI(title="Local development agent", docs_url=None, redoc_url=None, lifespan=lifespan)
app.include_router(interview.router)
app.include_router(requirements.router)
app.include_router(generation.router)
app.include_router(execution.router)
app.include_router(verification.router)
app.include_router(delivery.router)
app.include_router(qa_next.router)
started_at = datetime.now(timezone.utc).isoformat()
started_clock = time.monotonic()


@app.exception_handler(psycopg.Error)
async def database_error(request, error):
    return JSONResponse(status_code=503, content={"detail": "저장소에 연결할 수 없습니다. 잠시 후 다시 확인하세요."})


@app.get("/api/health/live")
def live():
    return {"status": "ok", "started_at": started_at}


@app.get("/api/health/ready")
def ready():
    try:
        with connect() as connection:
            connection.execute("SELECT 1").fetchone()
    except psycopg.Error:
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unavailable"})
    try:
        model.base_url()
        configuration = "configured"
    except model.ModelError:
        configuration = "not_configured"
    return {"status": "ok", "database": "ok", "model": configuration}


@app.get("/api/status")
def status():
    statistics = None
    database = "unavailable"
    try:
        with connect() as db:
            row = db.execute("""SELECT
                (SELECT COUNT(*) FROM interview_project), COUNT(*),
                COUNT(*) FILTER (WHERE status='pending'),
                COUNT(*) FILTER (WHERE status='completed'),
                COUNT(*) FILTER (WHERE status='failed'),
                MAX(finished_at) FILTER (WHERE status='completed')
                FROM interview_turn""").fetchone()
        statistics = dict(zip(("projects", "turns", "pending", "completed", "failed", "last_response_at"), row))
        database = "ok"
    except psycopg.Error:
        pass
    model_status = model.probe()
    return {"checked_at": datetime.now(timezone.utc).isoformat(),
            "api": {"status": "ok", "revision": os.environ.get("APP_REVISION", "unknown"), "started_at": started_at,
                    "uptime_seconds": int(time.monotonic() - started_clock)},
            "database": {"status": database},
            "document_model": {"status": model_status, "name": model.MODEL},
            "statistics": statistics}


@app.get("/api/model-runtime")
def runtime_status():
    return model_runtime.status()
