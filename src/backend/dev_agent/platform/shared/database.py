"""Database connection shared by the API and trusted worker commands."""
import os

import psycopg
from psycopg.rows import dict_row
from fastapi import HTTPException
from . import lifecycle

LOCK = 71649201


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        connect_timeout=3,
        options="-c statement_timeout=3000",
    )


def connection():
    db = connect()
    db.autocommit = True
    db.row_factory = dict_row
    return db


def acquire(db, *, allow_generation=False, allow_execution=False, allow_verification=False):
    if not db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (LOCK,)).fetchone()["acquired"]:
        raise HTTPException(409, "응답을 작성 중입니다. 완료 후 다시 시도하세요.")
    try:
        lifecycle.run_lock_recoveries(db)
        lifecycle.check_slot(db, allow_generation=allow_generation, allow_execution=allow_execution,
                             allow_verification=allow_verification)
    except Exception:
        db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        raise
