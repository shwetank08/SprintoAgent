"""The database layer: SQLite on a laptop, Postgres (Supabase) when DATABASE_URL is set.

The Postgres tests run only when TEST_DATABASE_URL names a database they may write to. Each test
works in its own schema, dropped afterwards, so they never touch the app's real tables.
"""
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import db


class TranslationTests(unittest.TestCase):
    def test_placeholders_become_postgres_style(self):
        self.assertEqual(db.postgres_sql("SELECT * FROM t WHERE a=? AND b=?"), "SELECT * FROM t WHERE a=%s AND b=%s")

    def test_percent_signs_are_kept_literal(self):
        self.assertEqual(db.postgres_sql("SELECT '100%' WHERE a=?"), "SELECT '100%%' WHERE a=%s")

    def test_integer_ids_count_up_by_themselves(self):
        self.assertIn("id SERIAL PRIMARY KEY", db.postgres_sql("CREATE TABLE t (id INTEGER PRIMARY KEY, a TEXT)"))

    def test_the_end_column_is_quoted_because_end_is_a_postgres_keyword(self):
        self.assertEqual(db.postgres_sql("INSERT INTO meetings (start, end) VALUES (?,?)"),
                         'INSERT INTO meetings (start, "end") VALUES (%s,%s)')

    def test_scripts_are_split_into_statements(self):
        self.assertEqual(db.statements("CREATE TABLE a (x TEXT);\n  CREATE TABLE b (y TEXT);\n"),
                         ["CREATE TABLE a (x TEXT)", "CREATE TABLE b (y TEXT)"])


class RowTests(unittest.TestCase):
    def test_a_row_reads_by_position_by_name_and_as_a_dict(self):
        row = db.Row((7, "Acme"), ("id", "name"))
        self.assertEqual((row[0], row["name"], dict(row)), (7, "Acme", {"id": 7, "name": "Acme"}))


class ChoosingTests(unittest.TestCase):
    def test_sqlite_is_used_when_no_database_url_is_set(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"DATABASE_URL": ""}):
            with db.open_db(Path(folder) / "x.sqlite3") as conn:
                conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, a TEXT)")
                self.assertEqual(conn.execute("INSERT INTO t (a) VALUES (?)", ("x",)).lastrowid, 1)
            self.assertFalse(db.using_postgres())

    def test_agent_checkpoints_are_kept_in_sqlite_without_a_database_url(self):
        from langgraph.checkpoint.sqlite import SqliteSaver
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"DATABASE_URL": ""}):
            with db.checkpointer(Path(folder) / "x.sqlite3") as saver:
                self.assertIsInstance(saver, SqliteSaver)


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "set TEST_DATABASE_URL to run the Postgres tests")
class PostgresTests(unittest.TestCase):
    def setUp(self):
        self.schema = "t_" + uuid.uuid4().hex[:12]
        env = patch.dict(os.environ, {"DATABASE_URL": os.environ["TEST_DATABASE_URL"], "DATABASE_SCHEMA": self.schema})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(db.drop_schema, os.environ["TEST_DATABASE_URL"], self.schema)

    def test_inserts_report_their_new_id_and_rows_read_both_ways(self):
        with db.open_db(None) as conn:
            conn.executescript("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT NOT NULL, flag INTEGER);")
            first = conn.execute("INSERT INTO t (name, flag) VALUES (?, ?)", ("Acme", True)).lastrowid
            second = conn.execute("INSERT INTO t (name, flag) VALUES (?, ?)", ("Beta", False)).lastrowid
            row = conn.execute("SELECT id, name, flag FROM t WHERE id=?", (second,)).fetchone()
        self.assertEqual((first, second), (1, 2))
        self.assertEqual((row[1], row["flag"], dict(row)["id"]), ("Beta", 0, 2))

    def test_a_failed_block_is_rolled_back(self):
        with db.open_db(None) as conn:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT UNIQUE)")
        with self.assertRaises(Exception):
            with db.open_db(None) as conn:
                conn.execute("INSERT INTO t (name) VALUES (?)", ("Acme",))
                conn.execute("INSERT INTO t (name) VALUES (?)", ("Acme",))
        with db.open_db(None) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM t").fetchone()[0], 0)

    def test_conflicts_are_ignored_and_upserts_replace(self):
        with db.open_db(None) as conn:
            conn.execute("CREATE TABLE c (url TEXT PRIMARY KEY, payload TEXT)")
            conn.execute("INSERT INTO c (url, payload) VALUES (?,?) ON CONFLICT DO NOTHING", ("a", "1"))
            conn.execute("INSERT INTO c (url, payload) VALUES (?,?) ON CONFLICT DO NOTHING", ("a", "2"))
            conn.execute("INSERT INTO c (url, payload) VALUES (?,?) ON CONFLICT(url) DO UPDATE SET payload=excluded.payload",
                         ("b", "1"))
            conn.execute("INSERT INTO c (url, payload) VALUES (?,?) ON CONFLICT(url) DO UPDATE SET payload=excluded.payload",
                         ("b", "2"))
            rows = [tuple(r) for r in conn.execute("SELECT url, payload FROM c ORDER BY url")]
        self.assertEqual(rows, [("a", "1"), ("b", "2")])

    def test_columns_are_listed(self):
        with db.open_db(None) as conn:
            conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, body TEXT)")
            self.assertEqual(db.columns(conn, "m"), {"id", "body"})

    def test_agent_checkpoints_are_kept_in_postgres(self):
        from langgraph.checkpoint.postgres import PostgresSaver
        config = {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}}
        with db.checkpointer(None) as saver:
            self.assertIsInstance(saver, PostgresSaver)
            self.assertIsNone(saver.get_tuple(config))       # the tables exist and start empty


class CopyTests(unittest.TestCase):
    """Copying the laptop's SQLite data into the database DATABASE_URL names (here: another SQLite file)."""

    def test_rows_keep_their_ids_and_new_rows_get_fresh_ones(self):
        import discovery
        import migrate
        import store
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import support

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "laptop.sqlite3"
            with patch.object(discovery, "DB_PATH", source), patch.dict(os.environ, {"DATABASE_URL": ""}):
                discovery.init_db()
                store.init()
                store.import_leads([{"name": "Acme", "domain": "acme.com", "stage": "B", "status": "qualified",
                                     "points": [25, 20, 10, 15, 5, 5], "contact": "Jane", "role": "CTO",
                                     "email": "jane@acme.com"}])
            target = patch.object(discovery, "DB_PATH", Path(folder) / "target.sqlite3")
            target.start()
            self.addCleanup(target.stop)
            support.isolate_database(self)
            copied = migrate.copy_from(source)
            with discovery.connect() as conn:
                names = [r["name"] for r in conn.execute("SELECT name FROM companies ORDER BY id")]
            new_id = store.import_leads([{"name": "Beta", "domain": "beta.com", "stage": "A", "status": "qualified",
                                          "points": [25, 20, 10, 15, 5, 5]}])
        self.assertEqual(copied["companies"], 1)
        self.assertEqual(names, ["Acme"])
        self.assertTrue(new_id)
