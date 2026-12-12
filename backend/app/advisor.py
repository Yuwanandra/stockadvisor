"""The advisor: RAG context + quantitative facts -> local LLM (Ollama) -> structured decisions.

Design rule: the numbers come from code, never from the LLM. The LLM only *interprets* facts we hand it and writes
the reasoning. If the LLM is unreachable, a transparent rule-based engine produces the same JSON shape so the app
(and the PDF) still work, and the output is labelled with the engine that produced it.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from . import db, rag, scrapers
from .config import LLM_TIMEOUT, OLLAMA_MODEL, OLLAMA_URL

log = logging.getLogger(__name__)
ACTIONS = ["BUY_MORE", "HOLD", "TRIM", "SELL"]

SYSTEM_PROMPT = (
    "You are a cautious portfolio analyst. You never promise returns. You ONLY use the facts and evidence given. "
    "Weigh sources by tier: official > media > github (unverified) > social (opinion). "
    "Always mention the main risk against your own call. Answer with a single JSON object and nothing else."
)

USER_TEMPLATE = """INVESTOR PREFERENCES
risk tolerance: {risk}; horizon: {horizon}; max single position: {max_pos:.0%}

HOLDING FACTS (computed by code, trustworthy)
{facts}

PORTFOLIO CONTEXT
{ctx}

RETRIEVED EVIDENCE (numbered)
{evidence}

Return JSON: {{"action": one of {actions}, "confidence": 0-1, "target_weight": number 0-1, "summary": "one sentence",
"reasoning": ["3-5 short bullets that cite facts and evidence numbers like [2]"], "risks": ["1-3 bullets"], "evidence_used": [numbers]}}"""


def facts_text(r: dict) -> str:
    def p(x):
        return "n/a" if x is None else f"{x:+.1%}"

    vol = "n/a" if r["vol"] is None else f"{r['vol']:.0%}"
    sigs = "; ".join(r["signals"]) or "neutral"
    return (f"{r['ticker']} ({r['name']}; {r['asset_class']}, {r['region']}, {r['sector']}) weight {r['weight']:.1%}; "
            f"P&L {p(r['pnl_pct'])} vs your cost; volatility {vol} ({r['risk_bucket']}); "
            f"vs 200d avg {p(r['vs_ma200'])}; 3m momentum {p(r['mom_3m'])}; RSI {r['rsi']}; "
            f"money-flow CMF20 {r['cmf20']}, MFI14 {r['mfi14']}; technical score {r['signal_score']} ({sigs})")


def ctx_text(snap: dict) -> str:
    m = snap["metrics"]
    return (f"{snap['summary']['n_holdings']} holdings; health score {m['health_score']}/100; effective number of holdings {m['effective_n']}; "
            f"top-3 weight {m['top3']:.0%}; Sharpe {m['sharpe']}; max drawdown {m['max_drawdown']:.0%}; beta {m['beta']}; "
            f"benchmark {snap['meta']['benchmark']['name']}")


# ------------------------------------------------------------------ rule-based fallback
def rule_decision(r: dict, prefs: dict, ev: list[dict]) -> dict:
    score = r["signal_score"]
    max_pos = prefs["max_pos"]
    news = [d["sentiment"] for d in ev if d.get("sentiment") is not None]
    avg_news = sum(news) / len(news) if news else 0.0
    score += 1 if avg_news > 0.25 else (-1 if avg_news < -0.25 else 0)
    reasons = list(r["signals"]) or ["no strong technical signal"]
    risks = []
    over = r["weight"] > max_pos
    if over:
        reasons.append(f"position is {r['weight']:.0%} of portfolio, above your {max_pos:.0%} cap")
    risk_cap = {"low": "medium", "medium": "high", "high": "high"}[prefs["risk"]]
    too_risky = ["low", "medium", "high"].index(r["risk_bucket"]) > ["low", "medium", "high"].index(risk_cap)
    if too_risky:
        risks.append(f"volatility is {r['vol']:.0%}, higher than a {prefs['risk']}-risk profile usually tolerates")
    if over: action = "TRIM"  # a position above the investor's own cap is always trimmed back toward it
    elif score >= 2.5 and not over and not too_risky: action = "BUY_MORE"
    elif score <= -2.5: action = "SELL" if r["pnl_pct"] is not None else "TRIM"
    elif score <= -1 or too_risky and score < 1: action = "TRIM"
    else: action = "HOLD"
    if avg_news:
        reasons.append(f"average news/social sentiment {avg_news:+.2f} over {len(news)} retrieved items")
    risks.append("signals describe current conditions; they do not predict future prices")
    target = {"BUY_MORE": min(r["weight"] * 1.25, max_pos), "HOLD": r["weight"], "TRIM": min(r["weight"] * 0.7, max_pos) if not over else max_pos,
              "SELL": 0.0}[action]
    return {"action": action, "confidence": round(min(0.5 + abs(score) / 10, 0.8), 2), "target_weight": round(target, 3),
            "summary": f"Technical score {score:+.1f} out of 5; news and social tone {avg_news:+.2f}.",
            "reasoning": reasons[:5], "risks": risks[:3], "evidence_used": []}


# ------------------------------------------------------------------ LLM call
def ollama_available() -> bool:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=2)
        return r.status_code == 200 and any(OLLAMA_MODEL.split(":")[0] in m["name"] for m in r.json().get("models", []))
    except Exception:  # noqa: BLE001
        return False


def _parse_json(txt: str) -> dict:
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ValueError("no JSON in model output")
    return json.loads(m.group(0))


def llm_decision(prompt: str) -> dict:
    r = httpx.post(f"{OLLAMA_URL}/api/chat", timeout=LLM_TIMEOUT, json={
        "model": OLLAMA_MODEL, "stream": False, "format": "json",
        "options": {"temperature": 0.2, "num_ctx": 4096},
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]})
    r.raise_for_status()
    return _parse_json(r.json()["message"]["content"])


def _sanitize(d: dict, r: dict, prefs: dict) -> dict:
    a = str(d.get("action", "HOLD")).upper().replace(" ", "_")
    if a not in ACTIONS:
        a = "HOLD"
    tw = d.get("target_weight")
    tw = r["weight"] if not isinstance(tw, (int, float)) else max(0.0, min(float(tw), prefs["max_pos"]))
    conf = d.get("confidence", 0.5)
    conf = max(0.0, min(float(conf), 1.0)) if isinstance(conf, (int, float)) else 0.5
    lst = lambda k: [str(x) for x in (d.get(k) or [])][:6]  # noqa: E731
    return {"action": a, "confidence": round(conf, 2), "target_weight": round(tw, 3), "summary": str(d.get("summary", ""))[:300],
            "reasoning": lst("reasoning"), "risks": lst("risks"),
            "evidence_used": [int(x) for x in (d.get("evidence_used") or []) if str(x).isdigit()]}


def advise(snap: dict, prefs: dict, use_llm: bool = True, refresh_sources: bool = False) -> dict:
    holdings = snap["holdings"]
    watch = {h["ticker"]: h["name"] for h in holdings}
    scraped = scrapers.refresh(watch) if refresh_sources else {}
    if refresh_sources and sum(scraped.values()) == 0 and not db.rows("SELECT id FROM docs LIMIT 1"):
        scrapers.demo_documents(list(watch)[:10])  # offline: seed labelled samples so RAG is demonstrable
    rag.index_new()
    llm_ok = use_llm and ollama_available()
    engine = f"llm:{OLLAMA_MODEL}+rag:{rag.backend_name()}" if llm_ok else f"rules+rag:{rag.backend_name()}"
    decisions, ctx = [], ctx_text(snap)
    for r in holdings:
        ev_text, ev_docs = rag.evidence_block(r["ticker"], r["name"])
        dec, used_llm = None, False
        if llm_ok:
            try:
                prompt = USER_TEMPLATE.format(risk=prefs["risk"], horizon=prefs["horizon"], max_pos=prefs["max_pos"],
                                              facts=facts_text(r), ctx=ctx, evidence=ev_text, actions="/".join(ACTIONS))
                dec, used_llm = _sanitize(llm_decision(prompt), r, prefs), True
            except Exception as e:  # noqa: BLE001
                log.warning("LLM failed for %s (%s); using rules", r["ticker"], e)
        if dec is None:
            dec = rule_decision(r, prefs, ev_docs)
        decisions.append({
            "ticker": r["ticker"], "name": r["name"], "weight": r["weight"], "pnl_pct": r["pnl_pct"], **dec,
            "engine": "llm" if used_llm else "rules",
            "evidence": [{"n": i + 1, "title": d["title"], "source": d["source"], "tier": d["tier"], "url": d["url"],
                          "sentiment": d["sentiment"]} for i, d in enumerate(ev_docs)],
            "sentiment": scrapers.sentiment_summary(r["ticker"]),
        })
    payload = {"engine": engine, "prefs": prefs, "decisions": decisions, "scraped": scraped,
               "portfolio_notes": portfolio_notes(snap, prefs),
               "disclaimer": "Educational analysis from a personal research tool. Not financial advice. Verify before acting."}
    payload["id"] = db.save_advice(engine, prefs, payload)
    return payload


def portfolio_notes(snap: dict, prefs: dict) -> list[str]:
    m, notes = snap["metrics"], []
    if m["top1"] and m["top1"] > prefs["max_pos"]:
        notes.append(f"Your largest position is {m['top1']:.0%} of the portfolio, above your {prefs['max_pos']:.0%} cap.")
    if m["effective_n"] and m["effective_n"] < 4:
        notes.append(f"You behave like you own only {m['effective_n']:.1f} equally-sized assets. More diversification would cut risk.")
    for p in snap["correlation"]["top_pairs"][:1]:
        if p["corr"] > 0.7:
            notes.append(f"{p['a']} and {p['b']} move together (correlation {p['corr']}); owning both adds less diversification than it seems.")
    if m["max_drawdown"] and m["max_drawdown"] < -0.30:
        notes.append(f"This mix would have fallen {abs(m['max_drawdown']):.0%} from peak to trough in the chosen period.")
    fx = next((a for a in snap["allocation"]["currency"] if a["name"] != snap["meta"]["base_ccy"]), None)
    if fx and fx["weight"] > 0.4:
        notes.append(f"{fx['weight']:.0%} of your portfolio is in {fx['name']}; currency moves will affect your {snap['meta']['base_ccy']} result.")
    return notes
