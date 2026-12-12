"""Portfolio analytics: everything the charts, the advisor and the PDF are built from."""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from . import market
from .config import BASE_CCY, BENCHMARKS, PERIODS_DAYS, RISK_FREE

TRADING_DAYS = 252


def _f(x, nd: int = 4):
    try:
        if x is None:
            return None
        x = float(x)
        return None if (math.isnan(x) or math.isinf(x)) else round(x, nd)
    except Exception:  # noqa: BLE001
        return None


def risk_bucket(vol: float | None) -> str:
    if vol is None:
        return "unknown"
    return "low" if vol < 0.20 else ("medium" if vol < 0.40 else "high")


# ------------------------------------------------------------------ indicators
def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def money_flow(df: pd.DataFrame, n: int = 14):
    """Money Flow Index, Chaikin Money Flow and signed raw money flow (price * volume, sign = direction)."""
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    rmf = tp * df["Volume"]
    pos = rmf.where(tp > tp.shift(1), 0.0)
    neg = rmf.where(tp < tp.shift(1), 0.0)
    mfi = 100 - 100 / (1 + pos.rolling(n).sum() / neg.rolling(n).sum().replace(0, np.nan))
    rng = (df["High"] - df["Low"]).replace(0, np.nan)
    mfm = ((df["Close"] - df["Low"]) - (df["High"] - df["Close"])) / rng
    vol20 = df["Volume"].rolling(20).sum().replace(0, np.nan)
    cmf = (mfm.fillna(0) * df["Volume"]).rolling(20).sum() / vol20
    signed = np.sign(tp.diff()).fillna(0) * rmf
    return mfi, cmf, signed, rmf


# ------------------------------------------------------------------ core
def load_universe(tickers: list[str], base: str = BASE_CCY):
    """OHLCV in local currency, FX series to base, and source labels for each ticker."""
    ohlcv, fx, src = {}, {}, {}
    metas = {t: market.get_meta(t) for t in tickers}
    for t in tickers:
        ohlcv[t], src[t] = market.fetch_ohlcv(t)
        ccy = metas[t]["currency"]
        if ccy not in fx:
            fx[ccy] = market.fetch_fx(ccy, base)
    return ohlcv, fx, src, metas


def _to_base(series: pd.Series, fx_pair) -> pd.Series:
    fx_series, _ = fx_pair
    if fx_series is None:
        return series
    return series * fx_series.reindex(series.index, method="ffill").bfill()


def snapshot(holdings: list[dict], filters: dict | None = None, period: str = "1y",
             benchmark: str | None = None, base: str = BASE_CCY, rf: float = RISK_FREE) -> dict:
    filters = filters or {}
    if not holdings:
        return {"empty": True, "options": {}}
    tickers = [h["ticker"] for h in holdings]
    benchmark_ticker = None
    ohlcv, fx, src, metas = load_universe(tickers, base)
    days = PERIODS_DAYS.get(period, 252)

    # ---- per-asset frames in base currency (weekday index, so crypto weekends fold into Monday)
    closes_full = {}
    for t in tickers:
        c = _to_base(ohlcv[t]["Close"], fx[metas[t]["currency"]])
        closes_full[t] = c[c.index.dayofweek < 5]
    closes = pd.DataFrame(closes_full).sort_index().ffill()
    rets_all = closes.pct_change()

    rows = []
    for h in holdings:
        t = h["ticker"]
        m = metas[t]
        local = ohlcv[t]
        last_local = float(local["Close"].iloc[-1])
        fx_series, _ = fx[m["currency"]]
        fx_last = 1.0 if fx_series is None else float(fx_series.iloc[-1])
        r = rets_all[t].dropna().tail(days)
        vol = float(r.std() * math.sqrt(TRADING_DAYS)) if len(r) > 20 else None
        cl = local["Close"]
        mfi, cmf, signed, rmf = money_flow(local)
        ma50, ma200 = cl.rolling(50).mean().iloc[-1], cl.rolling(200).mean().iloc[-1]
        hi52, lo52 = cl.tail(252).max(), cl.tail(252).min()
        value = h["qty"] * last_local * fx_last
        cost = h["qty"] * h["avg_cost"] * fx_last
        turnover20 = float(rmf.tail(20).mean()) * fx_last if len(rmf) else None
        rows.append({
            "ticker": t, "name": m["name"], "asset_class": m["asset_class"], "region": m["region"],
            "currency": m["currency"], "sector": m["sector"], "qty": h["qty"], "avg_cost": h["avg_cost"],
            "last_price": _f(last_local, 4), "value": value, "cost": cost, "pnl": value - cost,
            "pnl_pct": _f(last_local / h["avg_cost"] - 1),
            "vol": _f(vol), "risk_bucket": risk_bucket(vol),
            "rsi": _f(rsi(cl).iloc[-1], 1),
            "vs_ma50": _f(last_local / ma50 - 1) if not np.isnan(ma50) else None,
            "vs_ma200": _f(last_local / ma200 - 1) if not np.isnan(ma200) else None,
            "mom_3m": _f(cl.iloc[-1] / cl.iloc[-64] - 1) if len(cl) > 64 else None,
            "pos_52w": _f((last_local - lo52) / (hi52 - lo52)) if hi52 > lo52 else None,
            "mfi14": _f(mfi.iloc[-1], 1), "cmf20": _f(cmf.iloc[-1]),
            "net_flow_20d": _f(signed.tail(20).sum() * fx_last, 0),
            "turnover_20d": _f(turnover20, 0),
            "source": src[t],
        })

    # ---- options for filters come from the *unfiltered* set
    options = {
        "regions": sorted({r["region"] for r in rows}),
        "currencies": sorted({r["currency"] for r in rows}),
        "asset_classes": sorted({r["asset_class"] for r in rows}),
        "sectors": sorted({r["sector"] for r in rows}),
        "risk_buckets": ["low", "medium", "high"],
    }
    n_total = len(rows)

    def keep(r):
        for key, field in (("regions", "region"), ("currencies", "currency"), ("asset_classes", "asset_class"),
                           ("sectors", "sector"), ("risk_buckets", "risk_bucket")):
            sel = filters.get(key)
            if sel and r[field] not in sel:
                return False
        if filters.get("min_weight") is not None:
            tv = sum(x["value"] for x in rows) or 1
            if r["value"] / tv < filters["min_weight"]:
                return False
        return True

    rows = [r for r in rows if keep(r)]
    if not rows:
        return {"empty": True, "filtered_out": True, "options": options, "n_total": n_total}

    total = sum(r["value"] for r in rows)
    for r in rows:
        r["weight"] = r["value"] / total
        r["signal_score"], r["signals"] = signal_score(r)
    rows.sort(key=lambda r: -r["value"])
    tk = [r["ticker"] for r in rows]
    w = pd.Series({r["ticker"]: r["weight"] for r in rows})

    # ---- portfolio return series ("if you had held today's mix throughout")
    rets = rets_all[tk].tail(days)
    mask = rets.notna()
    den = (mask * w).sum(axis=1).replace(0, np.nan)
    port = ((rets.fillna(0) * w).sum(axis=1) / den).dropna()

    # ---- benchmark
    if benchmark is None:
        id_w = sum(r["weight"] for r in rows if r["region"] == "ID")
        us_w = sum(r["weight"] for r in rows if r["region"] == "US")
        crypto_w = sum(r["weight"] for r in rows if r["asset_class"] == "Crypto")
        key = "ID" if id_w >= 0.5 else ("CRYPTO" if crypto_w >= 0.5 else ("US" if us_w >= 0.4 else "GLOBAL"))
        benchmark_ticker, benchmark_name = BENCHMARKS[key]
    else:
        benchmark_ticker, benchmark_name = benchmark, benchmark
    bdf, bsrc = market.fetch_ohlcv(benchmark_ticker)
    bclose = bdf["Close"]
    bclose = bclose[bclose.index.dayofweek < 5]
    bret = bclose.pct_change().reindex(port.index).dropna()
    aligned = pd.concat([port, bret], axis=1, join="inner").dropna()
    aligned.columns = ["p", "b"]

    cum_p = (1 + port).cumprod()
    cum_b = (1 + aligned["b"]).cumprod().reindex(cum_p.index, method="ffill")
    dd = cum_p / cum_p.cummax() - 1
    roll_vol = port.rolling(30).std() * math.sqrt(TRADING_DAYS)

    # ---- metrics
    ann_ret = float(cum_p.iloc[-1] ** (TRADING_DAYS / max(len(port), 1)) - 1)
    ann_vol = float(port.std() * math.sqrt(TRADING_DAYS))
    downside = port[port < 0].std() * math.sqrt(TRADING_DAYS)
    beta = float(aligned.cov().iloc[0, 1] / aligned["b"].var()) if len(aligned) > 20 and aligned["b"].var() > 0 else None
    corr_b = float(aligned.corr().iloc[0, 1]) if len(aligned) > 20 else None
    var95 = float(-np.percentile(port, 5))
    cvar95 = float(-port[port <= np.percentile(port, 5)].mean())
    hhi = float((w ** 2).sum())
    cov = rets.fillna(0).cov() * TRADING_DAYS
    pvar = float(w.values @ cov.values @ w.values)
    wvol = float((w * np.sqrt(np.diag(cov.values))).sum())
    div_ratio = wvol / math.sqrt(pvar) if pvar > 0 else None
    mrc = cov.values @ w.values
    rc = w.values * mrc / pvar if pvar > 0 else np.zeros(len(w))
    metrics = {
        "ann_return": _f(ann_ret), "ann_vol": _f(ann_vol),
        "sharpe": _f((ann_ret - rf) / ann_vol) if ann_vol else None,
        "sortino": _f((ann_ret - rf) / downside) if downside else None,
        "max_drawdown": _f(dd.min()), "beta": _f(beta), "corr_benchmark": _f(corr_b),
        "var95_1d": _f(var95), "cvar95_1d": _f(cvar95),
        "hhi": _f(hhi), "effective_n": _f(1 / hhi, 2), "top1": _f(w.max()), "top3": _f(w.nlargest(3).sum()),
        "diversification_ratio": _f(div_ratio, 2),
        "benchmark_return": _f(cum_b.iloc[-1] - 1) if len(cum_b) else None,
        "period_return": _f(cum_p.iloc[-1] - 1), "rf": rf,
    }
    metrics["health_score"] = health_score(metrics, rows)

    summary = {
        "total_value": _f(total, 0), "total_cost": _f(sum(r["cost"] for r in rows), 0),
        "pnl": _f(sum(r["pnl"] for r in rows), 0),
        "pnl_pct": _f(sum(r["pnl"] for r in rows) / sum(r["cost"] for r in rows)) if sum(r["cost"] for r in rows) else None,
        "n_holdings": len(rows), "n_total": n_total, "base_ccy": base,
    }

    # ---- allocation views
    def alloc(field):
        agg: dict[str, float] = {}
        for r in rows:
            agg[r[field]] = agg.get(r[field], 0) + r["value"]
        return sorted(({"name": k, "value": _f(v, 0), "weight": _f(v / total)} for k, v in agg.items()),
                      key=lambda x: -x["value"])

    allocation = {k: alloc(f) for k, f in (("asset_class", "asset_class"), ("region", "region"),
                                           ("currency", "currency"), ("sector", "sector"), ("risk", "risk_bucket"))}

    # ---- correlation
    corr = rets.corr().fillna(0)
    pairs = []
    for i in range(len(tk)):
        for j in range(i + 1, len(tk)):
            pairs.append((tk[i], tk[j], float(corr.iloc[i, j])))
    pairs.sort(key=lambda x: -x[2])

    # ---- monthly returns
    g = port.groupby([port.index.year, port.index.month]).apply(lambda x: (1 + x).prod() - 1)
    monthly = [{"year": int(y), "month": int(m), "ret": _f(v)} for (y, m), v in g.items()]

    # ---- risk contribution
    risk_contrib = [{"ticker": t, "weight": _f(w[t]), "risk_share": _f(rc[i])} for i, t in enumerate(tk)]

    # ---- Monte-Carlo frontier over the held assets (long-only)
    frontier = monte_carlo_frontier(rets, w, rf)

    # ---- money flow
    pf_cmf = {}
    cmf_df = pd.DataFrame({t: money_flow(ohlcv[t])[1] for t in tk})
    cmf_df = cmf_df[cmf_df.index.dayofweek < 5].ffill().tail(days)
    wcmf = (cmf_df.fillna(0) * w).sum(axis=1) / (cmf_df.notna() * w).sum(axis=1).replace(0, np.nan)
    pf_cmf = {"dates": [d.strftime("%Y-%m-%d") for d in wcmf.index], "values": [_f(v) for v in wcmf.values]}
    money = {
        "per_holding": [{"ticker": r["ticker"], "cmf20": r["cmf20"], "mfi14": r["mfi14"], "net_flow_20d": r["net_flow_20d"],
                         "turnover_20d": r["turnover_20d"], "weight": _f(r["weight"])} for r in rows],
        "portfolio_cmf": pf_cmf,
    }

    # ---- normalised price paths (small multiples)
    norm = (closes[tk].tail(days) / closes[tk].tail(days).bfill().iloc[0] * 100)
    price_paths = {t: [_f(v, 2) for v in norm[t].values] for t in tk}
    dates = [d.strftime("%Y-%m-%d") for d in norm.index]

    series = {
        "dates": [d.strftime("%Y-%m-%d") for d in cum_p.index],
        "portfolio": [_f(v * 100, 2) for v in cum_p.values],
        "benchmark": [_f(v * 100, 2) for v in cum_b.values],
        "drawdown": [_f(v) for v in dd.values],
        "rolling_vol": [_f(v) for v in roll_vol.values],
    }

    return {
        "empty": False,
        "meta": {
            "as_of": date.today().isoformat(), "base_ccy": base, "period": period,
            "benchmark": {"ticker": benchmark_ticker, "name": benchmark_name},
            "sources": src, "demo": any(v == "demo" for v in src.values()) or bsrc == "demo",
            "filters": filters, "price_dates": dates,
        },
        "summary": summary, "holdings": _clean_rows(rows), "options": options, "allocation": allocation,
        "metrics": metrics, "series": series,
        "correlation": {"labels": tk, "matrix": [[_f(v, 2) for v in row] for row in corr.values],
                        "top_pairs": [{"a": a, "b": b, "corr": _f(c, 2)} for a, b, c in pairs[:3]],
                        "lowest_pairs": [{"a": a, "b": b, "corr": _f(c, 2)} for a, b, c in pairs[-3:]]},
        "monthly": monthly, "risk_contrib": risk_contrib, "frontier": frontier, "money_flow": money,
        "stress": stress_tests(rows, metrics, base), "price_paths": price_paths,
    }


def _clean_rows(rows):
    out = []
    for r in rows:
        r = dict(r)
        for k in ("value", "cost", "pnl"):
            r[k] = _f(r[k], 0)
        r["weight"] = _f(r["weight"])
        out.append(r)
    return out


def signal_score(r: dict) -> tuple[float, list[str]]:
    """A transparent -5..+5 technical/flow score. Not a prediction; it summarises *current* conditions."""
    s, why = 0.0, []
    if r.get("vs_ma200") is not None:
        if r["vs_ma200"] > 0: s += 1; why.append("price above 200-day average (uptrend)")
        else: s -= 1; why.append("price below 200-day average (downtrend)")
    if r.get("vs_ma50") is not None:
        s += 0.5 if r["vs_ma50"] > 0 else -0.5
    if r.get("mom_3m") is not None:
        if r["mom_3m"] > 0.10: s += 1; why.append("strong 3-month momentum")
        elif r["mom_3m"] < -0.10: s -= 1; why.append("weak 3-month momentum")
    if r.get("rsi") is not None:
        if r["rsi"] > 75: s -= 1; why.append("overbought (RSI above 75)")
        elif r["rsi"] < 30: s += 0.5; why.append("oversold (RSI below 30)")
    if r.get("cmf20") is not None:
        if r["cmf20"] > 0.10: s += 1; why.append("money flowing in (accumulation)")
        elif r["cmf20"] < -0.10: s -= 1; why.append("money flowing out (distribution)")
    return round(s, 1), why


def health_score(m: dict, rows: list[dict]) -> int:
    """0-100 portfolio health: diversification, risk-adjusted return, drawdown, concentration."""
    score = 50.0
    score += 15 * min(max((m["effective_n"] or 1) - 1, 0) / 7, 1) - 7
    score += 12 * min(max((m["sharpe"] or 0) + 0.5, 0) / 2, 1) - 4
    score -= 18 * min(abs(m["max_drawdown"] or 0) / 0.5, 1)
    score -= 15 * max((m["top1"] or 0) - 0.25, 0) / 0.5
    score += 8 * min((m["diversification_ratio"] or 1) - 1, 0.6) / 0.6
    return int(max(0, min(100, round(score + 10))))


def monte_carlo_frontier(rets: pd.DataFrame, w: pd.Series, rf: float, n: int = 1500, seed: int = 1) -> dict:
    r = rets.fillna(0)
    mu = r.mean().values * TRADING_DAYS
    cov = r.cov().values * TRADING_DAYS
    rng = np.random.default_rng(seed)
    k = len(mu)
    W = rng.dirichlet(np.ones(k), size=n)
    pr = W @ mu
    pv = np.sqrt(np.einsum("ij,jk,ik->i", W, cov, W))
    sh = (pr - rf) / np.where(pv > 0, pv, np.nan)
    cur_r, cur_v = float(w.values @ mu), float(math.sqrt(w.values @ cov @ w.values))
    i_min, i_max = int(np.nanargmin(pv)), int(np.nanargmax(sh))
    top = lambda i: {t: _f(W[i][j]) for j, t in enumerate(rets.columns) if W[i][j] > 0.02}  # noqa: E731
    step = max(n // 400, 1)
    return {
        "points": [{"vol": _f(pv[i]), "ret": _f(pr[i]), "sharpe": _f(sh[i], 2)} for i in range(0, n, step)],
        "current": {"vol": _f(cur_v), "ret": _f(cur_r), "sharpe": _f((cur_r - rf) / cur_v) if cur_v else None},
        "min_vol": {"vol": _f(pv[i_min]), "ret": _f(pr[i_min]), "weights": top(i_min)},
        "max_sharpe": {"vol": _f(pv[i_max]), "ret": _f(pr[i_max]), "sharpe": _f(sh[i_max], 2), "weights": top(i_max)},
    }


def stress_tests(rows: list[dict], m: dict, base: str) -> list[dict]:
    total = sum(r["value"] for r in rows)
    beta = m.get("beta") or 1.0
    non_base = sum(r["value"] for r in rows if r["currency"] != base)
    crypto = sum(r["value"] for r in rows if r["asset_class"] == "Crypto")
    high = sum(r["value"] for r in rows if r["risk_bucket"] == "high")
    scen = [
        ("Stock market falls 20%", -0.20 * beta * (total - crypto) / total - 0.20 * 1.5 * crypto / total,
         "Uses your portfolio's beta; crypto assumed to fall 1.5x as much."),
        (f"{base} strengthens 10% against foreign currencies", -0.10 * non_base / total,
         "Foreign holdings are worth less when converted back into your base currency."),
        (f"{base} weakens 10% against foreign currencies", 0.10 * non_base / total,
         "Foreign holdings are worth more when converted back into your base currency."),
        ("Crypto crashes 50%", -0.50 * crypto / total, "Only the crypto part of your portfolio is hit."),
        ("Your highest-risk holdings fall 30%", -0.30 * high / total, "Holdings in the 'high' volatility bucket."),
    ]
    return [{"name": n, "impact_pct": _f(i), "impact_value": _f(i * total, 0), "note": note} for n, i, note in scen]
