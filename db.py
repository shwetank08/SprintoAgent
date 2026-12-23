"""One way to open the database: SQLite on a laptop, Postgres (for example Supabase) when DATABASE_URL is set.

The app's SQL is written for SQLite. On Postgres each statement is translated (? placeholders, ids that
count up, the "end" column), inserts report their new id like SQLite's lastrowid, and rows read both by
position and by name. Connections come from a small pool so a serverless function reuses them.
"""
import atexit
import os
import re
import sqlite3
import threading
from contextlib import contextmanager

_pools, _pools_lock = {}, threading.Lock()


@atexit.register
def _close_pools():
    """Close open connections before Python shuts down (otherwise the pool warns on exit)."""
    with _pools_lock:
        for pool in _pools.values():
            pool.close()
        _pools.clear()


def using_postgres():
    return bool(os.environ.get("DATABASE_URL", "").strip())


def postgres_sql(sql):
    sql = sql.replace("%", "%%").replace("?", "%s")
    sql = re.sub(r"\bid INTEGER PRIMARY KEY\b", "id SERIAL PRIMARY KEY", sql)
    return re.sub(r'(?<!")\bend\b(?!")', '"end"', sql)


def statements(script):
    return [part.strip() for part in script.split(";") if part.strip()]


class Row(tuple):
    """A result row that reads like sqlite3.Row: row[0], row["name"] and dict(row)."""

    def __new__(cls, values, names):
        row = super().__new__(cls, values)
        row._names = tuple(names)
        return row

    def __getitem__(self, key):
        return super().__getitem__(self._names.index(key) if isinstance(key, str) else key)

    def keys(self):
        return list(self._names)


def _row_factory(cursor):
    names = [column.name for column in cursor.description or ()]
    return lambda values: Row(values, names)


class _Cursor:
    def __init__(self, cursor, lastrowid=None, first=None):
        self._cursor, self.lastrowid, self._first = cursor, lastrowid, first
        self.rowcount = cursor.rowcount

    def fetchone(self):
        return self._cursor.fetchone() if self._cursor.description else None

    def fetchall(self):
        return self._cursor.fetchall() if self._cursor.description else []

    def __iter__(self):
        return iter(self.fetchall())


def _params(params):
    return tuple(int(p) if isinstance(p, bool) else p for p in params)   # SQLite stores booleans as 0 and 1


class _Postgres:
    """The few sqlite3.Connection methods the app uses, on a Postgres connection."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        query = postgres_sql(sql).strip().rstrip(";")
        returning = query.upper().startswith("INSERT") and "RETURNING" not in query.upper()
        cursor = self.conn.cursor()
        cursor.execute(query + (" RETURNING *" if returning else ""), _params(params))
        lastrowid = None
        if returning:
            row = cursor.fetchone()
            lastrowid = row["id"] if row is not None and "id" in row.keys() else None
        return _Cursor(cursor, lastrowid)

    def executemany(self, sql, rows):
        cursor = self.conn.cursor()
        cursor.executemany(postgres_sql(sql), [_params(row) for row in rows])
        return _Cursor(cursor)

    def executescript(self, script):
        for statement in statements(script):
            self.conn.execute(postgres_sql(statement))


def pooled_url(url):
    """Supabase's session pooler (port 5432) gives each client its own connection and allows only 15, which
    serverless instances use up. Its transaction pooler (port 6543) shares them between requests."""
    return re.sub(r"(@[^/@]*\.pooler\.supabase\.com):5432(/|$)", r"\1:6543\2", url)


def _pool(url, schema):
    from psycopg_pool import ConnectionPool

    url = pooled_url(url)

    key = (url, schema)
    with _pools_lock:
        if key not in _pools:
            if schema:
                import psycopg
                with psycopg.connect(url, autocommit=True, prepare_threshold=None) as conn:
                    conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            # prepare_threshold=None: Supabase's pooler can't keep prepared statements between requests.
            kwargs = {"prepare_threshold": None, "row_factory": _row_factory}
            if schema:
                kwargs["options"] = f"-c search_path={schema}"
            _pools[key] = ConnectionPool(url, kwargs=kwargs, min_size=0, max_size=2 if os.environ.get("VERCEL") else 4,
                                          max_idle=60, open=True, timeout=20)
        return _pools[key]


@contextmanager
def open_db(sqlite_path):
    """A connection that commits when the block ends and rolls back if it raises."""
    if using_postgres():
        with _pool(os.environ["DATABASE_URL"].strip(), os.environ.get("DATABASE_SCHEMA", "").strip()).connection() as conn:
            yield _Postgres(conn)
        return
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(sqlite_path, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def columns(conn, table):
    if isinstance(conn, _Postgres):
        rows = conn.execute("SELECT column_name FROM information_schema.columns "
                            "WHERE table_name=? AND table_schema=current_schema()", (table,))
        return {row[0] for row in rows}
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def drop_schema(url, schema):
    """Remove a test schema and its pool."""
    import psycopg

    with _pools_lock:
        pool = _pools.pop((url, schema), None)
    if pool:
        pool.close()
    with psycopg.connect(url, autocommit=True, prepare_threshold=None) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


_saver_ready = set()


@contextmanager
def checkpointer(sqlite_path):
    """Where the reply agent keeps each conversation's state between replies."""
    if using_postgres():
        import psycopg
        from psycopg.rows import dict_row
        from langgraph.checkpoint.postgres import PostgresSaver

        url, schema = os.environ["DATABASE_URL"].strip(), os.environ.get("DATABASE_SCHEMA", "").strip()
        _pool(url, schema)                                   # makes the schema when a test asks for one
        options = {"options": f"-c search_path={schema}"} if schema else {}
        with psycopg.connect(url, autocommit=True, prepare_threshold=None, row_factory=dict_row, **options) as conn:
            saver = PostgresSaver(conn)
            if (url, schema) not in _saver_ready:            # creates its tables once per process
                saver.setup()
                _saver_ready.add((url, schema))
            yield saver
        return
    from langgraph.checkpoint.sqlite import SqliteSaver

    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(sqlite_path, check_same_thread=False)
    try:
        yield SqliteSaver(conn)
    finally:
        conn.close()
