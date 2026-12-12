"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Advisor } from "@/components/Advisor";
import * as C from "@/components/Charts";
import { Drawer } from "@/components/Drawer";
import type { Advice, Explain, Filters, Prefs, Snapshot, Status } from "@/lib/api";
import { api, emptyFilters, REPO_URL } from "@/lib/api";
import { money, pct } from "@/lib/format";

const CHAPTERS = [
  ["stand", "Where you stand", "How your portfolio has grown, how far it has fallen, and whether you beat the market."],
  ["own", "What you own", "Where your money sits, by type, country, currency and sector."],
  ["hurt", "What could hurt", "Hidden concentration, holdings that move together, and what a bad year would cost."],
  ["flow", "Where the money is moving", "Who is buying and who is selling your holdings right now."],
  ["said", "What people are saying", "News, social media and open GitHub data, weighted by how far each can be trusted."],
  ["todo", "What to do", "A recommendation for every holding, with reasons and sources you can check."],
] as const;

const ZONES = [["Fragile", "var(--loss)"], ["Needs attention", "var(--warn)"], ["Reasonable", "var(--c7)"], ["Strong", "var(--gain)"]];
const healthWord = (n: number) => (n >= 75 ? "Strong" : n >= 55 ? "Reasonable" : n >= 35 ? "Needs attention" : "Fragile");

function Logo() {
  return (<svg width="30" height="30" viewBox="0 0 30 30" aria-hidden><circle cx="12" cy="15" r="10" fill="var(--accent)" /><circle cx="19" cy="15" r="10" fill="var(--loss)" style={{ mixBlendMode: "var(--blend)" as any }} /></svg>);
}

export default function Home() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [options, setOptions] = useState<Snapshot["options"] | null>(null);
  const [ex, setEx] = useState<Record<string, Explain>>({});
  const [me, setMe] = useState<Record<string, string>>({});
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [period, setPeriod] = useState("1y");
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<Status | null>(null);
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [sent, setSent] = useState<Record<string, Record<string, { n: number; avg: number }>>>({});
  const [prefs, setPrefs] = useState<Prefs>({ risk: "medium", horizon: "long", max_pos: 0.25 });
  const [theme, setTheme] = useState("auto");
  const [down, setDown] = useState(false);
  const [drawer, setDrawer] = useState<"portfolio" | "filters" | null>(null);
  const [current, setCurrent] = useState("stand");
  const [drag, setDrag] = useState(false);

  useEffect(() => { try { setTheme(localStorage.getItem("sa-theme") || "auto"); } catch {} }, []);
  useEffect(() => {
    const el = document.documentElement;
    theme === "auto" ? el.removeAttribute("data-theme") : el.setAttribute("data-theme", theme);
    try { localStorage.setItem("sa-theme", theme); } catch {}
  }, [theme]);

  const body = useMemo(() => ({ filters, period }), [filters, period]);
  const load = useCallback(async () => {
    setErr(null);
    try {
      const [st, e] = await Promise.all([api.status(), api.explanations()]);
      setStatus(st); setEx(e); setDown(false);
      if (!st.holdings) { setSnap(null); setOptions(null); return; }
      const s = await api.snapshot(body);
      setSnap(s); setOptions(s.options);
      api.personal(body).then(setMe).catch(() => {});
      api.sentiment().then(setSent).catch(() => {});
    } catch (e: any) {
      if (/Failed to fetch|NetworkError|Load failed/i.test(e.message)) setDown(true); else setErr(e.message);
    } finally { setLoading(false); }
  }, [body]);
  useEffect(() => { load(); }, [load]);

  // highlight the chapter in view
  useEffect(() => {
    if (!snap) return;
    const obs = new IntersectionObserver((es) => { const v = es.filter((x) => x.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0]; if (v) setCurrent(v.target.id); },
      { rootMargin: "-130px 0px -60% 0px" });
    CHAPTERS.forEach(([id]) => { const n = document.getElementById(id); if (n) obs.observe(n); });
    return () => obs.disconnect();
  }, [snap]);

  const guard = async (name: string, fn: () => Promise<void>) => { setBusy(name); setErr(null); try { await fn(); } catch (e: any) { setErr(e.message); } finally { setBusy(null); } };
  const adviceBody = { ...body, prefs, use_llm: true, refresh_sources: false };
  const runAdvice = () => guard("advice", async () => { setAdvice(await api.advice(adviceBody)); api.sentiment().then(setSent); });
  const refresh = () => guard("refresh", async () => {
    const r = await api.refresh(["rss", "reddit", "github"]);
    if (r.note) { await api.demoEvidence(); setErr("Live news sources could not be reached, so a few labelled DEMO documents were loaded to show how this works."); }
    api.sentiment().then(setSent); setStatus(await api.status());
  });
  const pdf = () => guard("pdf", async () => {
    const blob = await api.pdf(adviceBody); const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = `portfolio-review-${new Date().toISOString().slice(0, 10)}.pdf`; a.click(); URL.revokeObjectURL(url);
  });
  const drop = async (f?: File) => { if (!f) return; try { await api.importFile(f, "generic"); load(); } catch (e: any) { setErr(e.message); setDrawer("portfolio"); } };

  const nFilters = Object.values(filters).filter((v) => (Array.isArray(v) ? v.length : v != null)).length;
  const m = snap?.metrics;
  const P = snap ? { s: snap, ex, me } : null;

  return (
    <>
      <header className="bar">
        {status?.public && <div className="demo-note" role="note"><b>Public demo.</b> {status.synthetic_prices ? "Prices are simulated. " : ""}Your holdings are visible only to you and deleted after {status.session_hours ?? 24} hours. The advice here comes from the rules engine; the version that runs the trained local AI is on {REPO_URL ? <a href={REPO_URL} target="_blank" rel="noreferrer">GitHub</a> : "GitHub"}. Not financial advice.</div>}
        <div className="bar-row">
          <div className="brand"><Logo />StockAdvisor</div>
          <button className="btn small" onClick={() => setDrawer("portfolio")}>Your portfolio</button>
          <button className="btn small" onClick={() => setDrawer("filters")} disabled={!snap}>Filters{nFilters > 0 && <span className="count" aria-label={`${nFilters} active`}>{nFilters}</span>}</button>
          <div className="seg" role="group" aria-label="Time range">{[["3mo", "3 months"], ["6mo", "6 months"], ["1y", "1 year"], ["2y", "2 years"]].map(([k, l]) =>
            <button key={k} aria-pressed={period === k} onClick={() => setPeriod(k)}>{l}</button>)}</div>
          <span className="grow" />
          <div className="seg" role="group" aria-label="Theme">{["auto", "light", "dark"].map((t) => <button key={t} aria-pressed={theme === t} onClick={() => setTheme(t)}>{t[0].toUpperCase() + t.slice(1)}</button>)}</div>
          <button className="btn primary small" onClick={pdf} disabled={!snap || !!busy}>{busy === "pdf" && <span className="spinner" />}Download PDF report</button>
        </div>
        {snap && <nav className="chapters" aria-label="Sections">{CHAPTERS.map(([id, t]) => <a key={id} href={`#${id}`} aria-current={current === id}>{t}</a>)}</nav>}
      </header>

      <main className="page">
        {down && <div className="banner err" role="alert"><b>Can’t reach the backend.</b> Start it with <code>uvicorn app.main:app --port 8000</code> inside the <code>backend</code> folder, then reload this page.</div>}
        {err && <div className="banner" role="alert">{err}</div>}
        {snap?.meta.demo && <div className="banner"><b>Sample prices.</b> Live market data could not be fetched, so some prices are synthetic. Do not use this for real decisions.</div>}

        {!snap && !loading && !down && (
          <section className="start" onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); drop(e.dataTransfer.files[0]); }}>
            <h1>See what you really own.</h1>
            <p>Bring your holdings in and get plain-English charts, a second opinion for every position, and a PDF you can keep. Everything runs on your own computer.</p>
            <div className="paths">
              <label className={`path${drag ? " drag" : ""}`}><b>Drop in a file</b><span>A CSV or Excel export from your broker. Drag it here or click to choose one.</span>
                <input type="file" accept=".csv,.xlsx,.xls" hidden onChange={(e) => drop(e.target.files?.[0])} /></label>
              <button className="path" onClick={() => setDrawer("portfolio")}><b>Type it in</b><span>Add a ticker, how many you hold and what you paid.</span></button>
              <button className="path" onClick={async () => { await api.sample(); load(); }}><b>Try a sample</b><span>Explore with ten example holdings from Indonesia, the US and crypto.</span></button>
            </div>
          </section>)}
        {loading && !snap && !down && <p role="status" style={{ marginTop: 60 }}><span className="spinner" /> Fetching prices and crunching numbers…</p>}

        {snap && m && P && <>
          <section className="hero">
            <p className="hero-lead">Right now you own</p>
            <h1 className="misprint" data-t={money(snap.summary.total_value, snap.meta.base_ccy)}>{money(snap.summary.total_value, snap.meta.base_ccy)}</h1>
            <p className="hero-sub">across {snap.summary.n_holdings} holdings{snap.summary.n_holdings < snap.summary.n_total ? ` (of ${snap.summary.n_total}, after your filters)` : ""}. That is <b className={(snap.summary.pnl ?? 0) >= 0 ? "pos" : "neg"}>{(snap.summary.pnl ?? 0) >= 0 ? "up" : "down"} {pct(Math.abs(snap.summary.pnl_pct ?? 0), 1)}</b> on what you paid, {(snap.summary.pnl ?? 0) >= 0 ? "a gain" : "a loss"} of {money(Math.abs(snap.summary.pnl), snap.meta.base_ccy)}.</p>

            <div className="ruler">
              <div className="ruler-head"><b>Health {m.health_score} out of 100: {healthWord(m.health_score)}</b></div>
              <div className="ruler-track" role="img" aria-label={`Health score ${m.health_score} of 100, ${healthWord(m.health_score)}`}>
                {ZONES.map(([n, c]) => <i key={n} style={{ background: `color-mix(in srgb, ${c} 55%, var(--bg))` }} />)}
                <span className="ruler-pin" style={{ left: `${m.health_score}%` }} />
              </div>
              <div className="ruler-labels">{ZONES.map(([n]) => <span key={n}>{n}</span>)}</div>
              <p className="hint" style={{ marginTop: 10, maxWidth: "60ch" }}>A blend of how spread out you are, how much return you earn for the risk, how far you have fallen, and how much sits in one holding.</p>
            </div>

            <div className="figures">
              <div className="fig"><span>Profit or loss</span><b className={(snap.summary.pnl ?? 0) >= 0 ? "pos" : "neg"}>{pct(snap.summary.pnl_pct, 1, true)}</b><small>Against what you paid</small></div>
              <div className="fig"><span>Worst fall</span><b className="neg">{pct(m.max_drawdown, 0)}</b><small>From a high point to the lowest point after it</small></div>
              <div className="fig"><span>Yearly swing</span><b>{pct(m.ann_vol, 0)}</b><small>How far it typically moves up or down in a year</small></div>
              <div className="fig"><span>A bad day</span><b>{pct(m.var95_1d, 1)}</b><small>The loss you should expect on about 1 day in 20</small></div>
            </div>
            <details className="more"><summary>More numbers</summary>
              <div className="figures">
                <div className="fig"><span>Return per unit of risk</span><b>{m.sharpe?.toFixed(2) ?? "n/a"}</b><small>Above 1 is good, below 0.5 is weak</small></div>
                <div className="fig"><span>Effective holdings</span><b>{m.effective_n?.toFixed(1)}</b><small>You own {snap.summary.n_holdings}, but behave like this many equal ones</small></div>
                <div className="fig"><span>Market sensitivity</span><b>{m.beta?.toFixed(2) ?? "n/a"}</b><small>1.0 moves with the market, higher moves more</small></div>
                <div className="fig"><span>Your top 3</span><b>{pct(m.top3, 0)}</b><small>Share of the portfolio in your three biggest holdings</small></div>
              </div></details>
          </section>

          <Chapter id="stand" i={0}><C.Growth {...P} /><C.Drawdown {...P} /><C.Monthly {...P} /></Chapter>
          <Chapter id="own" i={1}><C.Allocation {...P} /><C.HoldingsMap {...P} /><HoldingsTable snap={snap} /></Chapter>
          <Chapter id="hurt" i={2}><C.Stress {...P} /><C.RiskContrib {...P} /><C.Correlation {...P} /><C.Frontier {...P} /></Chapter>
          <Chapter id="flow" i={3}><C.FlowNet {...P} /><C.FlowTrend {...P} /><C.FlowBars {...P} /><C.FlowScatter {...P} /><C.Scorecard {...P} /></Chapter>
          <Chapter id="said" i={4}>
            <C.Sentiment sent={sent} ex={ex} />
            <div className="actions"><button className="btn" onClick={refresh} disabled={!!busy}>{busy === "refresh" && <span className="spinner" />}Collect news and social</button></div>
          </Chapter>
          <Chapter id="todo" i={5}><Advisor advice={advice} onRun={runAdvice} onRefresh={refresh} prefs={prefs} setPrefs={setPrefs} status={status} busy={busy} /></Chapter>
          <p className="footer">This is a personal research tool, not financial advice. It summarises evidence and risk from past prices and public information; it cannot predict the future. Check the sources before you act.</p>
        </>}
      </main>
      <Drawer open={drawer} onClose={() => setDrawer(null)} options={options} filters={filters} setFilters={setFilters} onChanged={load} />
    </>
  );
}

function Chapter({ id, i, children }: { id: string; i: number; children: React.ReactNode }) {
  const [, title, lead] = CHAPTERS[i];
  return (<section id={id} className="chapter"><div className="chapter-head"><h2>{title}</h2><p>{lead}</p></div>{children}</section>);
}

function HoldingsTable({ snap }: { snap: Snapshot }) {
  const c = snap.meta.base_ccy;
  return (
    <section className="plate" aria-label="Holdings table">
      <div className="plate-art"><div className="plate-head"><h3>Every holding, in one table</h3></div>
        <div style={{ overflowX: "auto" }}>
          <table className="tbl"><thead><tr><th>Holding</th><th>Share</th><th>Value ({c})</th><th>Profit or loss</th><th>Yearly swing</th><th>Risk</th></tr></thead>
            <tbody>{snap.holdings.map((h) => (<tr key={h.ticker}><td><b>{h.ticker}</b><div className="hint">{h.name}, {h.sector}</div></td><td>{pct(h.weight, 1)}</td><td>{money(h.value, c)}</td>
              <td className={(h.pnl_pct ?? 0) >= 0 ? "pos" : "neg"}>{pct(h.pnl_pct, 1, true)}</td><td>{pct(h.vol, 0)}</td><td>{h.risk_bucket}</td></tr>))}</tbody></table>
        </div></div>
      <details className="notes" open><summary>How to read this</summary>
        <p><b>What you see</b>Each holding with its share of your portfolio, its value in {c}, and your profit or loss against what you paid.</p>
        <p><b>Risk levels</b>Based on how much the price swings in a year: low is under 20%, medium 20 to 40%, high above 40%.</p>
        <p><b>Tip</b>Use Filters at the top to look at just one country, currency or risk level.</p></details>
    </section>
  );
}
