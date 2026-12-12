"use client";
import { useMemo, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, Pie, PieChart, ReferenceLine,
  ResponsiveContainer, Scatter, ScatterChart, Tooltip, Treemap, XAxis, YAxis, ZAxis,
} from "recharts";
import type { Explain, Snapshot } from "@/lib/api";
import { MONTHS, money, pct, shortDate } from "@/lib/format";
import { ChartCard, Tip } from "./ChartCard";

type P = { s: Snapshot; ex: Record<string, Explain>; me: Record<string, string> };
const COLORS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)", "var(--c6)", "var(--c7)", "var(--c8)"];
const axis = { stroke: "var(--muted)", fontSize: 13, tickLine: false, axisLine: false } as const;
const grid = <CartesianGrid stroke="var(--line)" strokeDasharray="2 4" vertical={false} />;

/** diverging colour: gain-teal for >0, loss-coral for <0, neutral at 0. */
const div = (v: number, max = 1) => {
  const t = Math.min(Math.abs(v) / max, 1);
  return `color-mix(in srgb, ${v >= 0 ? "var(--gain)" : "var(--loss)"} ${Math.round(14 + t * 76)}%, var(--bg))`;
};

const legendText = (v: string) => <span style={{ color: "var(--ink-2)" }}>{v}</span>;
const endLabel = (n: number, text: string, color: string) => (p: any) =>
  p.index === n - 1 ? <text key={text} x={p.x + 8} y={p.y + 4} fill={color} fontSize={13} fontWeight={700}>{text}</text> : <g key={p.index} />;

export function Growth({ s, ex, me }: P) {
  const data = useMemo(() => s.series.dates.map((d, i) => ({ d, You: s.series.portfolio[i], [s.meta.benchmark.name]: s.series.benchmark[i] })), [s]);
  return (
    <ChartCard ex={ex.growth} personal={me.growth} wide summary={me.growth}>
      <ResponsiveContainer width="100%" height={340}>
        <LineChart data={data} margin={{ left: 0, right: 64, top: 10 }}>
          {grid}<XAxis dataKey="d" tickFormatter={shortDate} minTickGap={50} {...axis} /><YAxis domain={["auto", "auto"]} {...axis} width={44} />
          <ReferenceLine y={100} stroke="var(--line)" strokeDasharray="4 4" />
          <Tooltip content={<Tip fmt={(v) => v.toFixed(1)} />} /><Legend iconType="plainline" formatter={legendText} />
          <Line dataKey="You" stroke="var(--c1)" strokeWidth={3.5} dot={false} label={endLabel(data.length, "You", "var(--c1)")} />
          <Line dataKey={s.meta.benchmark.name} stroke="var(--muted)" strokeWidth={2.5} strokeDasharray="7 5" dot={false} label={endLabel(data.length, "Market", "var(--muted)")} />
        </LineChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Drawdown({ s, ex, me }: P) {
  const data = s.series.dates.map((d, i) => ({ d, dd: s.series.drawdown[i] }));
  return (
    <ChartCard ex={ex.drawdown} personal={me.drawdown} summary={me.drawdown}>
      <ResponsiveContainer width="100%" height={240}>
        <AreaChart data={data} margin={{ left: 0, right: 10 }}>
          {grid}<XAxis dataKey="d" tickFormatter={shortDate} minTickGap={50} {...axis} />
          <YAxis tickFormatter={(v) => pct(v, 0)} {...axis} width={46} />
          <Tooltip content={<Tip fmt={(v) => pct(v)} />} />
          <Area dataKey="dd" name="Below peak" stroke="var(--loss)" fill="var(--loss)" fillOpacity={0.28} strokeWidth={2.5} />
        </AreaChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Allocation({ s, ex, me }: P) {
  const [lens, setLens] = useState<keyof Snapshot["allocation"]>("asset_class");
  const labels: Record<string, string> = { asset_class: "Asset type", region: "Country", currency: "Currency", sector: "Sector", risk: "Risk level" };
  const data = s.allocation[lens];
  const ccy = s.meta.base_ccy;
  return (
    <ChartCard ex={ex.allocation} personal={me.allocation} summary={`Allocation by ${labels[lens]}: ` + data.map((d) => `${d.name} ${pct(d.weight, 0)}`).join(", ")}
      controls={<div className="seg" role="group" aria-label="Group by">{Object.entries(labels).map(([k, v]) =>
        <button key={k} aria-pressed={lens === k} onClick={() => setLens(k as any)}>{v}</button>)}</div>}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 220px), 1fr))", alignItems: "center" }}>
        <ResponsiveContainer width="100%" height={260}>
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius="58%" outerRadius="92%" paddingAngle={2} stroke="var(--bg)" strokeWidth={3}>
              {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
            </Pie>
            <Tooltip content={<Tip fmt={(v) => money(v, ccy)} />} />
          </PieChart>
        </ResponsiveContainer>
        <ul style={{ listStyle: "none", margin: 0, padding: "0 8px" }}>
          {data.map((d, i) => (
            <li key={d.name} style={{ display: "flex", justifyContent: "space-between", gap: 10, padding: "5px 0", borderBottom: "1px solid var(--line-soft)" }}>
              <span><span style={{ color: COLORS[i % COLORS.length] }}>● </span>{d.name}</span><b>{pct(d.weight, 1)}</b>
            </li>))}
        </ul>
      </div>
    </ChartCard>
  );
}

export function HoldingsMap({ s, ex, me }: P) {
  const data = s.holdings.map((h) => ({ name: h.ticker, size: h.value, pnl: h.pnl_pct ?? 0, w: h.weight }));
  const Node = (p: any) => {
    const { x, y, width, height, name, pnl, w } = p;
    if (width < 4 || height < 4 || name == null) return null;
    return (
      <g>
        <rect x={x} y={y} width={width} height={height} fill={div(pnl, 0.6)} stroke="var(--bg)" strokeWidth={4} />
        {width > 58 && height > 40 && <>
          <text x={x + 10} y={y + 22} fill="var(--ink)" fontWeight={700} fontSize={13}>{name}</text>
          {width > 92 ? <text x={x + 10} y={y + 40} fill="var(--ink-2)" fontSize={12}>{pct(pnl, 0, true)} · {pct(w, 0)}</text> : <text x={x + 10} y={y + 40} fill="var(--ink-2)" fontSize={12}>{pct(pnl, 0, true)}</text>}</>}
      </g>
    );
  };
  return (
    <ChartCard ex={ex.treemap} personal={me.treemap} summary={me.treemap}>
      <ResponsiveContainer width="100%" height={300}>
        <Treemap data={data} dataKey="size" content={<Node />} isAnimationActive={false}>
          <Tooltip content={({ payload }) => payload?.[0] ? (
            <div className="tooltip"><b>{payload[0].payload.name}</b>Value: {money(payload[0].payload.size, s.meta.base_ccy)}<br />Profit/loss: {pct(payload[0].payload.pnl, 1, true)}</div>) : null} />
        </Treemap>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Correlation({ s, ex, me }: P) {
  const { labels, matrix } = s.correlation;
  const n = labels.length;
  return (
    <ChartCard ex={ex.correlation} personal={me.correlation} wide summary={me.correlation}>
      <div style={{ overflowX: "auto", padding: 8 }}>
        <table style={{ borderCollapse: "separate", borderSpacing: 3, margin: "0 auto" }} aria-label="Correlation matrix">
          <thead><tr><th />{labels.map((l) => <th key={l} style={{ fontSize: 11, color: "var(--muted)", fontWeight: 600, writingMode: "vertical-rl", transform: "rotate(180deg)", height: 78 }}>{l}</th>)}</tr></thead>
          <tbody>{matrix.map((row, i) => (
            <tr key={i}><th style={{ fontSize: 11, color: "var(--muted)", textAlign: "right", paddingRight: 6, fontWeight: 600 }}>{labels[i]}</th>
              {row.map((v, j) => (
                <td key={j} title={`${labels[i]} vs ${labels[j]}: ${v.toFixed(2)}`}
                  style={{ width: n > 12 ? 30 : 44, height: n > 12 ? 30 : 38, background: i === j ? "var(--line-soft)" : div(v, 1), borderRadius: 2, textAlign: "center", fontSize: 11, color: "var(--ink)" }}>
                  {i === j ? "" : v.toFixed(1)}</td>))}
            </tr>))}</tbody>
        </table>
      </div>
    </ChartCard>
  );
}

export function RiskContrib({ s, ex, me }: P) {
  const data = s.risk_contrib.map((r) => ({ t: r.ticker, "Share of money": r.weight, "Share of risk": r.risk_share ?? 0 }));
  return (
    <ChartCard ex={ex.riskcontrib} personal={me.riskcontrib} summary={me.riskcontrib}>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={data} margin={{ left: 0, right: 10 }}>
          {grid}<XAxis dataKey="t" {...axis} interval={0} angle={-35} textAnchor="end" height={54} /><YAxis tickFormatter={(v) => pct(v, 0)} {...axis} width={42} />
          <Tooltip content={<Tip fmt={(v) => pct(v)} />} cursor={{ fill: "var(--line-soft)" }} /><Legend formatter={legendText} />
          <Bar dataKey="Share of money" fill="var(--line)" stroke="var(--muted)" strokeWidth={1.5} /><Bar dataKey="Share of risk" fill="var(--c1)" />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Frontier({ s, ex, me }: P) {
  const f = s.frontier;
  const pts = f.points.map((p) => ({ x: p.vol * 100, y: p.ret * 100, z: p.sharpe }));
  return (
    <ChartCard ex={ex.frontier} personal={me.frontier} summary={me.frontier}>
      <ResponsiveContainer width="100%" height={300}>
        <ScatterChart margin={{ left: 0, right: 14, top: 10 }}>
          {grid}<XAxis type="number" dataKey="x" name="Risk" unit="%" {...axis} domain={["auto", "auto"]} tickFormatter={(v) => v.toFixed(0)} />
          <YAxis type="number" dataKey="y" name="Return" unit="%" {...axis} width={44} domain={["auto", "auto"]} tickFormatter={(v) => v.toFixed(0)} />
          <ZAxis range={[24, 24]} /><Tooltip content={<Tip fmt={(v) => v.toFixed(1) + "%"} />} /><Legend formatter={legendText} />
          <Scatter name="Other mixes" data={pts} fill="var(--muted)" fillOpacity={0.4} />
          <Scatter name="Best return per risk" data={[{ x: f.max_sharpe.vol * 100, y: f.max_sharpe.ret * 100 }]} fill="var(--c2)" shape="diamond">{null}</Scatter>
          <Scatter name="Lowest risk" data={[{ x: f.min_vol.vol * 100, y: f.min_vol.ret * 100 }]} fill="var(--c1)" shape="square" />
          <Scatter name="Your mix" data={[{ x: f.current.vol * 100, y: f.current.ret * 100 }]} fill="var(--loss)" shape="star" />
        </ScatterChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Monthly({ s, ex, me }: P) {
  const years = [...new Set(s.monthly.map((m) => m.year))].sort();
  const get = (y: number, m: number) => s.monthly.find((x) => x.year === y && x.month === m + 1)?.ret ?? null;
  return (
    <ChartCard ex={ex.monthly} personal={me.monthly} wide summary="Monthly returns heatmap">
      <div style={{ overflowX: "auto", padding: 8 }}>
        <table style={{ borderCollapse: "separate", borderSpacing: 3, width: "100%" }} aria-label="Monthly returns">
          <thead><tr><th />{MONTHS.map((m) => <th key={m} style={{ fontSize: 11, color: "var(--muted)", fontWeight: 600 }}>{m}</th>)}</tr></thead>
          <tbody>{years.map((y) => (
            <tr key={y}><th style={{ fontSize: 12, color: "var(--muted)", paddingRight: 6 }}>{y}</th>
              {MONTHS.map((_, m) => { const v = get(y, m); return (
                <td key={m} title={v == null ? "no data" : `${MONTHS[m]} ${y}: ${pct(v, 1, true)}`}
                  style={{ background: v == null ? "transparent" : div(v, 0.12), borderRadius: 2, textAlign: "center", fontSize: 11, height: 34, minWidth: 40 }}>
                  {v == null ? "" : (v * 100).toFixed(0)}</td>); })}
            </tr>))}</tbody>
        </table>
      </div>
    </ChartCard>
  );
}

export function Stress({ s, ex, me }: P) {
  const narrow = typeof window !== "undefined" && window.innerWidth < 700;
  const data = s.stress.map((x) => ({ name: x.name, v: x.impact_pct, note: x.note, abs: x.impact_value }));
  return (
    <ChartCard ex={ex.stress} personal={me.stress} wide summary={me.stress}>
      <ResponsiveContainer width="100%" height={60 + data.length * 44}>
        <BarChart data={data} layout="vertical" margin={{ left: 0, right: 30 }}>
          <CartesianGrid stroke="var(--line-soft)" horizontal={false} />
          <XAxis type="number" tickFormatter={(v) => pct(v, 0)} {...axis} /><YAxis type="category" dataKey="name" width={narrow ? 120 : 300} {...axis} fontSize={13} />
          <ReferenceLine x={0} stroke="var(--ink-2)" />
          <Tooltip content={({ payload }) => payload?.[0] ? (<div className="tooltip"><b>{payload[0].payload.name}</b>{pct(payload[0].payload.v, 1, true)} ({money(payload[0].payload.abs, s.meta.base_ccy)})<div className="hint">{payload[0].payload.note}</div></div>) : null} />
          <Bar dataKey="v" >{data.map((d, i) => <Cell key={i} fill={d.v < 0 ? "var(--loss)" : "var(--gain)"} />)}</Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function FlowBars({ s, ex, me }: P) {
  const data = s.money_flow.per_holding.map((h) => ({ t: h.ticker, v: h.cmf20 ?? 0 }));
  return (
    <ChartCard ex={ex.flow_bars} personal={me.flow_bars} summary={me.flow_bars}>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={data} margin={{ left: 0, right: 10 }}>
          {grid}<XAxis dataKey="t" {...axis} interval={0} angle={-35} textAnchor="end" height={54} /><YAxis {...axis} width={40} domain={[-0.5, 0.5]} />
          <ReferenceLine y={0} stroke="var(--ink-2)" /><ReferenceLine y={0.1} stroke="var(--line)" strokeDasharray="3 3" /><ReferenceLine y={-0.1} stroke="var(--line)" strokeDasharray="3 3" />
          <Tooltip content={<Tip fmt={(v) => v.toFixed(2)} />} cursor={{ fill: "var(--line-soft)" }} />
          <Bar dataKey="v" name="Money flow" >{data.map((d, i) => <Cell key={i} fill={d.v >= 0 ? "var(--gain)" : "var(--loss)"} />)}</Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function FlowTrend({ s, ex, me }: P) {
  const t = s.money_flow.portfolio_cmf;
  const data = t.dates.map((d, i) => ({ d, v: t.values[i] }));
  return (
    <ChartCard ex={ex.flow_trend} personal={me.flow_trend} summary={me.flow_trend}>
      <ResponsiveContainer width="100%" height={280}>
        <AreaChart data={data} margin={{ left: 0, right: 10 }}>
          {grid}<XAxis dataKey="d" tickFormatter={shortDate} minTickGap={50} {...axis} /><YAxis {...axis} width={40} />
          <ReferenceLine y={0} stroke="var(--ink-2)" /><Tooltip content={<Tip fmt={(v) => v.toFixed(2)} />} />
          <Area dataKey="v" name="Weighted money flow" stroke="var(--c1)" fill="var(--c1)" fillOpacity={0.2} strokeWidth={2.5} />
        </AreaChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function FlowScatter({ s, ex }: P) {
  const data = s.holdings.filter((h) => h.mfi14 != null && h.mom_3m != null).map((h) => ({ x: h.mfi14!, y: h.mom_3m! * 100, name: h.ticker, w: h.weight * 1000 }));
  return (
    <ChartCard ex={ex.flow_scatter} personal="Holdings in the top-right are rising on strong buying. Bottom-left is falling on selling." summary="Money flow index versus 3 month momentum">
      <ResponsiveContainer width="100%" height={300}>
        <ScatterChart margin={{ left: 0, right: 20, top: 10, bottom: 10 }}>
          {grid}<XAxis type="number" dataKey="x" name="Money Flow Index" domain={[0, 100]} {...axis} /><YAxis type="number" dataKey="y" name="3-month change" unit="%" {...axis} width={46} tickFormatter={(v) => v.toFixed(0)} />
          <ZAxis dataKey="w" range={[60, 380]} /><ReferenceLine x={50} stroke="var(--line)" /><ReferenceLine y={0} stroke="var(--line)" />
          <Tooltip content={({ payload }) => payload?.[0] ? (<div className="tooltip"><b>{payload[0].payload.name}</b>Money Flow Index {payload[0].payload.x.toFixed(0)}<br />3-month change {payload[0].payload.y.toFixed(1)}%</div>) : null} />
          <Scatter data={data} fill="var(--c1)" fillOpacity={0.75} />
        </ScatterChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Sentiment({ sent, ex }: { sent: Record<string, Record<string, { n: number; avg: number }>>; ex: Record<string, Explain> }) {
  const tiers = ["official", "media", "social", "github"];
  const colors: Record<string, string> = { official: "var(--c1)", media: "var(--c3)", social: "var(--c2)", github: "var(--c4)" };
  const data = Object.entries(sent).map(([t, v]) => ({ t, ...Object.fromEntries(tiers.map((k) => [k, v[k]?.avg ?? null])) }));
  const total = Object.values(sent).reduce((a, v) => a + Object.values(v).reduce((b, x) => b + x.n, 0), 0);
  return (
    <ChartCard ex={ex.sentiment} wide personal={total ? `${total} articles and posts are in your evidence library.` : "Nothing collected yet. Press “Collect news and social” to start."}>
      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={data} margin={{ left: 0, right: 10 }}>
          {grid}<XAxis dataKey="t" {...axis} interval={0} angle={-35} textAnchor="end" height={54} /><YAxis domain={[-1, 1]} {...axis} width={36} />
          <ReferenceLine y={0} stroke="var(--ink-2)" /><Tooltip content={<Tip fmt={(v) => (v == null ? "-" : v.toFixed(2))} />} cursor={{ fill: "var(--line-soft)" }} /><Legend formatter={legendText} />
          {tiers.map((k) => <Bar key={k} dataKey={k} name={k === "github" ? "GitHub (unofficial)" : k[0].toUpperCase() + k.slice(1)} fill={colors[k]}  />)}
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function Scorecard({ s, ex }: P) {
  return (
    <ChartCard ex={ex.signals} personal={`Strongest signal: ${[...s.holdings].sort((a, b) => b.signal_score - a.signal_score)[0].ticker}. Weakest: ${[...s.holdings].sort((a, b) => a.signal_score - b.signal_score)[0].ticker}.`} wide summary="Technical scorecard table">
      <div style={{ overflowX: "auto" }}>
        <table className="tbl">
          <thead><tr><th>Holding</th><th>Score</th><th>vs 200-day</th><th>3-month</th><th>RSI</th><th>Money flow</th><th style={{ textAlign: "left" }}>Why</th></tr></thead>
          <tbody>{[...s.holdings].sort((a, b) => b.signal_score - a.signal_score).map((h) => (
            <tr key={h.ticker}><td><b>{h.ticker}</b><div className="hint">{h.name}</div></td>
              <td className={h.signal_score > 0 ? "pos" : h.signal_score < 0 ? "neg" : ""}><b>{h.signal_score > 0 ? "+" : ""}{h.signal_score}</b></td>
              <td className={(h.vs_ma200 ?? 0) >= 0 ? "pos" : "neg"}>{pct(h.vs_ma200, 0, true)}</td><td className={(h.mom_3m ?? 0) >= 0 ? "pos" : "neg"}>{pct(h.mom_3m, 0, true)}</td>
              <td>{h.rsi ?? "n/a"}</td><td className={(h.cmf20 ?? 0) >= 0 ? "pos" : "neg"}>{h.cmf20?.toFixed(2) ?? "n/a"}</td>
              <td style={{ textAlign: "left", color: "var(--ink-2)", maxWidth: 360 }}>{h.signals.join("; ") || "No strong signal"}</td></tr>))}</tbody>
        </table>
      </div>
    </ChartCard>
  );
}

export function FlowNet({ s, ex, me }: P) {
  const ccy = s.meta.base_ccy;
  const data = s.money_flow.per_holding.filter((h) => h.net_flow_20d != null).map((h) => ({ t: h.ticker, v: h.net_flow_20d as number })).sort((a, b) => b.v - a.v);
  return (
    <ChartCard ex={ex.flow_net} personal={me.flow_net} summary={me.flow_net}>
      <ResponsiveContainer width="100%" height={60 + data.length * 36}>
        <BarChart data={data} layout="vertical" margin={{ left: 0, right: 24 }}>
          <CartesianGrid stroke="var(--line)" strokeDasharray="2 4" horizontal={false} />
          <XAxis type="number" tickFormatter={(v) => money(v, ccy)} {...axis} /><YAxis type="category" dataKey="t" width={84} {...axis} />
          <ReferenceLine x={0} stroke="var(--ink)" strokeWidth={2} />
          <Tooltip content={<Tip fmt={(v) => money(v, ccy)} />} cursor={{ fill: "var(--line-soft)" }} />
          <Bar dataKey="v" name="Net money flow" barSize={18}>{data.map((d, i) => <Cell key={i} fill={d.v >= 0 ? "var(--gain)" : "var(--loss)"} />)}</Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}
