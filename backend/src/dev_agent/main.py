import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from dev_agent import interview, model


@asynccontextmanager
async def lifespan(app):
    interview.initialize(connect)
    yield


app = FastAPI(title="Local development agent", docs_url=None, redoc_url=None, lifespan=lifespan)
app.include_router(interview.router)
started_at = datetime.now(timezone.utc).isoformat()


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        connect_timeout=3,
        options="-c statement_timeout=3000",
    )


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
