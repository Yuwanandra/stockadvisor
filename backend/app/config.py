"""Central configuration. Everything can be overridden with SA_* environment variables."""
from __future__ import annotations

import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
# On Vercel the code folder is read-only and every request may land on a fresh machine: use /tmp, and switch on the public-demo defaults.
ON_VERCEL = bool(os.getenv("VERCEL"))
if ON_VERCEL:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl")
DATA_DIR = Path(os.getenv("SA_DATA_DIR", "/tmp/stockadvisor" if ON_VERCEL else BASE / "data"))
CACHE_DIR = DATA_DIR / "cache"
for _d in (DATA_DIR, CACHE_DIR, DATA_DIR / "meta", DATA_DIR / "reports"):
    _d.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "stockadvisor.sqlite3"
# A Postgres address (for example from Neon) switches the storage from the local SQLite file to that database.
DATABASE_URL = os.getenv("SA_DATABASE_URL") or os.getenv("DATABASE_URL") or ""
CHROMA_PATH = DATA_DIR / "chroma"

BASE_CCY = os.getenv("SA_BASE_CCY", "IDR")
RISK_FREE = float(os.getenv("SA_RISK_FREE", "0.06"))  # annual, ~Indonesian govt bond yield

# "auto"  : use live data, fall back to clearly-labelled synthetic data if the fetch fails
# "never" : live data only (raise on failure)
# "always": always synthetic (offline demo / tests)
DEMO_MODE = os.getenv("SA_DEMO", "always" if ON_VERCEL else "auto")

PERIODS_DAYS = {"3mo": 63, "6mo": 126, "1y": 252, "2y": 504}
FETCH_PERIOD = "2y"  # always fetch 2y so MA200 etc. are available, then slice for display

BENCHMARKS = {
    "ID": ("^JKSE", "IHSG (Jakarta Composite)"),
    "US": ("^GSPC", "S&P 500"),
    "GLOBAL": ("URTH", "MSCI World ETF"),
    "CRYPTO": ("BTC-USD", "Bitcoin"),
}

# ---- public hosting ----
# SA_PUBLIC=1 turns on the safeguards for a website anyone can open: every visitor needs a session id and only sees their
# own holdings, old sessions are deleted, requests are rate-limited, and uploads are capped.
PUBLIC = os.getenv("SA_PUBLIC", "1" if ON_VERCEL else "0") == "1"
SESSION_TTL_HOURS = float(os.getenv("SA_SESSION_TTL_HOURS", "24"))
MAX_HOLDINGS = int(os.getenv("SA_MAX_HOLDINGS", "60")) if PUBLIC else 10_000
MAX_UPLOAD_BYTES = 1_000_000 if PUBLIC else 5_000_000
CORS_ORIGINS = [o.strip() for o in os.getenv("SA_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
CORS_REGEX = os.getenv("SA_CORS_REGEX") or None  # e.g. https://.*\.vercel\.app
RATE_GENERAL_PER_MIN = int(os.getenv("SA_RATE_GENERAL", "120"))
RATE_HEAVY_PER_MIN = int(os.getenv("SA_RATE_HEAVY", "8"))  # advice, PDF, news refresh

# ---- local LLM (Ollama) ----
OLLAMA_URL = os.getenv("SA_OLLAMA_URL", "http://localhost:11434")
# After LoRA training + export, register your model as "stockadvisor" and set SA_OLLAMA_MODEL=stockadvisor
OLLAMA_MODEL = os.getenv("SA_OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")
LLM_TIMEOUT = float(os.getenv("SA_LLM_TIMEOUT", "240"))

# ---- scraping ----
USER_AGENT = os.getenv("SA_USER_AGENT", "StockAdvisor/0.1 (personal research tool; contact: set SA_USER_AGENT)")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")  # optional, raises rate limit 60/h -> 5000/h

# Official / mainstream RSS feeds. Add or remove freely.
RSS_FEEDS = [
    ("CNBC Indonesia Market", "https://www.cnbcindonesia.com/market/rss", "media"),
    ("Kontan Investasi", "https://investasi.kontan.co.id/rss", "media"),
    ("Yahoo Finance Top", "https://finance.yahoo.com/news/rssindex", "media"),
    ("MarketWatch Top", "https://feeds.content.dowjones.io/public/rss/mw_topstories", "media"),
]

REDDIT_SUBS = ["stocks", "investing", "CryptoCurrency", "wallstreetbets", "finansial", "SahamIndonesia"]

# Raw GitHub dataset URLs (CSV) you want ingested as "unofficial data". Example:
# "https://raw.githubusercontent.com/<user>/<repo>/main/idx_fundamentals.csv"
GITHUB_DATASET_URLS = [u for u in os.getenv("SA_GITHUB_DATASETS", "").split(",") if u.strip()]

# Source trust tiers shown in the UI and given to the LLM so it can weigh evidence.
TIERS = {
    "official": "Regulator / company filings",
    "media": "Established news media",
    "social": "Social media (opinion, unverified)",
    "github": "Unofficial GitHub data (unverified, may be stale)",
}
