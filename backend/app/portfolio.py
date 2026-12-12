"""Portfolio import (CSV / Excel / manual) and storage.

Broker presets are header-alias based and best-effort: brokers change export formats, so if a
file does not parse, send a sample (with numbers changed) and add its headers to ALIASES.
"""
from __future__ import annotations

import io
import re

import pandas as pd

from . import db
from .config import MAX_HOLDINGS
from .market import CRYPTO_SYMBOLS, normalize_ticker

ALIASES = {
    "ticker": ["ticker", "symbol", "code", "kode", "kode saham", "saham", "stock", "stock code", "instrument", "asset"],
    "qty": ["qty", "quantity", "shares", "jumlah", "volume", "balance", "units", "amount", "lot", "lots"],
    "avg_cost": ["avg_cost", "avg cost", "avg price", "average price", "avg", "harga rata-rata", "harga rata rata",
                 "avg. price", "cost", "buy price", "purchase price", "average cost"],
    "currency": ["currency", "ccy", "mata uang"],
    "note": ["note", "notes", "catatan"],
}
BROKER_PRESETS = {
    # broker: (ticker suffix for bare codes, lot size multiplier when the qty column is named 'lot')
    "generic": (None, 1),
    "stockbit": (".JK", 100),
    "ipot": (".JK", 100),
    "indopremier": (".JK", 100),
    "ajaib": (".JK", 100),
    "bibit": (".JK", 1),
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


def _map_columns(cols: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    normed = {c: _norm(c) for c in cols}
    for field, names in ALIASES.items():
        for c, n in normed.items():
            if n in names and field not in out:
                out[field] = c
    return out


def _num(x) -> float:
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace(" ", "")
    s = re.sub(r"[^\d,.\-]", "", s)
    if s.count(",") and s.count("."):  # decide decimal separator by whichever comes last
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif s.count(",") > 1:
        s = s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    elif s.count(","):
        s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
    return float(s)


def parse_upload(content: bytes, filename: str, broker: str = "generic") -> tuple[list[dict], list[str]]:
    """Returns (holdings, warnings)."""
    warnings: list[str] = []
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        df = pd.read_excel(io.BytesIO(content))
    else:
        text = content.decode("utf-8-sig", errors="replace")
        sep = ";" if text.count(";") > text.count(",") else ("\t" if text.count("\t") > text.count(",") else ",")
        df = pd.read_csv(io.StringIO(text), sep=sep)
    df = df.dropna(how="all")
    colmap = _map_columns(list(df.columns))
    missing = [f for f in ("ticker", "qty", "avg_cost") if f not in colmap]
    if missing:
        raise ValueError(
            f"Could not find column(s) for: {', '.join(missing)}. Found headers: {list(df.columns)}. "
            "Rename them to ticker, qty, avg_cost (see README) or add aliases in portfolio.py."
        )
    suffix, lot_mult = BROKER_PRESETS.get(broker.lower(), BROKER_PRESETS["generic"])
    qty_is_lot = _norm(colmap["qty"]) in ("lot", "lots")
    out = []
    for i, r in df.iterrows():
        try:
            raw_t = str(r[colmap["ticker"]]).strip()
            if not raw_t or raw_t.lower() == "nan":
                continue
            t = normalize_ticker(raw_t, default_suffix=suffix)
            qty = _num(r[colmap["qty"]]) * (lot_mult if qty_is_lot else 1)
            cost = _num(r[colmap["avg_cost"]])
            if qty <= 0 or cost <= 0:
                warnings.append(f"Row {i + 2}: skipped {raw_t} (qty or cost <= 0)")
                continue
            out.append({
                "ticker": t, "qty": qty, "avg_cost": cost,
                "currency": str(r[colmap["currency"]]).upper() if "currency" in colmap else None,
                "note": str(r[colmap["note"]]) if "note" in colmap else None,
            })
        except Exception as e:  # noqa: BLE001
            warnings.append(f"Row {i + 2}: {e}")
    if qty_is_lot:
        warnings.append(f"Quantity column is in lots; converted at {lot_mult} shares/lot.")
    return out, warnings


def merge_same_ticker(items: list[dict]) -> list[dict]:
    """Combine duplicate tickers with a quantity-weighted average cost."""
    agg: dict[str, dict] = {}
    for h in items:
        a = agg.get(h["ticker"])
        if not a:
            agg[h["ticker"]] = dict(h)
        else:
            tot = a["qty"] + h["qty"]
            a["avg_cost"] = (a["avg_cost"] * a["qty"] + h["avg_cost"] * h["qty"]) / tot
            a["qty"] = tot
    return list(agg.values())


def replace_all(items: list[dict]) -> None:
    items = merge_same_ticker(items)
    if len(items) > MAX_HOLDINGS:
        raise ValueError(f"Too many holdings ({len(items)}). This site accepts up to {MAX_HOLDINGS}.")
    db.execute("DELETE FROM holdings WHERE sid=?", (db.sid(),))
    for h in items:
        add(h)


def add(h: dict) -> int:
    if len(list_all()) >= MAX_HOLDINGS:
        raise ValueError(f"This site accepts up to {MAX_HOLDINGS} holdings.")
    t = normalize_ticker(h["ticker"])
    return db.execute(
        "INSERT INTO holdings(ticker, qty, avg_cost, currency, note, created, sid) VALUES (?,?,?,?,?,?,?)",
        (t, float(h["qty"]), float(h["avg_cost"]), h.get("currency"), h.get("note"), db.now(), db.sid()),
    )


def list_all() -> list[dict]:
    return db.rows("SELECT * FROM holdings WHERE sid=? ORDER BY ticker", (db.sid(),))


def remove(hid: int) -> None:
    db.execute("DELETE FROM holdings WHERE id=? AND sid=?", (hid, db.sid()))


def sample() -> list[dict]:
    """A diversified demo portfolio (IDX, US, crypto) so the app is explorable before importing real data."""
    return [
        {"ticker": "BBCA.JK", "qty": 8000, "avg_cost": 9200},
        {"ticker": "BBRI.JK", "qty": 15000, "avg_cost": 4600},
        {"ticker": "TLKM.JK", "qty": 20000, "avg_cost": 3400},
        {"ticker": "ANTM.JK", "qty": 10000, "avg_cost": 1650},
        {"ticker": "GOTO.JK", "qty": 400000, "avg_cost": 82},
        {"ticker": "AAPL", "qty": 20, "avg_cost": 175},
        {"ticker": "NVDA", "qty": 15, "avg_cost": 480},
        {"ticker": "MSFT", "qty": 8, "avg_cost": 380},
        {"ticker": "BTC-USD", "qty": 0.05, "avg_cost": 42000},
        {"ticker": "ETH-USD", "qty": 0.6, "avg_cost": 2300},
    ]


__all__ = ["parse_upload", "replace_all", "add", "list_all", "remove", "sample", "CRYPTO_SYMBOLS"]
