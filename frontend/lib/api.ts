export const API = process.env.NEXT_PUBLIC_API ?? "http://localhost:8000";
export const REPO_URL = process.env.NEXT_PUBLIC_REPO_URL ?? "";
// On the public website every visitor gets a random private id, kept in this browser, so nobody sees anyone else's holdings.
// On your own computer (NEXT_PUBLIC_PUBLIC_DEMO unset) no id is sent and the app behaves as before.
const PUBLIC_DEMO = process.env.NEXT_PUBLIC_PUBLIC_DEMO === "1";
function sessionId(): string {
  try {
    let id = localStorage.getItem("sa_session");
    if (!id || !/^[A-Za-z0-9_-]{16,64}$/.test(id)) {
      id = (crypto.randomUUID?.() ?? Math.random().toString(36).slice(2) + Date.now().toString(36)).replace(/[^A-Za-z0-9_-]/g, "") + "00000000000000";
      localStorage.setItem("sa_session", id);
    }
    return id;
  } catch {
    return (window as unknown as { __sa?: string }).__sa ??= Math.random().toString(36).slice(2).padEnd(16, "0");
  }
}
const sessionHeaders = (): Record<string, string> => (PUBLIC_DEMO && typeof window !== "undefined" ? { "X-Session": sessionId() } : {});

export type Filters = { regions: string[]; currencies: string[]; asset_classes: string[]; sectors: string[]; risk_buckets: string[]; min_weight: number | null };
export type Prefs = { risk: "low" | "medium" | "high"; horizon: "short" | "medium" | "long"; max_pos: number };
export const emptyFilters: Filters = { regions: [], currencies: [], asset_classes: [], sectors: [], risk_buckets: [], min_weight: null };

export type Holding = {
  ticker: string; name: string; asset_class: string; region: string; currency: string; sector: string; qty: number; avg_cost: number;
  last_price: number; value: number; cost: number; pnl: number; pnl_pct: number | null; weight: number; vol: number | null; risk_bucket: string;
  rsi: number | null; vs_ma50: number | null; vs_ma200: number | null; mom_3m: number | null; pos_52w: number | null;
  mfi14: number | null; cmf20: number | null; net_flow_20d: number | null; turnover_20d: number | null; signal_score: number; signals: string[]; source: string;
};
export type Snapshot = {
  empty: false;
  meta: { as_of: string; base_ccy: string; period: string; benchmark: { ticker: string; name: string }; demo: boolean; sources: Record<string, string> };
  summary: { total_value: number; total_cost: number; pnl: number; pnl_pct: number | null; n_holdings: number; n_total: number; base_ccy: string };
  holdings: Holding[];
  options: { regions: string[]; currencies: string[]; asset_classes: string[]; sectors: string[]; risk_buckets: string[] };
  allocation: Record<"asset_class" | "region" | "currency" | "sector" | "risk", { name: string; value: number; weight: number }[]>;
  metrics: Record<string, number | null> & { health_score: number };
  series: { dates: string[]; portfolio: number[]; benchmark: number[]; drawdown: number[]; rolling_vol: (number | null)[] };
  correlation: { labels: string[]; matrix: number[][]; top_pairs: { a: string; b: string; corr: number }[]; lowest_pairs: { a: string; b: string; corr: number }[] };
  monthly: { year: number; month: number; ret: number | null }[];
  risk_contrib: { ticker: string; weight: number; risk_share: number | null }[];
  frontier: {
    points: { vol: number; ret: number; sharpe: number }[]; current: { vol: number; ret: number; sharpe: number | null };
    min_vol: { vol: number; ret: number; weights: Record<string, number> }; max_sharpe: { vol: number; ret: number; sharpe: number; weights: Record<string, number> };
  };
  money_flow: { per_holding: { ticker: string; cmf20: number | null; mfi14: number | null; net_flow_20d: number | null; turnover_20d: number | null; weight: number }[];
    portfolio_cmf: { dates: string[]; values: (number | null)[] } };
  stress: { name: string; impact_pct: number; impact_value: number; note: string }[];
  price_paths: Record<string, number[]>;
};
export type FilteredOut = { empty: true };
export type Explain = { title: string; what: string; how: string; why: string };
export type Decision = {
  ticker: string; name: string; weight: number; pnl_pct: number | null; action: "BUY_MORE" | "HOLD" | "TRIM" | "SELL"; confidence: number; target_weight: number;
  summary: string; reasoning: string[]; risks: string[]; engine: string;
  evidence: { n: number; title: string; source: string; tier: string; url: string; sentiment: number }[];
  sentiment: Record<string, { n: number; avg: number }>;
};
export type Advice = { id: number; engine: string; decisions: Decision[]; portfolio_notes: string[]; disclaimer: string; scraped: Record<string, number> };
export type Status = { ollama: boolean; model: string; rag: string; holdings: number; docs: number; base_ccy: string; public?: boolean; synthetic_prices?: boolean; session_hours?: number };

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(API + path, { ...init, headers: { ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...sessionHeaders() } });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(msg);
  }
  return r.json();
}
const post = <T,>(p: string, body: unknown) => req<T>(p, { method: "POST", body: JSON.stringify(body) });

export const api = {
  status: () => req<Status>("/api/status"),
  explanations: () => req<Record<string, Explain>>("/api/explanations"),
  personal: (b: unknown) => post<Record<string, string>>("/api/explanations/personal", b),
  holdings: () => req<{ id: number; ticker: string; qty: number; avg_cost: number }[]>("/api/holdings"),
  addHolding: (h: { ticker: string; qty: number; avg_cost: number }) => post("/api/holdings", h),
  delHolding: (id: number) => req(`/api/holdings/${id}`, { method: "DELETE" }),
  sample: () => post("/api/holdings/sample", {}),
  importFile: (file: File, broker: string) => { const f = new FormData(); f.append("file", file); f.append("broker", broker); f.append("replace", "true");
    return req<{ imported: number; warnings: string[] }>("/api/holdings/import", { method: "POST", body: f }); },
  snapshot: (b: unknown) => post<Snapshot>("/api/snapshot", b),
  refresh: (sources: string[]) => post<Record<string, number | string>>("/api/evidence/refresh", { sources }),
  demoEvidence: () => post<{ added: number }>("/api/evidence/demo", {}),
  sentiment: () => req<Record<string, Record<string, { n: number; avg: number }>>>("/api/sentiment"),
  advice: (b: unknown) => post<Advice>("/api/advice", b),
  feedback: (b: unknown) => post("/api/feedback", b),
  pdf: async (b: unknown) => { const r = await fetch(API + "/api/report.pdf", { method: "POST", headers: { "Content-Type": "application/json", ...sessionHeaders() }, body: JSON.stringify(b) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail); return r.blob(); },
};
