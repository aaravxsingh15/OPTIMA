"use client";
import { AlertTriangle, Info, LoaderCircle, type LucideIcon } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { useOptima } from "@/hooks/useOptima";
import type { Analysis } from "@/types";

export function PageHead({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div><h1 className="text-2xl font-semibold tracking-tight text-navy">{title}</h1>{children && <p className="mt-1 max-w-3xl text-sm text-muted">{children}</p>}</div>
      {actions}
    </header>
  );
}

export function Card({ title, note, children, className = "", action }: { title?: string; note?: ReactNode; children: ReactNode; className?: string; action?: ReactNode }) {
  return (
    <section className={`min-w-0 rounded-lg border border-line bg-white p-4 sm:p-5 ${className}`}>
      {title && <div className="mb-3 flex items-start justify-between gap-3"><div><h2 className="text-[15px] font-semibold text-navy">{title}</h2>{note && <p className="mt-0.5 text-xs leading-relaxed text-muted">{note}</p>}</div>{action}</div>}
      {children}
    </section>
  );
}

export function Tip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span className="relative inline-flex">
      <button type="button" aria-label="How this is calculated" aria-describedby={open ? id : undefined} className="rounded-full text-muted hover:text-blue"
        onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onClick={() => setOpen(true)}>
        <Info size={14} />
      </button>
      {open && <span id={id} role="tooltip" className="absolute right-0 top-5 z-30 w-60 rounded-md bg-navy p-2.5 text-xs font-normal leading-relaxed text-white shadow-lg">{text}</span>}
    </span>
  );
}

export function Stat({ label, value, sub, tip }: { label: string; value: ReactNode; sub?: ReactNode; tip?: string }) {
  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <div className="flex items-start justify-between gap-2 text-[13px] text-muted"><span>{label}</span>{tip && <Tip text={tip} />}</div>
      <div className="mt-1.5 text-2xl font-semibold text-navy">{value}</div>
      {sub && <div className="mt-1 text-xs text-muted">{sub}</div>}
    </div>
  );
}

const TONE: Record<string, string> = {
  high: "bg-red-50 text-bad border-red-200", medium: "bg-amber-50 text-amber-800 border-amber-200", low: "bg-slate-50 text-slate-600 border-slate-200",
  good: "bg-emerald-50 text-good border-emerald-200", moderate: "bg-amber-50 text-amber-800 border-amber-200", neutral: "bg-slate-50 text-slate-600 border-slate-200", info: "bg-blue-50 text-blue-800 border-blue-200",
};
export function Badge({ tone, children }: { tone: string; children: ReactNode }) {
  return <span className={`inline-block whitespace-nowrap rounded border px-1.5 py-0.5 text-xs font-medium ${TONE[tone.toLowerCase()] ?? TONE.neutral}`}>{children}</span>;
}

export function Table({ head, rows, align = [], max }: { head: ReactNode[]; rows: ReactNode[][]; align?: ("l" | "r")[]; max?: string }) {
  return (
    <div className="overflow-auto" style={max ? { maxHeight: max } : undefined} tabIndex={max ? 0 : undefined}>
      <table className="w-full text-sm">
        <thead className="sticky top-0 bg-white"><tr>{head.map((h, i) => <th key={i} scope="col" className={`border-b border-line px-2 py-2 text-xs font-semibold text-muted first:pl-0 last:pr-0 ${align[i] === "r" ? "text-right" : "text-left"}`}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-b border-line/60 last:border-0">{r.map((c, j) => <td key={j} className={`px-2 py-2 align-top first:pl-0 last:pr-0 ${align[j] === "r" ? "whitespace-nowrap text-right" : ""}`}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function Button({ children, onClick, kind = "primary", disabled, icon: Icon, type = "button" }: { children: ReactNode; onClick?: () => void; kind?: "primary" | "ghost"; disabled?: boolean; icon?: LucideIcon; type?: "button" | "submit" }) {
  return (
    <button type={type} onClick={onClick} disabled={disabled} className={`inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium ${kind === "primary" ? "bg-blue text-white hover:bg-blue-700" : "border border-line bg-white text-navy hover:bg-slate-50"}`}>
      {Icon && <Icon size={16} />}{children}
    </button>
  );
}

export const inputCls = "w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-ink";
export function Select({ label, value, onChange, options, any }: { label: string; value: string; onChange: (v: string) => void; options: (string | [string, string])[]; any?: string }) {
  return (
    <label className="block min-w-0 text-xs font-medium text-muted">{label}
      <select className={`${inputCls} mt-1`} value={value} onChange={(e) => onChange(e.target.value)}>
        {any !== undefined && <option value="">{any}</option>}
        {options.map((o) => (Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o}>{o}</option>))}
      </select>
    </label>
  );
}

/** Numeric input that keeps the raw text while typing and reports undefined when empty. */
export function NumField({ label, value, onChange, hint, min, max, step = "any" }: { label: string; value: number | undefined; onChange: (v: number | undefined) => void; hint?: string; min?: number; max?: number; step?: number | "any" }) {
  const [text, setText] = useState<string | null>(null);
  return (
    <label className="block min-w-0 text-xs font-medium text-muted">{label}
      <input className={`${inputCls} mt-1`} type="number" inputMode="decimal" min={min} max={max} step={step} value={text ?? value ?? ""}
        onChange={(e) => { setText(e.target.value); const n = e.target.valueAsNumber; onChange(Number.isFinite(n) ? n : undefined); }} onBlur={() => setText(null)} />
      {hint && <span className="mt-1 block font-normal leading-snug">{hint}</span>}
    </label>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "error"; children: ReactNode }) {
  const c = { info: "border-blue-200 bg-blue-50 text-blue-900", warn: "border-amber-200 bg-amber-50 text-amber-900", error: "border-red-200 bg-red-50 text-red-900" }[tone];
  return <div role={tone === "error" ? "alert" : undefined} className={`flex gap-2 rounded-md border p-3 text-sm ${c}`}>{tone === "info" ? <Info size={16} className="mt-0.5 shrink-0" /> : <AlertTriangle size={16} className="mt-0.5 shrink-0" />}<div className="min-w-0">{children}</div></div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-sm text-muted">{children}</div>;
}

/** Shows loading and error states, then renders children with the analysis result. */
export function WithData({ children }: { children: (d: Analysis) => ReactNode }) {
  const { data, loading, error, retry } = useOptima();
  if (!data && loading) return <div role="status" className="flex min-h-[50vh] flex-col items-center justify-center gap-3 text-sm text-muted"><LoaderCircle className="animate-spin text-blue" size={28} />Mining the process, scoring bottlenecks and training models</div>;
  if (!data) return <div className="space-y-3"><Notice tone="error">{error ?? "No analysis is available."}</Notice><Button kind="ghost" onClick={retry}>Try again</Button></div>;
  return <>{children(data)}</>;
}
