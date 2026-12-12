"use client";
import { useEffect, useRef, useState } from "react";
import type { Filters, Snapshot } from "@/lib/api";
import { api, emptyFilters } from "@/lib/api";

const LABEL: Record<string, string> = { regions: "Country or region", currencies: "Currency", asset_classes: "Asset type", sectors: "Sector", risk_buckets: "Risk level" };
const REGION: Record<string, string> = { ID: "Indonesia", US: "United States", GLOBAL: "Global and crypto", JP: "Japan", HK: "Hong Kong", SG: "Singapore", UK: "UK", AU: "Australia", DE: "Germany", FR: "France", KR: "Korea", IN: "India", CA: "Canada", MY: "Malaysia" };
const RISK: Record<string, string> = { low: "Low (calm)", medium: "Medium", high: "High (wild swings)" };

export function Drawer({ open, onClose, options, filters, setFilters, onChanged }: {
  open: "portfolio" | "filters" | null; onClose: () => void; options: Snapshot["options"] | null; filters: Filters; setFilters: (f: Filters) => void; onChanged: () => void;
}) {
  const [msg, setMsg] = useState<string | null>(null);
  const [broker, setBroker] = useState("generic");
  const [form, setForm] = useState({ ticker: "", qty: "", avg_cost: "" });
  const [list, setList] = useState<{ id: number; ticker: string; qty: number; avg_cost: number }[]>([]);
  const file = useRef<HTMLInputElement>(null);
  const portfolioRef = useRef<HTMLDivElement>(null);
  const filtersRef = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);

  const reload = () => api.holdings().then(setList).catch(() => {});
  useEffect(() => { if (open) { reload(); closeBtn.current?.focus(); (open === "filters" ? filtersRef : portfolioRef).current?.scrollIntoView({ block: "start" }); } }, [open]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  if (!open) return null;

  const changed = () => { reload(); onChanged(); };
  const toggle = (k: keyof Filters, v: string) => { const cur = filters[k] as string[]; setFilters({ ...filters, [k]: cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v] }); };
  const upload = async (f?: File) => {
    if (!f) return;
    try { const r = await api.importFile(f, broker); setMsg(`Imported ${r.imported} holdings. ${r.warnings.slice(0, 2).join(" ")}`); changed(); } catch (e: any) { setMsg(e.message); }
  };
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    try { await api.addHolding({ ticker: form.ticker, qty: +form.qty, avg_cost: +form.avg_cost }); setMsg(`Added ${form.ticker.toUpperCase()}.`); setForm({ ticker: "", qty: "", avg_cost: "" }); changed(); } catch (e: any) { setMsg(e.message); }
  };
  const active = Object.values(filters).some((v) => (Array.isArray(v) ? v.length : v != null));

  return (
    <>
      <div className="scrim" onClick={onClose} aria-hidden />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Portfolio and filters">
        <div className="drawer-head"><h2>Your portfolio</h2><button ref={closeBtn} className="btn small" onClick={onClose}>Close</button></div>
        <div ref={portfolioRef}>
          <h3>Add holdings</h3>
          <label className="field">Where is your file from?
            <select value={broker} onChange={(e) => setBroker(e.target.value)}>
              <option value="generic">Any CSV or Excel file</option><option value="stockbit">Stockbit</option><option value="ipot">IPOT</option><option value="indopremier">Indo Premier</option><option value="ajaib">Ajaib</option><option value="bibit">Bibit</option></select></label>
          <input ref={file} type="file" accept=".csv,.xlsx,.xls" hidden onChange={(e) => upload(e.target.files?.[0])} />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn small" onClick={() => file.current?.click()}>Upload file</button>
            <button className="btn small" onClick={async () => { await api.sample(); setMsg("Loaded the sample portfolio."); changed(); }}>Use the sample portfolio</button>
          </div>
          <form onSubmit={add} style={{ marginTop: 20 }}>
            <label className="field">Or type one in. Ticker<input required placeholder="BBCA.JK, AAPL or BTC-USD" value={form.ticker} onChange={(e) => setForm({ ...form, ticker: e.target.value })} /></label>
            <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) minmax(0,1fr)", gap: 10 }}>
              <label className="field">How many<input required type="number" min="0" step="any" value={form.qty} onChange={(e) => setForm({ ...form, qty: e.target.value })} /></label>
              <label className="field">Average price you paid<input required type="number" min="0" step="any" value={form.avg_cost} onChange={(e) => setForm({ ...form, avg_cost: e.target.value })} /></label>
            </div>
            <button className="btn small" type="submit">Add holding</button>
          </form>
          {msg && <p className="hint" role="status" style={{ marginTop: 10 }}>{msg}</p>}
          {list.length > 0 && <>
            <h3>What you own now</h3>
            <ul className="mini-list">{list.map((h) => (
              <li key={h.id}><span><b>{h.ticker}</b> <span className="hint">{h.qty.toLocaleString()} at {h.avg_cost.toLocaleString()}</span></span>
                <button className="x" aria-label={`Remove ${h.ticker}`} onClick={async () => { await api.delHolding(h.id); changed(); }}>×</button></li>))}</ul></>}
        </div>

        <div ref={filtersRef}>
          <h3>Show only</h3>
          {!options && <p className="hint">Add holdings to see filters.</p>}
          {options && (Object.keys(LABEL) as (keyof Filters)[]).map((k) => {
            const opts = (options as any)[k] as string[];
            if (!opts?.length) return null;
            return (<div key={k} style={{ marginBottom: 16 }}><p className="hint" style={{ marginBottom: 6 }}>{LABEL[k]}</p>
              <div className="chips">{opts.map((o) => <button key={o} className="chip" aria-pressed={(filters[k] as string[]).includes(o)} onClick={() => toggle(k, o)}>{k === "regions" ? REGION[o] ?? o : k === "risk_buckets" ? RISK[o] ?? o : o}</button>)}</div></div>);
          })}
          {active && <button className="btn small" onClick={() => setFilters(emptyFilters)}>Clear all filters</button>}
        </div>
      </aside>
    </>
  );
}
