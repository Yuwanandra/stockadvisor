"""Retrieval for the advisor.

Backends (auto-selected):
  * ChromaDB + sentence-transformers (semantic) when installed
  * TF-IDF cosine similarity (scikit-learn) otherwise. Works anywhere, zero downloads.

Retrieval is ticker-aware: for each holding we pull its own documents first, then fill with market-wide ones.
"""
from __future__ import annotations

import logging

from . import db
from .config import CHROMA_PATH

log = logging.getLogger(__name__)
_chroma = None
_chroma_tried = False


def _get_chroma():
    global _chroma, _chroma_tried
    if _chroma_tried:
        return _chroma
    _chroma_tried = True
    try:
        import chromadb
        from chromadb.utils import embedding_functions

        client = chromadb.PersistentClient(path=str(CHROMA_PATH))
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        _chroma = client.get_or_create_collection("evidence", embedding_function=ef)
    except Exception as e:  # noqa: BLE001
        log.info("Chroma unavailable (%s); using TF-IDF retrieval.", e)
    return _chroma


def backend_name() -> str:
    return "chromadb+MiniLM" if _get_chroma() is not None else "tfidf"


def index_new() -> int:
    """Push any documents not yet in the vector store (no-op for TF-IDF, which indexes on the fly)."""
    col = _get_chroma()
    if col is None:
        return 0
    have = set(col.get()["ids"])
    new = [d for d in db.rows("SELECT * FROM docs") if str(d["id"]) not in have]
    for i in range(0, len(new), 64):
        b = new[i:i + 64]
        col.add(ids=[str(d["id"]) for d in b], documents=[f"{d['title']}. {d['text']}" for d in b],
                metadatas=[{"ticker": d["ticker"], "tier": d["tier"]} for d in b])
    return len(new)


def _tfidf_rank(query: str, docs: list[dict], k: int) -> list[dict]:
    if not docs:
        return []
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    corpus = [f"{d['title']}. {d['text']}" for d in docs]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=20000)
    m = vec.fit_transform(corpus + [query])
    sims = cosine_similarity(m[-1], m[:-1]).ravel()
    order = sims.argsort()[::-1][:k]
    return [{**docs[i], "score": float(sims[i])} for i in order]


def retrieve(ticker: str, query: str, k: int = 6) -> list[dict]:
    own = db.rows("SELECT * FROM docs WHERE ticker=? ORDER BY id DESC LIMIT 200", (ticker,))
    market = db.rows("SELECT * FROM docs WHERE ticker='MARKET' ORDER BY id DESC LIMIT 100")
    col = _get_chroma()
    if col is not None and (own or market):
        try:
            res = col.query(query_texts=[query], n_results=k,
                            where={"$or": [{"ticker": ticker}, {"ticker": "MARKET"}]})
            ids = [int(i) for i in res["ids"][0]]
            if ids:
                q = ",".join("?" * len(ids))
                got = {d["id"]: d for d in db.rows(f"SELECT * FROM docs WHERE id IN ({q})", tuple(ids))}
                return [got[i] for i in ids if i in got]
        except Exception as e:  # noqa: BLE001
            log.warning("chroma query failed: %s", e)
    return _tfidf_rank(query, own + market, k)


def evidence_block(ticker: str, name: str | None, k: int = 3) -> tuple[str, list[dict]]:
    """Formatted, tier-labelled evidence for the LLM prompt, plus the raw docs for the UI/PDF citations."""
    docs = retrieve(ticker, f"{ticker} {name or ''} earnings outlook risk news price", k)
    lines = []
    for i, d in enumerate(docs, 1):
        lines.append(f"[{i}] ({d['tier']}; {d['source']}; sentiment {d['sentiment']:+.2f}) {d['title'][:110]} - {d['text'][:150]}")
    return "\n".join(lines) if lines else "(no retrieved documents)", docs
