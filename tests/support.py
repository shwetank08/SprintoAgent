"""Shared test setup: each test gets its own empty database.

On SQLite (the default) that is the temporary file the test points DB_PATH at. With TEST_DATABASE_URL
set, the same tests run on Postgres instead, each in its own schema that is dropped afterwards.
"""
import os
import uuid
from unittest.mock import patch

import db


def isolate_database(case):
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    schema = "t_" + uuid.uuid4().hex[:12] if url else ""
    env = patch.dict(os.environ, {"DATABASE_URL": url, "DATABASE_SCHEMA": schema})
    env.start()
    case.addCleanup(env.stop)
    if url:
        case.addCleanup(db.drop_schema, url, schema)
