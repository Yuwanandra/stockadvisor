from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import advisor, analytics, db, portfolio, rag, report, scrapers
from .config import (BASE_CCY, CORS_ORIGINS, CORS_REGEX, DEMO_MODE, MAX_UPLOAD_BYTES, OLLAMA_MODEL, PUBLIC, RATE_GENERAL_PER_MIN,
                     RATE_HEAVY_PER_MIN, SESSION_TTL_HOURS)
from .explain import EXPLAIN, dynamic


_ready = False
_ready_lock = threading.Lock()


def ensure_ready() -> None:
    """Create tables and seed the demo library once per process. Serverless hosts have no dependable startup hook, so the
    first request calls this too."""
    global _ready
    if _ready:
        return
    with _ready_lock:
        if _ready:
            return
        db.init()
        if PUBLIC:
            db.purge_old_sessions(SESSION_TTL_HOURS)
            if not db.rows("SELECT id FROM docs LIMIT 1"):  # no scraped news yet: seed clearly-labelled samples
                scrapers.demo_documents([h["ticker"] for h in portfolio.sample()])
        _ready = True


@asynccontextmanager
async def lifespan(_: FastAPI):
    await run_in_threadpool(ensure_ready)
    yield


app = FastAPI(title="StockAdvisor", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_origin_regex=CORS_REGEX, allow_methods=["*"], allow_headers=["*"])

# ---- visitor sessions and rate limits (only enforced when SA_PUBLIC=1; on your own computer nothing changes)
_SID_OK = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_HEAVY = ("/api/advice", "/api/report.pdf", "/api/evidence/refresh")
_hits: dict[str, deque] = defaultdict(deque)
_last_purge = 0.0


def _limited(key: str, limit: int) -> bool:
    now, q = time.monotonic(), _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


@app.middleware("http")
async def visitor_session(request: Request, call_next):
    global _last_purge
    if request.method == "OPTIONS" or not request.url.path.startswith("/api/"):
        return await call_next(request)
    if not _ready:
        await run_in_threadpool(ensure_ready)
    if PUBLIC:
        ip = request.client.host if request.client else "?"
        if len(_hits) > 5000:  # forget idle visitors so memory stays flat
            for k in [k for k, q in _hits.items() if not q or time.monotonic() - q[-1] > 60]:
                _hits.pop(k, None)
        if _limited(f"g:{ip}", RATE_GENERAL_PER_MIN) or (request.url.path in _HEAVY and _limited(f"h:{ip}", RATE_HEAVY_PER_MIN)):
            return JSONResponse({"detail": "Too many requests. Wait a minute and try again."}, status_code=429)
        if time.monotonic() - _last_purge > 600:
            _last_purge = time.monotonic()
            await run_in_threadpool(db.purge_old_sessions, SESSION_TTL_HOURS)
        sid = request.headers.get("x-session", "")
        if not _SID_OK.match(sid):
            return JSONResponse({"detail": "Missing or invalid session. Reload the page."}, status_code=400)
        db.set_sid(sid)
    return await call_next(request)


class Filters(BaseModel):
    regions: list[str] = []
    currencies: list[str] = []
    asset_classes: list[str] = []
    sectors: list[str] = []
    risk_buckets: list[str] = []
    min_weight: Optional[float] = None


class Prefs(BaseModel):
    risk: str = Field("medium", pattern="^(low|medium|high)$")
    horizon: str = Field("long", pattern="^(short|medium|long)$")
    max_pos: float = Field(0.25, gt=0.01, le=1)


class SnapshotReq(BaseModel):
    filters: Filters = Filters()
    period: str = "1y"
    benchmark: Optional[str] = None
    base_ccy: str = BASE_CCY


class AdviceReq(SnapshotReq):
    prefs: Prefs = Prefs()
    use_llm: bool = True
    refresh_sources: bool = False


class Holding(BaseModel):
    ticker: str
    qty: float = Field(gt=0)
    avg_cost: float = Field(gt=0)
    currency: Optional[str] = None
    note: Optional[str] = None


class FeedbackReq(BaseModel):
    advice_id: int
    ticker: str
    rating: int = Field(ge=-1, le=1)
    edited_action: Optional[str] = None
    comment: Optional[str] = None


def _snap(req: SnapshotReq) -> dict:
    hs = portfolio.list_all()
    if not hs:
        raise HTTPException(400, "Portfolio is empty. Import a file, add holdings, or load the sample portfolio.")
    s = analytics.snapshot(hs, req.filters.model_dump(), req.period, req.benchmark, req.base_ccy)
    if s.get("empty"):
        raise HTTPException(422, "Your filters hide every holding. Loosen them to see results.")
    return s


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"ollama": advisor.ollama_available(), "model": OLLAMA_MODEL, "rag": rag.backend_name(),
            "holdings": len(portfolio.list_all()), "docs": db.rows("SELECT COUNT(*) AS n FROM docs")[0]["n"], "base_ccy": BASE_CCY,
            "public": PUBLIC, "synthetic_prices": DEMO_MODE == "always", "session_hours": SESSION_TTL_HOURS}


# ---- portfolio
@app.get("/api/holdings")
def holdings():
    return portfolio.list_all()


@app.post("/api/holdings")
def add_holding(h: Holding):
    try:
        return {"id": portfolio.add(h.model_dump())}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/holdings/{hid}")
def del_holding(hid: int):
    portfolio.remove(hid)
    return {"ok": True}


@app.post("/api/holdings/sample")
def load_sample():
    try:
        portfolio.replace_all(portfolio.sample())
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "n": len(portfolio.list_all())}


@app.post("/api/holdings/import")
async def import_holdings(file: UploadFile = File(...), broker: str = Form("generic"), replace: bool = Form(True)):
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File too large ({MAX_UPLOAD_BYTES // 1_000_000} MB max).")
    try:
        items, warnings = portfolio.parse_upload(content, file.filename or "upload.csv", broker)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not items:
        raise HTTPException(400, "No valid rows found. " + " ".join(warnings[:3]))
    try:
        if replace:
            portfolio.replace_all(items)
        else:
            for h in items:
                portfolio.add(h)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"imported": len(items), "warnings": warnings}


# ---- analytics
@app.post("/api/snapshot")
def snapshot(req: SnapshotReq):
    return _snap(req)


@app.get("/api/explanations")
def explanations():
    return EXPLAIN


@app.post("/api/explanations/personal")
def personal(req: SnapshotReq):
    return dynamic(_snap(req))


# ---- evidence
class RefreshReq(BaseModel):
    sources: list[str] = ["rss", "reddit", "github"]


@app.post("/api/evidence/refresh")
def refresh(req: RefreshReq):
    hs = portfolio.list_all()
    if not hs:
        raise HTTPException(400, "Add holdings first.")
    from . import market
    watch = {h["ticker"]: market.get_meta(h["ticker"])["name"] for h in hs}
    out = scrapers.refresh(watch, req.sources)
    if sum(out.values()) == 0:
        out["note"] = "No sources reachable from here. Use 'Load demo evidence' to try the pipeline offline."
    return out


@app.post("/api/evidence/demo")
def demo_evidence():
    n = scrapers.demo_documents([h["ticker"] for h in portfolio.list_all()][:12])
    return {"added": n}


@app.get("/api/evidence/{ticker}")
def evidence(ticker: str):
    return db.rows("SELECT id, source, tier, title, url, published, sentiment FROM docs WHERE ticker IN (?, 'MARKET') ORDER BY id DESC LIMIT 40", (ticker,))


@app.get("/api/sentiment")
def sentiment():
    return {h["ticker"]: scrapers.sentiment_summary(h["ticker"]) for h in portfolio.list_all()}


# ---- advice
@app.post("/api/advice")
def advice(req: AdviceReq):
    snap = _snap(req)
    return advisor.advise(snap, req.prefs.model_dump(), req.use_llm, req.refresh_sources)


@app.post("/api/feedback")
def feedback(f: FeedbackReq):
    db.execute("INSERT INTO feedback(advice_id, ticker, rating, edited_action, comment, created, sid) VALUES (?,?,?,?,?,?,?)",
               (f.advice_id, f.ticker, f.rating, f.edited_action, f.comment, db.now(), db.sid()))
    return {"ok": True}


@app.get("/api/advice/latest")
def latest_advice():
    import json
    r = db.rows("SELECT payload FROM advice WHERE sid=? ORDER BY id DESC LIMIT 1", (db.sid(),))
    return json.loads(r[0]["payload"]) if r else None


# ---- PDF
@app.post("/api/report.pdf")
def pdf(req: AdviceReq):
    snap = _snap(req)
    adv = advisor.advise(snap, req.prefs.model_dump(), req.use_llm, req.refresh_sources)
    data = report.build_pdf(snap, adv)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="portfolio-review.pdf"'})
