"""Collect evidence from official/media RSS, Reddit (public JSON), and unofficial GitHub data.

Every document is stored with a trust *tier* so the advisor (and the user) can weigh it.
All network calls are best-effort: a failing source never breaks the app.
"""
from __future__ import annotations

import csv
import io
import logging
import re
from datetime import datetime, timezone

import feedparser
import httpx
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from . import db
from .config import GITHUB_DATASET_URLS, GITHUB_TOKEN, REDDIT_SUBS, RSS_FEEDS, USER_AGENT

log = logging.getLogger(__name__)
_sia = SentimentIntensityAnalyzer()
HEADERS = {"User-Agent": USER_AGENT}


def sentiment(text: str) -> float:
    return _sia.polarity_scores(text[:2000])["compound"]


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _terms(ticker: str, name: str | None) -> list[str]:
    base = ticker.split(".")[0].split("-")[0]
    t = [base.lower()]
    if name and name != ticker:
        t.append(re.sub(r"\b(inc|corp|corporation|tbk|pt|ltd|plc|co)\b\.?", "", name.lower()).strip())
    return [x for x in t if len(x) >= 3]


def _match(text: str, terms: list[str]) -> bool:
    low = text.lower()
    return any(re.search(rf"\b{re.escape(t)}\b", low) for t in terms)


def _store(url, source, tier, ticker, title, text, published) -> bool:
    try:
        db.execute(
            "INSERT OR IGNORE INTO docs(url, source, tier, ticker, title, text, published, sentiment, fetched) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (url, source, tier, ticker, title, text[:4000], published, sentiment(f"{title}. {text}"), db.now()),
        )
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("store failed: %s", e)
        return False


def fetch_rss(watch: dict[str, str | None]) -> int:
    """watch = {ticker: company name}. Matches feed items that mention a holding; keeps general market items as ticker='MARKET'."""
    n = 0
    for source, url, tier in RSS_FEEDS:
        try:
            r = httpx.get(url, headers=HEADERS, timeout=15, follow_redirects=True)
            feed = feedparser.parse(r.content)
        except Exception as e:  # noqa: BLE001
            log.warning("RSS %s failed: %s", source, e)
            continue
        for e in feed.entries[:60]:
            title, summary = e.get("title", ""), _strip(e.get("summary", ""))
            link = e.get("link")
            if not link:
                continue
            published = e.get("published", "")
            hit = False
            for t, name in watch.items():
                if _match(f"{title} {summary}", _terms(t, name)):
                    n += _store(link, source, tier, t, title, summary, published)
                    hit = True
            if not hit:
                n += _store(link, source, tier, "MARKET", title, summary, published)
    return n


def fetch_reddit(watch: dict[str, str | None]) -> int:
    n = 0
    for sub in REDDIT_SUBS:
        try:
            r = httpx.get(f"https://www.reddit.com/r/{sub}/hot.json?limit=50", headers=HEADERS, timeout=15)
            if r.status_code != 200:
                continue
            for c in r.json()["data"]["children"]:
                d = c["data"]
                title, body = d.get("title", ""), d.get("selftext", "")
                url = "https://www.reddit.com" + d.get("permalink", "")
                pub = datetime.fromtimestamp(d.get("created_utc", 0), tz=timezone.utc).isoformat()
                for t, name in watch.items():
                    if _match(f"{title} {body}", _terms(t, name)):
                        n += _store(url, f"r/{sub}", "social", t, title, body, pub)
        except Exception as e:  # noqa: BLE001
            log.warning("Reddit r/%s failed: %s", sub, e)
    return n


def fetch_github(watch: dict[str, str | None]) -> int:
    """Unofficial data from GitHub.

    1. Any raw CSV URLs configured in SA_GITHUB_DATASETS (rows mentioning a held ticker become documents).
    2. Repository search for each ticker (READMEs/descriptions of datasets, scrapers, analyses) -> 'github' tier.
    """
    n = 0
    gh_headers = {**HEADERS, "Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        gh_headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    for url in GITHUB_DATASET_URLS:
        try:
            txt = httpx.get(url.strip(), headers=HEADERS, timeout=30, follow_redirects=True).text
            for row in csv.DictReader(io.StringIO(txt)):
                blob = " ".join(str(v) for v in row.values())
                for t, name in watch.items():
                    if _match(blob, _terms(t, name)):
                        n += _store(f"{url}#{t}:{hash(blob) & 0xffffff}", f"GitHub dataset ({url.split('/')[4]})", "github",
                                    t, f"{t} data row", blob, "")
        except Exception as e:  # noqa: BLE001
            log.warning("GitHub dataset %s failed: %s", url, e)

    for t, name in list(watch.items())[:10]:  # keep inside the unauthenticated rate limit
        q = f"{t.split('.')[0]} stock in:name,description,readme"
        try:
            r = httpx.get("https://api.github.com/search/repositories", params={"q": q, "sort": "updated", "per_page": 5},
                          headers=gh_headers, timeout=15)
            if r.status_code != 200:
                continue
            for repo in r.json().get("items", []):
                desc = repo.get("description") or ""
                n += _store(repo["html_url"], f"GitHub: {repo['full_name']}", "github", t, repo["name"],
                            f"{desc} (stars: {repo['stargazers_count']}, updated: {repo['pushed_at'][:10]})", repo["pushed_at"])
        except Exception as e:  # noqa: BLE001
            log.warning("GitHub search %s failed: %s", t, e)
    return n


def refresh(watch: dict[str, str | None], sources: list[str] | None = None) -> dict[str, int]:
    sources = sources or ["rss", "reddit", "github"]
    out = {}
    if "rss" in sources: out["rss"] = fetch_rss(watch)
    if "reddit" in sources: out["reddit"] = fetch_reddit(watch)
    if "github" in sources: out["github"] = fetch_github(watch)
    return out


def sentiment_summary(ticker: str) -> dict:
    rows = db.rows("SELECT tier, sentiment FROM docs WHERE ticker=?", (ticker,))
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(r["tier"], []).append(r["sentiment"] or 0.0)
    return {k: {"n": len(v), "avg": round(sum(v) / len(v), 3)} for k, v in by.items()}


def demo_documents(tickers: list[str]) -> int:
    """Seed clearly-labelled sample documents when the sandbox/offline can't scrape, so RAG can be tried."""
    n = 0
    samples = [
        ("media", "Demo News", "{t} reports quarterly results ahead of analyst expectations", "Revenue grew while margins held steady. Management raised guidance."),
        ("media", "Demo News", "Regulators open review into sector practices affecting {t}", "Analysts warn of potential compliance costs and uncertainty."),
        ("social", "Demo Social", "Is {t} a buy here? Chart looks like a breakout", "Retail traders are excited about momentum; some note valuation is stretched."),
        ("github", "Demo GitHub", "{t}-fundamentals-dataset", "Community-maintained CSV of quarterly fundamentals. Unofficial, last updated recently."),
    ]
    for t in tickers:
        for i, (tier, src, title, text) in enumerate(samples):
            n += _store(f"demo://{t}/{i}", f"[DEMO] {src}", tier, t, title.format(t=t), text, db.now())
    return n
