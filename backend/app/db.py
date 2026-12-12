from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

from .config import DB_PATH

SCHEMA = """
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


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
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
    with conn() as c:
        for table in ("holdings", "advice", "feedback"):
            n += c.execute(f"DELETE FROM {table} WHERE sid != 'local' AND created < ?", (cutoff,)).rowcount
    return n


def rows(sql: str, args: tuple = ()) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def execute(sql: str, args: tuple = ()) -> int:
    with conn() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid


def save_advice(model: str, prefs: dict, payload: dict) -> int:
    return execute(
        "INSERT INTO advice(created, model, prefs, payload, sid) VALUES (?,?,?,?,?)",
        (now(), model, json.dumps(prefs), json.dumps(payload), sid()),
    )
