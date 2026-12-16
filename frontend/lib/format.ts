import type { Num } from "@/types";

const LOCALE: Record<string, string> = { INR: "en-IN", USD: "en-US", EUR: "en-IE", GBP: "en-GB" };
const ok = (v: Num | undefined): v is number => v !== null && v !== undefined && Number.isFinite(v);

export const num = (v: Num | undefined, d = 1) => (ok(v) ? v.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }) : "n/a");
export const int = (v: Num | undefined) => num(v, 0);
export const pct = (v: Num | undefined, d = 1) => (ok(v) ? `${num(v, d)}%` : "n/a");
export const hours = (v: Num | undefined) => (!ok(v) ? "n/a" : Math.abs(v) >= 1000 ? `${int(v)} h` : `${num(v, 1)} h`);
export const money = (v: Num | undefined, cur: string, compact = false) =>
  ok(v) ? new Intl.NumberFormat(LOCALE[cur] ?? "en-US", { style: "currency", currency: cur, maximumFractionDigits: compact ? 1 : 0, notation: compact ? "compact" : "standard" }).format(v) : "n/a";
export const label = (k: string) => { const s = k.replace(/_pct$|_h$/, "").replace(/_/g, " "); return (s.charAt(0).toUpperCase() + s.slice(1)).replace(/\bsla\b/gi, "SLA").replace(/\bid\b/g, "ID").replace(/^P95/, "95th percentile"); };
export const short = (s: string, n = 24) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
