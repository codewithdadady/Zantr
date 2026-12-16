"""SQLite access. One file per workspace, foreign keys always on."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import VERSIONS
from .util import now

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    if readonly:
        conn.execute("PRAGMA query_only = ON")
    else:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


# Columns that came later. A database made before them gets them here; nothing that was read is lost.
ADDED = (("episode_event", "implied", "TEXT"), ("episode_event", "proof_passage", "TEXT REFERENCES passage(id) ON DELETE SET NULL"), ("episode_event", "proof_quote", "TEXT"))


def initialise(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    found = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    if found is None:
        conn.execute("INSERT INTO meta(key, value) VALUES ('schema_version', ?)", (VERSIONS["schema"],))
        conn.execute("INSERT INTO meta(key, value) VALUES ('created_at', ?)", (now(),))
    elif found["value"] != VERSIONS["schema"]:
        raise RuntimeError(
            f"This database uses schema {found['value']} and the code expects {VERSIONS['schema']}. "
            "Move the data folder aside and run `zantr process` again; corrections can be exported first with "
            "`zantr corrections export`."
        )
    for table, column, kind in ADDED:
        if column not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            conn.commit()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """All or nothing. Nested calls join the outer transaction."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def upsert(conn: sqlite3.Connection, table: str, row: dict[str, Any], key: str | Iterable[str] = "id") -> None:
    keys = [key] if isinstance(key, str) else list(key)
    cols = list(row)
    updates = [c for c in cols if c not in keys]
    action = "DO UPDATE SET " + ", ".join(f"{c}=excluded.{c}" for c in updates) if updates else "DO NOTHING"
    conn.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
        f"ON CONFLICT ({', '.join(keys)}) {action}",
        [row[c] for c in cols],
    )


def rows(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, tuple(args))]


def one(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> dict[str, Any] | None:
    r = conn.execute(sql, tuple(args)).fetchone()
    return dict(r) if r else None


def scalar(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> Any:
    r = conn.execute(sql, tuple(args)).fetchone()
    return r[0] if r else None
