from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

from .config import DATABASE_URL, DB_PATH

PG = bool(DATABASE_URL)

SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS holdings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticker TEXT NOT NULL,
  qty REAL NOT NULL,
  avg_cost REAL NOT NULL,
  currency TEXT,
  note TEXT,
  created TEXT NOT NULL,
  sid TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS docs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  url TEXT UNIQUE,
  source TEXT, tier TEXT, ticker TEXT,
  title TEXT, text TEXT, published TEXT,
  sentiment REAL, fetched TEXT
);
CREATE INDEX IF NOT EXISTS idx_docs_ticker ON docs(ticker);
CREATE TABLE IF NOT EXISTS advice (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created TEXT, model TEXT, prefs TEXT, payload TEXT,
  sid TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  advice_id INTEGER, ticker TEXT, rating INTEGER, edited_action TEXT, comment TEXT, created TEXT,
  sid TEXT NOT NULL DEFAULT 'local'
);
"""

SCHEMA_PG = """
CREATE TABLE IF NOT EXISTS holdings (
  id BIGSERIAL PRIMARY KEY,
  ticker TEXT NOT NULL,
  qty DOUBLE PRECISION NOT NULL,
  avg_cost DOUBLE PRECISION NOT NULL,
  currency TEXT,
  note TEXT,
  created TEXT NOT NULL,
  sid TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS docs (
  id BIGSERIAL PRIMARY KEY,
  url TEXT UNIQUE,
  source TEXT, tier TEXT, ticker TEXT,
  title TEXT, text TEXT, published TEXT,
  sentiment DOUBLE PRECISION, fetched TEXT
);
CREATE INDEX IF NOT EXISTS idx_docs_ticker ON docs(ticker);
CREATE TABLE IF NOT EXISTS advice (
  id BIGSERIAL PRIMARY KEY,
  created TEXT, model TEXT, prefs TEXT, payload TEXT,
  sid TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS feedback (
  id BIGSERIAL PRIMARY KEY,
  advice_id BIGINT, ticker TEXT, rating INTEGER, edited_action TEXT, comment TEXT, created TEXT,
  sid TEXT NOT NULL DEFAULT 'local'
);
CREATE INDEX IF NOT EXISTS idx_holdings_sid ON holdings(sid);
"""

# The visitor this request belongs to. "local" is you running the app on your own computer.
_sid: ContextVar[str] = ContextVar("sid", default="local")


def set_sid(value: str):
    return _sid.set(value)


def sid() -> str:
    return _sid.get()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


# ---- Postgres (Neon). Pooled, because opening a new connection per query is slow on a serverless host.
_pool = None


def _pg():
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(DATABASE_URL, min_size=0, max_size=4, open=True, timeout=30, check=ConnectionPool.check_connection,
                               kwargs={"row_factory": dict_row, "autocommit": True, "client_encoding": "utf8", "prepare_threshold": None})
    return _pool


def _pg_sql(sql: str) -> str:
    """The app's SQL is written for SQLite; translate the few differences."""
    ignore = "INSERT OR IGNORE INTO" in sql
    sql = sql.replace("INSERT OR IGNORE INTO", "INSERT INTO").replace("?", "%s")
    if ignore:
        sql += " ON CONFLICT DO NOTHING"
    return sql


def init() -> None:
    if PG:
        with _pg().connection() as c:
            c.execute(SCHEMA_PG)
        return
    with conn() as c:
        c.executescript(SCHEMA_SQLITE)
        # databases created before sessions existed: add the column, everything old belongs to "local"
        for table in ("holdings", "advice", "feedback"):
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}
            if "sid" not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN sid TEXT NOT NULL DEFAULT 'local'")
        c.execute("CREATE INDEX IF NOT EXISTS idx_holdings_sid ON holdings(sid)")


def purge_old_sessions(hours: float) -> int:
    """Delete visitor data older than `hours`. Never touches the owner's own ("local") data."""
    from datetime import timedelta

    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    n = 0
    for table in ("holdings", "advice", "feedback"):
        n += execute_count(f"DELETE FROM {table} WHERE sid != 'local' AND created < ?", (cutoff,))
    return n


def execute_count(sql: str, args: tuple = ()) -> int:
    """Run a write and return how many rows it touched."""
    if PG:
        with _pg().connection() as c:
            return c.execute(_pg_sql(sql), args).rowcount
    with conn() as c:
        return c.execute(sql, args).rowcount


def rows(sql: str, args: tuple = ()) -> list[dict]:
    if PG:
        with _pg().connection() as c:
            return [dict(r) for r in c.execute(_pg_sql(sql), args).fetchall()]
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def execute(sql: str, args: tuple = ()) -> int:
    """Run a write. For an INSERT, returns the new row's id (0 if it was ignored as a duplicate)."""
    if PG:
        is_insert = sql.lstrip().upper().startswith("INSERT")
        q = _pg_sql(sql) + (" RETURNING id" if is_insert else "")
        with _pg().connection() as c:
            row = c.execute(q, args).fetchone() if is_insert else (c.execute(q, args) and None)
            return int(row["id"]) if row else 0
    with conn() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid


def save_advice(model: str, prefs: dict, payload: dict) -> int:
    return execute(
        "INSERT INTO advice(created, model, prefs, payload, sid) VALUES (?,?,?,?,?)",
        (now(), model, json.dumps(prefs), json.dumps(payload), sid()),
    )
