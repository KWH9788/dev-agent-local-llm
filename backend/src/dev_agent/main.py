import os
from datetime import datetime, timezone

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI(title="Local development agent", docs_url=None, redoc_url=None)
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
    return {"status": "ok", "database": "ok", "model": "not_configured"}
