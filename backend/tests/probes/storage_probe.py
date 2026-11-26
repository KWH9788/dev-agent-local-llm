"""Dedicated test database only; used by scripts/tests/test-foundation.sh."""
import sys
from dev_agent.main import connect

with connect() as connection:
    if sys.argv[1] == "write":
        connection.execute("CREATE TABLE foundation_probe (id integer PRIMARY KEY, value text NOT NULL)")
        connection.execute("INSERT INTO foundation_probe VALUES (1, 'persisted')")
    else:
        result = connection.execute("SELECT value FROM foundation_probe WHERE id = 1").fetchone()
        if result != ("persisted",):
            raise RuntimeError("Data did not survive container recreation")
        connection.execute("DROP TABLE foundation_probe")
