"""Stage 7: search indexes.

Passages are indexed by the database itself the moment they change. This stage indexes the extracted records and
builds the meaning index: word patterns learned from the archive alone (latent semantic analysis). It runs on this
computer, downloads nothing, and finds passages that make the same point in different words.
"""

from __future__ import annotations

import sqlite3
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.sparse.linalg import svds

from .. import db
from ..util import digest, loads
from .text import Vocabulary, tokens

MIN_PASSAGES = 40                                   # below this there is too little text to learn from
DIMENSIONS = 160


def run(conn: sqlite3.Connection, folder: Path | None = None) -> dict:
    n = index_records(conn)
    folder = folder or _folder(conn)
    built = build_meaning(conn, folder)
    return {"records_indexed": n, "passages_indexed": db.scalar(conn, "SELECT COUNT(*) FROM passage"), "meaning_index": built}


def _folder(conn: sqlite3.Connection) -> Path:
    return Path(db.rows(conn, "PRAGMA database_list")[0]["file"]).parent


def index_records(conn: sqlite3.Connection, record_ids: list[str] | None = None) -> int:
    with db.transaction(conn):
        if record_ids is None:
            conn.execute("DELETE FROM record_fts")
        else:
            conn.executemany("DELETE FROM record_fts WHERE record_id=?", [(i,) for i in record_ids])
        where = "" if record_ids is None else f"AND r.id IN ({','.join('?' * len(record_ids))})"
        conn.execute(f"""
            INSERT INTO record_fts(record_id, body)
            SELECT r.id, r.headline || ' ' || COALESCE(n.statement,'') || ' ' || COALESCE(n.context,'') || ' ' || COALESCE(n.qualifiers,'') || ' ' || COALESCE(m.what,'') || ' ' || COALESCE(m.assessment,'') || ' ' ||
                   COALESCE(x.statement,'') || ' ' || COALESCE(t.symbol_text,'') || ' ' || COALESCE(t.company_text,'') || ' ' ||
                   COALESCE((SELECT group_concat(quote, ' ') FROM citation WHERE record_id=r.id),'') || ' ' ||
                   COALESCE((SELECT group_concat(answer, ' ') FROM trade_reason WHERE report_id=r.id),'') || ' ' ||
                   COALESCE((SELECT group_concat(tt.name, ' ') FROM record_term rt JOIN term tt ON tt.id=rt.term_id WHERE rt.record_id=r.id),'')
            FROM record r LEFT JOIN note n ON n.record_id=r.id LEFT JOIN market_note m ON m.record_id=r.id LEFT JOIN mention x ON x.record_id=r.id LEFT JOIN trade_report t ON t.record_id=r.id
            WHERE r.status='active' AND r.type != 'trade_event' {where}""", record_ids or [])
    return db.scalar(conn, "SELECT COUNT(*) FROM record_fts")


def build_meaning(conn: sqlite3.Connection, folder: Path) -> str:
    rows = db.rows(conn, "SELECT id, text FROM passage WHERE kind != 'chart_label' AND word_count >= 5 ORDER BY rid")
    path = folder / "meaning.npz"
    if len(rows) < MIN_PASSAGES:
        path.unlink(missing_ok=True)
        return f"off: needs {MIN_PASSAGES} passages, has {len(rows)}"
    stamp = digest(*[r["id"] for r in rows])
    if path.exists():
        with np.load(path, allow_pickle=False) as saved:
            if str(saved["stamp"]) == stamp:
                return "up to date"
    texts = [tokens(r["text"]) for r in rows]
    vocab = Vocabulary(texts, min_docs=2)
    x = vocab.matrix(texts)
    k = min(DIMENSIONS, min(x.shape) - 1, max(8, len(rows) // 4))
    u, s, vt = svds(x.astype(np.float64), k=k, random_state=0)
    order = np.argsort(-s)
    vectors = (u[:, order] * s[order]).astype(np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1
    features = sorted(vocab.index, key=vocab.index.get)
    tmp = path.with_suffix(".tmp.npz")
    np.savez(tmp, stamp=np.array(stamp), ids=np.array([r["id"] for r in rows]), vectors=vectors / norms, components=vt[order].astype(np.float32),
             idf=vocab.idf.astype(np.float32), features=np.array(features))
    tmp.replace(path)
    return f"{len(rows)} passages, {k} dimensions"


class Meaning:
    def __init__(self, path: Path) -> None:
        with np.load(path, allow_pickle=False) as d:
            self.ids, self.vectors, self.components = d["ids"], d["vectors"], d["components"]
            self.vocab = Vocabulary.__new__(Vocabulary)
            self.vocab.pairs = True
            self.vocab.index = {str(f): i for i, f in enumerate(d["features"])}
            self.vocab.idf = d["idf"]

    def nearest(self, query: str, *, limit: int, floor: float = 0.3) -> list[tuple[str, float]]:
        q = self.vocab.matrix([tokens(query)])
        if q.nnz == 0:
            return []
        v = np.asarray(q @ self.components.T).ravel()
        n = np.linalg.norm(v)
        if n == 0:
            return []
        scores = self.vectors @ (v / n)
        top = np.argpartition(-scores, min(limit, len(scores) - 1))[:limit]
        return [(str(self.ids[i]), float(scores[i])) for i in top[np.argsort(-scores[top])] if scores[i] >= floor]


@lru_cache(maxsize=2)
def _load(path: str, _modified: float) -> Meaning:
    return Meaning(Path(path))


def meaning(conn: sqlite3.Connection) -> Meaning | None:
    path = _folder(conn) / "meaning.npz"
    return _load(str(path), path.stat().st_mtime) if path.exists() else None


def meaning_status(conn: sqlite3.Connection) -> bool:
    return (_folder(conn) / "meaning.npz").exists()


def json_list(value: str | None) -> list:
    return loads(value, []) or []
