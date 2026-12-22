"""Copy the laptop's data (data/growth.sqlite3) into the database DATABASE_URL names, e.g. Supabase.

Run once after setting DATABASE_URL in .env:  python migrate.py
Rows keep their ids, rows already copied are skipped, so running it twice is safe.
"""
import sqlite3

import db as db_layer
import discovery
import scraper
import store

# Parents before children, so every reference points at a row that is already there.
TABLES = ["runs", "leads", "lead_facts", "signal_scores", "companies", "contacts", "drafts", "reviews", "threads", "messages",
          "proposals", "meetings", "crm_log", "tool_attempts", "page_cache"]


def copy_from(source_path):
    """Copy every table from the SQLite file at source_path. Returns {table: rows copied}."""
    discovery.init_db()
    store.init()
    with scraper.cache_db():
        pass                                        # creates the page cache table
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    copied = {}
    try:
        have = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with discovery.connect() as target:
            for table in TABLES:
                if table not in have:
                    continue
                wanted = db_layer.columns(target, table)
                rows = source.execute(f"SELECT * FROM {table}").fetchall()
                names = [name for name in (rows[0].keys() if rows else []) if name in wanted]
                if names:
                    quoted = ", ".join(f'"{name}"' if name == "end" else name for name in names)
                    target.executemany(f"INSERT INTO {table} ({quoted}) VALUES ({', '.join('?' * len(names))}) "
                                       "ON CONFLICT DO NOTHING", [tuple(row[name] for name in names) for row in rows])
                    if db_layer.using_postgres() and "id" in names:
                        # Copied ids were set by hand, so move the counter past them.
                        target.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                                       f"(SELECT COALESCE(MAX(id), 1) FROM {table}))")
                copied[table] = len(rows)
    finally:
        source.close()
    return copied


if __name__ == "__main__":
    discovery.load_env()
    if not db_layer.using_postgres():
        raise SystemExit("Set DATABASE_URL in .env first (Supabase: Connect -> Session pooler).")
    for table, count in copy_from(discovery.DB_PATH).items():
        print(f"{table:14} {count} rows")
