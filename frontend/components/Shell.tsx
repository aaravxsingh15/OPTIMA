"use client";
import { Activity, BarChart3, BrainCircuit, Coins, Database, FileText, Gauge, Lightbulb, LoaderCircle, Menu, Settings, SlidersHorizontal, Users, Workflow, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { getDatasets } from "@/lib/api";
import { useOptima } from "@/hooks/useOptima";
import type { DatasetInfo } from "@/types";
import { Notice } from "./ui";

const NAV = [
  ["/", "Executive Overview", Gauge], ["/data", "Data Workspace", Database], ["/process", "Process Intelligence", Workflow], ["/bottlenecks", "Bottleneck Analysis", Activity],
  ["/predictive", "Predictive Analytics", BrainCircuit], ["/cost", "Cost Intelligence", Coins], ["/resources", "Resource Optimisation", Users], ["/simulator", "Scenario Simulator", SlidersHorizontal],
  ["/recommendations", "Recommendations", Lightbulb], ["/reports", "Reports", FileText], ["/settings", "Settings", Settings],
] as const;

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { source, setSource, data, loading, error, retry, config, update } = useOptima();
  const [open, setOpen] = useState(false);
  const [sets, setSets] = useState<DatasetInfo[]>([]);
  useEffect(() => { getDatasets().then(setSets).catch(() => setSets([])); }, []);
  const filtered = Object.values(config.filters).some(Boolean);

  return (
    <div className="min-h-screen lg:pl-60">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-navy/50 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-60 flex-col overflow-y-auto bg-navy text-white transition-transform lg:visible lg:translate-x-0 ${open ? "" : "invisible -translate-x-full"}`}>
        <div className="flex items-center justify-between px-5 pb-4 pt-5">
          <div><div className="flex items-center gap-2 text-lg font-semibold tracking-wide"><BarChart3 size={20} className="text-teal-300" />OPTIMA</div><div className="mt-1 text-xs text-slate-300">Identify. Predict. Optimize.</div></div>
          <button className="lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X size={20} /></button>
        </div>
        <nav aria-label="Main" className="flex-1 px-3 pb-4">
          {NAV.map(([href, label, Icon]) => (
            <Link key={href} href={href} onClick={() => setOpen(false)} aria-current={path === href ? "page" : undefined}
              className={`mb-0.5 flex items-center gap-3 rounded-md px-3 py-2 text-sm ${path === href ? "bg-navy-2 font-medium text-white" : "text-slate-300 hover:bg-navy-2/60 hover:text-white"}`}>
              <Icon size={17} className={path === href ? "text-teal-300" : ""} />{label}
            </Link>
          ))}
        </nav>
        <p className="px-5 pb-4 text-xs leading-relaxed text-slate-400">Files are analysed in memory and not stored.</p>
      </aside>

      <div className="sticky top-0 z-20 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-white px-4 py-2.5 sm:px-6">
        <button className="lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={22} /></button>
        <label className="flex min-w-0 items-center gap-2 text-sm text-muted"><span className="hidden sm:inline">Dataset</span>
          <select className="min-w-0 max-w-[58vw] rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-ink" value={source.kind === "demo" ? source.id : "upload"} onChange={(e) => setSource({ kind: "demo", id: e.target.value })}>
            {source.kind === "upload" && <option value="upload">{source.file.name}</option>}
            {sets.length ? sets.map((s) => <option key={s.id} value={s.id}>{s.label}</option>) : source.kind === "demo" && <option value={source.id}>Banking - Loan approval (synthetic)</option>}
          </select>
        </label>
        <span className={`rounded border px-2 py-0.5 text-xs font-medium ${source.kind === "demo" ? "border-amber-200 bg-amber-50 text-amber-800" : "border-blue-200 bg-blue-50 text-blue-800"}`}>{source.kind === "demo" ? "Synthetic data" : "Your data"}</span>
        {filtered && <button className="text-xs font-medium text-blue underline" onClick={() => update({ filters: {} })}>Clear filters</button>}
        {loading && data && <span role="status" className="ml-auto flex items-center gap-2 text-xs text-muted"><LoaderCircle size={14} className="animate-spin" />Updating analysis</span>}
      </div>
      <main id="main" className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6">
        {error && data && <div className="mb-4"><Notice tone="error">{error} The figures below are from the previous analysis. <button className="font-medium underline" onClick={retry}>Try again</button></Notice></div>}
        {children}
      </main>
    </div>
  );
}
