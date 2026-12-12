"""Plain-language explanations for every chart. Shared by the web UI (via /api/explanations) and the PDF.

Each entry: title, what (what you are looking at), how (how to read it), why (why it matters for decisions).
`dynamic(snap)` adds a sentence about *your* data so it never reads like a textbook.
"""
from __future__ import annotations

EXPLAIN = {
    "growth": {
        "title": "Growth of 100 invested",
        "what": "Imagine you had put 100 into today's mix of holdings at the start of the period. The line shows what it would have become, next to a benchmark index.",
        "how": "Above the benchmark line means your mix beat the market. A line that wobbles a lot means a bumpier ride.",
        "why": "It separates 'my stocks went up' from 'the whole market went up'.",
    },
    "drawdown": {
        "title": "Drawdown (how far below the peak)",
        "what": "At each date, how far the portfolio sat below its own highest point so far.",
        "how": "0% means a new high. The deepest dip is the worst fall you would have lived through.",
        "why": "Ask whether you could have held through the deepest dip without selling in a panic. If not, the risk is too high for you.",
    },
    "allocation": {
        "title": "Where your money sits",
        "what": "Your portfolio split by asset type, country, currency, sector, or risk level. Switch the lens with the tabs.",
        "how": "Bigger slices hold more of your money. Look for one slice that dominates.",
        "why": "Concentration is the most common hidden risk. If one sector or currency drives most of your money, a single event can hurt a lot.",
    },
    "treemap": {
        "title": "Holdings map",
        "what": "Each rectangle is a holding. Size is how much money is in it; colour is your profit or loss on it.",
        "how": "Big green boxes are big winners. Big red boxes are big problems.",
        "why": "It shows at a glance whether your results depend on one or two positions.",
    },
    "correlation": {
        "title": "Do my holdings move together?",
        "what": "A grid comparing every pair of holdings. Warm colours mean they tend to rise and fall together, cool colours mean they move independently or oppositely.",
        "how": "Near +1 means almost the same bet twice. Near 0 means unrelated. Negative means they offset each other.",
        "why": "Real diversification comes from holdings that do not move together, not from owning many tickers.",
    },
    "riskcontrib": {
        "title": "Share of money vs share of risk",
        "what": "For each holding, the share of your money (light bar) next to the share of your portfolio's total risk it creates (dark bar).",
        "how": "When the risk bar is much longer than the money bar, that holding is a risk hog.",
        "why": "A 10% position can cause 30% of your risk. Trimming it fixes more than trimming a calm holding.",
    },
    "frontier": {
        "title": "Risk and return: what other mixes could look like",
        "what": "Each dot is a random mix of the same holdings. Left means less risk, higher means more return. Your actual mix is marked.",
        "how": "If many dots sit above and left of your mix, the same assets could have been weighted better in the past.",
        "why": "It shows whether rebalancing might help without buying anything new. It is based on history, not a forecast.",
    },
    "monthly": {
        "title": "Month-by-month returns",
        "what": "Each cell is one month. Green is a gain, red is a loss. Darker means bigger.",
        "how": "Read across for a year, down for the same month in different years.",
        "why": "It shows how consistent returns are. A few huge months with many red ones means a streaky portfolio.",
    },
    "stress": {
        "title": "What if... (stress tests)",
        "what": "Simple what-if scenarios, such as a 20% market fall, applied to your current holdings.",
        "how": "Each bar is the estimated gain or loss if that scenario happened.",
        "why": "It answers 'what is the worst realistic week for me?' before it happens. These are rough estimates, not predictions.",
    },
    "flow_bars": {
        "title": "Money flow by holding",
        "what": "Chaikin Money Flow over 20 days. It checks whether each day closed near its high on heavy volume (buyers in control) or near its low (sellers in control).",
        "how": "Above zero means buying pressure, accumulation. Below zero means selling pressure, distribution. Beyond +-0.1 is meaningful.",
        "why": "Price shows what happened. Money flow hints at who is pushing it: steady buying under a rising price is healthier.",
    },
    "flow_trend": {
        "title": "Portfolio money flow over time",
        "what": "Your holdings' Chaikin Money Flow, weighted by how much you own of each.",
        "how": "Rising above zero means more of your money is in assets that are being bought. A slide below zero is an early warning.",
        "why": "A fading flow while the price still climbs can be a sign the move is running out of fuel.",
    },
    "flow_net": {
        "title": "Money in and money out",
        "what": "For each holding, the estimated amount of money that flowed in (bars to the right) or out (bars to the left) over the last 20 trading days, in your base currency. Each day counts as inflow if the price rose and outflow if it fell, weighted by what was traded.",
        "how": "Long bars to the right mean buyers have been committing money. Long bars to the left mean sellers have been taking it out.",
        "why": "Price tells you what happened. Money flow hints at how much conviction is behind it. This is an estimate from daily prices and volume, not a record of real orders.",
    },
    "flow_scatter": {
        "title": "Money flow vs momentum",
        "what": "Each dot is a holding. Across is the 14-day Money Flow Index (0-100). Up is the 3-month price change.",
        "how": "Top right: rising on strong buying. Bottom left: falling with selling. Top left: price up but buying weak, so be careful.",
        "why": "It helps you spot holdings where price and money disagree.",
    },
    "sentiment": {
        "title": "What the news and social media are saying",
        "what": "Average tone of the articles and posts collected for each holding, split by source type. Above zero is positive, below zero is negative.",
        "how": "Trust official and media more than social. GitHub data is unverified. If sources disagree, treat the signal as weak.",
        "why": "Crowd mood can move prices short term, and negative news can warn of risk that charts have not shown yet.",
    },
    "signals": {
        "title": "Technical scorecard",
        "what": "A transparent score from -5 to +5 combining trend (vs 200-day average), momentum, overbought/oversold (RSI) and money flow.",
        "how": "Above +2 is healthy, below -2 is weak. The text beside each score lists the reasons.",
        "why": "It is one input to the advisor. It describes current conditions, it does not predict the future.",
    },
}


def _m(v: float, ccy: str) -> str:
    a = abs(v)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            return f"{ccy} {v / div:.2f}{suf}"
    return f"{ccy} {v:.0f}"


def dynamic(snap: dict) -> dict:
    """One plain-English conclusion per chart, computed from the user's data. Used as the chart headline in the app and PDF."""
    if snap.get("empty"):
        return {}
    m, rows, ccy = snap["metrics"], snap["holdings"], snap["meta"]["base_ccy"]
    out = {}
    pr, br = m.get("period_return"), m.get("benchmark_return")
    if pr is not None and br is not None:
        diff = pr - br
        out["growth"] = (f"Your mix {'beat' if diff >= 0 else 'trailed'} {snap['meta']['benchmark']['name']} by {abs(diff):.1%}: "
                         f"{pr:+.1%} against {br:+.1%}.")
    if m.get("max_drawdown") is not None:
        loss = abs(m["max_drawdown"]) * snap["summary"]["total_value"]
        out["drawdown"] = f"Your worst fall was {abs(m['max_drawdown']):.0%}. At today's value that is a paper loss of about {_m(loss, ccy)}."
    top = rows[0]
    out["allocation"] = f"{top['ticker']} alone is {top['weight']:.0%} of your portfolio, and your top three holdings are {m['top3']:.0%}."
    ok = [r for r in rows if r["pnl_pct"] is not None]
    if ok:
        best, worst = max(ok, key=lambda r: r["pnl_pct"]), min(ok, key=lambda r: r["pnl_pct"])
        out["treemap"] = f"{best['ticker']} is your best performer ({best['pnl_pct']:+.0%}) and {worst['ticker']} your weakest ({worst['pnl_pct']:+.0%})."
    c = snap["correlation"]
    if c["top_pairs"]:
        p = c["top_pairs"][0]
        out["correlation"] = f"{p['a']} and {p['b']} move most alike (correlation {p['corr']})."
        if c["lowest_pairs"]:
            q = c["lowest_pairs"][0]
            out["correlation"] += f" {q['a']} and {q['b']} are the most independent ({q['corr']})."
    rc = max(snap["risk_contrib"], key=lambda x: (x["risk_share"] or 0) - (x["weight"] or 0))
    out["riskcontrib"] = f"{rc['ticker']} is {rc['weight']:.0%} of your money but {(rc['risk_share'] or 0):.0%} of your risk."
    f = snap["frontier"]
    if f["current"]["sharpe"] is not None and f["max_sharpe"]["sharpe"] is not None:
        out["frontier"] = (f"Your return per unit of risk is {f['current']['sharpe']:.2f}. The best mix of the same holdings scored {f['max_sharpe']['sharpe']:.2f}, "
                           f"and the calmest would have swung {f['min_vol']['vol']:.0%} a year against your {f['current']['vol']:.0%}.")
    worst_s = min(snap["stress"], key=lambda s: s["impact_pct"])
    out["stress"] = f"The worst case here is \u201c{worst_s['name']}\u201d, which would cost you about {abs(worst_s['impact_pct']):.0%} of your portfolio."
    pf = snap["money_flow"]["portfolio_cmf"]["values"]
    last = next((v for v in reversed(pf) if v is not None), None)
    if last is not None:
        mood = "net buying" if last > 0.05 else "net selling" if last < -0.05 else "roughly balanced"
        out["flow_trend"] = f"Across your holdings, money flow is {mood} right now ({last:+.2f})."
    pos = [r["ticker"] for r in rows if (r["cmf20"] or 0) > 0.1]
    neg = [r["ticker"] for r in rows if (r["cmf20"] or 0) < -0.1]
    out["flow_bars"] = f"Buyers are in control of {', '.join(pos) or 'none of your holdings'}; sellers of {', '.join(neg) or 'none'}."
    nets = [r for r in snap["money_flow"]["per_holding"] if r["net_flow_20d"] is not None]
    if nets:
        a, b = max(nets, key=lambda r: r["net_flow_20d"]), min(nets, key=lambda r: r["net_flow_20d"])
        out["flow_net"] = f"{a['ticker']} drew the most money in ({_m(a['net_flow_20d'], ccy)}); {b['ticker']} saw the most go out ({_m(b['net_flow_20d'], ccy)})."
    return out
