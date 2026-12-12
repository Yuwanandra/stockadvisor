"""Market data: yfinance with disk cache, FX conversion, metadata, and a clearly-labelled synthetic fallback."""
from __future__ import annotations

import hashlib
import json
import logging
import pickle
import time
from datetime import date

import numpy as np
import pandas as pd

from .config import CACHE_DIR, DATA_DIR, DEMO_MODE, FETCH_PERIOD

log = logging.getLogger(__name__)

SUFFIX_REGION = {
    ".JK": ("ID", "IDR"), ".T": ("JP", "JPY"), ".HK": ("HK", "HKD"), ".SI": ("SG", "SGD"),
    ".L": ("UK", "GBP"), ".AX": ("AU", "AUD"), ".DE": ("DE", "EUR"), ".PA": ("FR", "EUR"),
    ".KS": ("KR", "KRW"), ".NS": ("IN", "INR"), ".TO": ("CA", "CAD"), ".KL": ("MY", "MYR"),
}
CRYPTO_SYMBOLS = {"BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "AVAX", "DOT", "LINK", "MATIC", "LTC", "TRX", "TON"}

# Small offline map so the demo/fallback still shows sensible sectors. Live data overrides it.
KNOWN = {
    "BBCA.JK": ("BCA", "Financials"), "BBRI.JK": ("Bank Rakyat Indonesia", "Financials"),
    "BMRI.JK": ("Bank Mandiri", "Financials"), "TLKM.JK": ("Telkom Indonesia", "Communication"),
    "ASII.JK": ("Astra International", "Industrials"), "UNVR.JK": ("Unilever Indonesia", "Consumer Staples"),
    "GOTO.JK": ("GoTo Gojek Tokopedia", "Technology"), "ANTM.JK": ("Aneka Tambang", "Materials"),
    "AAPL": ("Apple", "Technology"), "MSFT": ("Microsoft", "Technology"), "NVDA": ("NVIDIA", "Technology"),
    "GOOGL": ("Alphabet", "Communication"), "AMZN": ("Amazon", "Consumer Discretionary"),
    "TSLA": ("Tesla", "Consumer Discretionary"), "SPY": ("SPDR S&P 500 ETF", "ETF"),
    "BTC-USD": ("Bitcoin", "Crypto"), "ETH-USD": ("Ethereum", "Crypto"),
}

FX_FALLBACK = {"USD": 15800.0, "EUR": 17200.0, "JPY": 105.0, "SGD": 11700.0, "HKD": 2020.0, "GBP": 20100.0,
               "AUD": 10300.0, "KRW": 11.5, "INR": 190.0, "CAD": 11500.0, "MYR": 3500.0}


def normalize_ticker(raw: str, default_suffix: str | None = None) -> str:
    t = raw.strip().upper().replace(" ", "")
    if t in CRYPTO_SYMBOLS:
        return f"{t}-USD"
    if "." in t or "-" in t or t.startswith("^") or t.endswith("=X"):
        return t
    if default_suffix and t.isalpha() and len(t) == 4:  # IDX codes are 4 letters
        return t + default_suffix
    return t


def classify(ticker: str) -> dict:
    t = ticker.upper()
    if t.endswith("-USD") or t.endswith("-USDT"):
        return {"region": "GLOBAL", "currency": "USD", "asset_class": "Crypto"}
    for suf, (region, ccy) in SUFFIX_REGION.items():
        if t.endswith(suf):
            return {"region": region, "currency": ccy, "asset_class": "Equity"}
    return {"region": "US", "currency": "USD", "asset_class": "Equity"}


# ------------------------------------------------------------------ synthetic fallback
def _seed(key: str) -> int:
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)


def _synthetic_ohlcv(ticker: str) -> pd.DataFrame:
    """Deterministic geometric random walk with a shared market factor so correlations look realistic."""
    info = classify(ticker)
    idx = pd.bdate_range("2019-01-01", pd.Timestamp.today().normalize())
    n = len(idx)
    rng = np.random.default_rng(_seed(ticker))
    is_crypto = info["asset_class"] == "Crypto"
    market = np.random.default_rng(7 if not is_crypto else 11).normal(0.0004, 0.010, n)
    beta = 0.6 + (_seed(ticker + "b") % 80) / 100.0
    vol_idio = {"Crypto": 0.030, "Equity": 0.013}[info["asset_class"]]
    if ticker.startswith("^"):
        beta, vol_idio = 1.0, 0.002
    r = beta * market * (1.7 if is_crypto else 1.0) + rng.normal(0.0001, vol_idio, n)
    start = {"IDR": 5000.0, "USD": 120.0}.get(info["currency"], 1500.0) * (0.3 + (_seed(ticker + "p") % 200) / 100.0)
    if is_crypto:
        start = 20000.0 if ticker.startswith("BTC") else 1500.0
    close = start * np.exp(np.cumsum(r))
    open_ = np.roll(close, 1) * (1 + rng.normal(0, 0.003, n)); open_[0] = close[0]
    hi = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, n)))
    lo = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, n)))
    vol = rng.lognormal(mean=15, sigma=0.4, size=n) * (1 + 15 * np.abs(r))
    return pd.DataFrame({"Open": open_, "High": hi, "Low": lo, "Close": close, "Volume": vol}, index=idx)


# ------------------------------------------------------------------ live fetchers (cached daily)
def _safe(t: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in t)


def _clean_index(df: pd.DataFrame) -> pd.DataFrame:
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_convert(None)
    df = df.copy()
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    # Yahoo returns a blank row for a session that has not closed yet (and for market holidays): drop it.
    if "Close" in df:
        df = df[df["Close"].notna()]
        if "Volume" in df:
            df["Volume"] = df["Volume"].fillna(0)
    return df


def fetch_ohlcv(ticker: str, period: str = FETCH_PERIOD) -> tuple[pd.DataFrame, str]:
    """Returns (OHLCV dataframe in local currency, source) where source is 'yfinance' or 'demo'."""
    path = CACHE_DIR / f"{_safe(ticker)}_{period}_{date.today()}.pkl"
    if path.exists():
        try:
            cdf, csrc = pickle.loads(path.read_bytes())
            return _clean_index(cdf), csrc  # re-clean so a cache written before this fix cannot keep a blank last row
        except Exception:  # noqa: BLE001
            path.unlink(missing_ok=True)
    df, src = None, "demo"
    if DEMO_MODE != "always":
        try:
            import yfinance as yf

            raw = yf.Ticker(ticker).history(period=period, auto_adjust=True)
            if raw is not None and len(raw) > 30:
                df, src = _clean_index(raw[["Open", "High", "Low", "Close", "Volume"]]), "yfinance"
        except Exception as e:  # noqa: BLE001
            log.warning("yfinance failed for %s: %s", ticker, e)
    if df is None:
        if DEMO_MODE == "never":
            raise RuntimeError(f"No live data for {ticker} and SA_DEMO=never")
        df = _synthetic_ohlcv(ticker).tail(520)
    if src == "yfinance" or DEMO_MODE == "always":
        path.write_bytes(pickle.dumps((df, src)))
    return df, src


def fetch_fx(ccy: str, base: str) -> tuple[pd.Series | None, str]:
    """Series of (1 unit of ccy) in base currency, or None if ccy == base."""
    if ccy == base:
        return None, "none"
    pair = f"{ccy}{base}=X"
    df, src = fetch_ohlcv(pair)
    if src == "demo":  # replace the meaningless synthetic level with a plausible one, keep the wiggle
        level = FX_FALLBACK.get(ccy, 1.0)
        s = df["Close"] / df["Close"].iloc[-1] * level
        return s.rolling(20, min_periods=1).mean(), "demo"
    return df["Close"], src


def get_meta(ticker: str) -> dict:
    path = DATA_DIR / "meta" / f"{_safe(ticker)}.json"
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        return json.loads(path.read_text())
    base = classify(ticker)
    name, sector = KNOWN.get(ticker, (ticker, "Unknown"))
    meta = {**base, "name": name, "sector": sector, "beta": None, "dividend_yield": None, "market_cap": None, "live": False}
    if DEMO_MODE != "always":
        try:
            import yfinance as yf

            info = yf.Ticker(ticker).info or {}
            if info.get("quoteType") or info.get("shortName"):
                qt = (info.get("quoteType") or "").upper()
                meta.update({
                    "name": info.get("longName") or info.get("shortName") or name,
                    "sector": info.get("sector") or ("ETF" if qt == "ETF" else sector),
                    "asset_class": {"ETF": "ETF", "CRYPTOCURRENCY": "Crypto", "MUTUALFUND": "Fund"}.get(qt, meta["asset_class"]),
                    "currency": info.get("currency") or meta["currency"],
                    "beta": info.get("beta"), "dividend_yield": info.get("dividendYield"),
                    "market_cap": info.get("marketCap"), "live": True,
                })
                path.write_text(json.dumps(meta))
        except Exception as e:  # noqa: BLE001
            log.warning("meta failed for %s: %s", ticker, e)
    return meta
