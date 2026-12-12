"use client";
import { useState } from "react";
import type { Advice, Decision, Prefs, Status } from "@/lib/api";
import { api } from "@/lib/api";
import { ACTION_HELP, ACTION_TEXT, TIER_LABEL, pct } from "@/lib/format";

/** Two dots on one line: where the holding is now (hollow) and where the advice says it should be (filled). */
function Dumbbell({ now, target }: { now: number; target: number }) {
  const max = Math.max(now, target, 0.05) * 1.5;
  const x = (v: number) => `${(v / max) * 100}%`;
  const lo = Math.min(now, target), hi = Math.max(now, target);
  const same = Math.abs(now - target) < 0.0005;
  const close = Math.abs(now - target) / max < 0.3;
  return (
    <div className="call-weight" aria-label={`Share of portfolio: now ${pct(now, 1)}, target ${pct(target, 1)}`}>
      <p className="hint">Share of your portfolio</p>
      <div className="dumbbell" aria-hidden style={{ height: close && !same ? 74 : 54 }}>
        <div className="track" /><div className="link" style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})` }} />
        <div className="dot" style={{ left: x(now) }} />{!same && <div className="dot t" style={{ left: x(target) }} />}
        <span className="lab" style={{ left: x(now) }}>{same ? `${pct(now, 0)}, no change` : `now ${pct(now, 0)}`}</span>
        {!same && <span className="lab" style={{ left: x(target), top: close ? 52 : 32, fontWeight: 700, color: "var(--ink)" }}>{pct(target, 0)} target</span>}
      </div>
    </div>
  );
}

function Call({ d, adviceId }: { d: Decision; adviceId: number }) {
  const [sent, setSent] = useState(false);
  const [edit, setEdit] = useState("");
  const rate = async (rating: number) => { await api.feedback({ advice_id: adviceId, ticker: d.ticker, rating, edited_action: edit || null }); setSent(true); };
  return (
    <article className="call">
      <div className={`call-act ${d.action}`}>{ACTION_TEXT[d.action]}<small>{ACTION_HELP[d.action]}</small></div>
      <div className="call-body">
        <h3>{d.ticker}<span>{d.name}</span></h3>
        <p className="sum">{d.summary}</p>
        <ul>{d.reasoning.map((r, i) => <li key={i}>{r}</li>)}</ul>
        {d.risks.length > 0 && <p><b>What could go wrong. </b>{d.risks.join("; ")}</p>}
        <p className="hint" style={{ marginTop: 6 }}>Confidence {pct(d.confidence, 0)}. Written by {d.engine === "llm" ? "your local AI" : "the rules engine"}.</p>
        {d.evidence.length > 0 && (
          <details><summary>Sources used ({d.evidence.length})</summary>
            <ol className="src">{d.evidence.map((e) => (
              <li key={e.n}><span className="tier">{TIER_LABEL[e.tier] ?? e.tier}</span>{e.url.startsWith("http") ? <a href={e.url} target="_blank" rel="noreferrer">{e.title}</a> : e.title}
                <span className="hint"> from {e.source}, tone {e.sentiment >= 0 ? "+" : ""}{e.sentiment.toFixed(2)}</span></li>))}</ol></details>)}
        <div className="feedback">
          {sent ? <span className="hint">Saved. This will help train your local model.</span> : <>
            <span className="hint">Teach your AI:</span>
            <button className="btn small" onClick={() => rate(1)} aria-label={`I agree with the advice on ${d.ticker}`}>I agree</button>
            <button className="btn small" onClick={() => rate(-1)} aria-label={`I disagree with the advice on ${d.ticker}`}>I disagree</button>
            <select aria-label="What would you do instead" value={edit} onChange={(e) => setEdit(e.target.value)}>
              <option value="">I would rather…</option>{Object.entries(ACTION_TEXT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></>}
        </div>
      </div>
      <Dumbbell now={d.weight} target={d.target_weight} />
    </article>
  );
}

export function Advisor({ advice, onRun, onRefresh, prefs, setPrefs, status, busy }: {
  advice: Advice | null; onRun: () => void; onRefresh: () => void; prefs: Prefs; setPrefs: (p: Prefs) => void; status: Status | null; busy: string | null;
}) {
  const order = ["SELL", "TRIM", "BUY_MORE", "HOLD"];
  const sorted = advice ? [...advice.decisions].sort((a, b) => order.indexOf(a.action) - order.indexOf(b.action)) : [];
  return (
    <div>
      <p className="sentence" style={{ maxWidth: "34ch" }}>
        I can handle{" "}
        <select aria-label="Risk comfort" value={prefs.risk} onChange={(e) => setPrefs({ ...prefs, risk: e.target.value as Prefs["risk"] })}>
          <option value="low">low</option><option value="medium">medium</option><option value="high">high</option></select>{" "}
        risk, I plan to hold for{" "}
        <select aria-label="Holding period" value={prefs.horizon} onChange={(e) => setPrefs({ ...prefs, horizon: e.target.value as Prefs["horizon"] })}>
          <option value="short">under a year</option><option value="medium">1 to 3 years</option><option value="long">3+ years</option></select>
        , and no single holding should pass{" "}
        <select aria-label="Largest position" value={prefs.max_pos} onChange={(e) => setPrefs({ ...prefs, max_pos: +e.target.value })}>
          {[0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5].map((v) => <option key={v} value={v}>{Math.round(v * 100)}%</option>)}</select>{" "}of my portfolio.
      </p>
      <div className="actions">
        <button className="btn primary" onClick={onRun} disabled={!!busy}>{busy === "advice" ? <span className="spinner" /> : null}Get my recommendations</button>
        <button className="btn" onClick={onRefresh} disabled={!!busy}>{busy === "refresh" ? <span className="spinner" /> : null}Collect news and social</button>
      </div>
      <p className="hint">{status ? (status.public ? "This demo uses a transparent rules engine to write the advice." : status.ollama ? `Your local AI (${status.model}) is ready.` : "Your local AI isn't running, so a transparent rules engine will give the advice. Start Ollama to switch to the AI.") : ""} {status ? `${status.docs} articles and posts in your library.` : ""}</p>

      {busy === "advice" && <p role="status" style={{ marginTop: 24 }}><span className="spinner" /> Reading the evidence. A local model can take about a minute per holding.</p>}
      {advice && <>
        {advice.portfolio_notes.length > 0 && <div className="note-list"><b>Across the whole portfolio</b><ul>{advice.portfolio_notes.map((n, i) => <li key={i}>{n}</li>)}</ul></div>}
        <div className="calls">{sorted.map((d) => <Call key={d.ticker} d={d} adviceId={advice.id} />)}</div>
      </>}
    </div>
  );
}
