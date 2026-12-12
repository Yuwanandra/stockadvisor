export const pct = (v: number | null | undefined, d = 1, sign = false) =>
  v == null ? "n/a" : `${sign && v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`;

export const money = (v: number | null | undefined, ccy = "IDR", compact = true) => {
  if (v == null) return "n/a";
  try {
    return new Intl.NumberFormat("en", { style: "currency", currency: ccy, notation: compact ? "compact" : "standard", maximumFractionDigits: compact ? 2 : 0 }).format(v);
  } catch { return `${ccy} ${v.toLocaleString()}`; }
};

export const shortDate = (s: string) => { const d = new Date(s); return d.toLocaleDateString("en", { month: "short", year: "2-digit" }); };

export const ACTION_TEXT: Record<string, string> = { BUY_MORE: "Buy more", HOLD: "Hold", TRIM: "Trim", SELL: "Sell" };
export const ACTION_HELP: Record<string, string> = {
  BUY_MORE: "Add to this position, up to the target weight.", HOLD: "Keep it as it is.",
  TRIM: "Sell part of it to bring the weight down.", SELL: "Exit the position.",
};
export const TIER_LABEL: Record<string, string> = { official: "Official", media: "News media", social: "Social media", github: "GitHub (unofficial)" };
export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
