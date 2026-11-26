"""Database connection shared by the API and trusted worker commands."""
import os

import psycopg


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        connect_timeout=3,
        options="-c statement_timeout=3000",
    )
