import type { Analysis, Config, DatasetInfo, Inspection, OptInput, OptResult, SimBody, SimResult } from "@/types";

export type Source = { kind: "demo"; id: string } | { kind: "upload"; file: File; mapping: Record<string, string | null> };
export const MAX_BYTES = 4 * 1024 * 1024;

async function check(r: Response): Promise<Response> {
  if (r.ok) return r;
  let msg = r.status === 413 ? "The file is larger than the 4 MB limit of the hosted version." : r.status >= 502 ? "The analytics service did not respond. Try again in a moment." : `Request failed (${r.status}).`;
  try {
    const d = (await r.json()).detail;
    if (typeof d === "string") msg = d;
    else if (Array.isArray(d)) msg = d.map((e: { loc?: unknown[]; msg?: string }) => `${e.loc?.slice(1).join(" ")}: ${e.msg}`).join("; ");
  } catch { /* not a JSON error body; keep the generic message */ }
  throw new Error(msg);
}

function form(src: Source, config: object): FormData {
  const f = new FormData();
  if (src.kind === "demo") f.set("dataset", src.id);
  else f.set("file", src.file);
  f.set("config", JSON.stringify(src.kind === "upload" ? { ...config, mapping: src.mapping } : config));
  return f;
}
const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const getDatasets = async (): Promise<DatasetInfo[]> => (await check(await fetch("/api/datasets"))).json();
export const analyse = async (s: Source, c: Config, signal: AbortSignal): Promise<Analysis> =>
  (await check(await fetch("/api/analyze", { method: "POST", body: form(s, c), signal }))).json();
export const optimise = async (b: OptInput): Promise<OptResult> => (await check(await fetch("/api/optimize", json(b)))).json();
export const simulate = async (baseline: object, b: SimBody): Promise<SimResult> => (await check(await fetch("/api/simulate", json({ baseline, ...b })))).json();

export async function inspect(file: File): Promise<Inspection> {
  if (file.size > MAX_BYTES) throw new Error(`This file is ${(file.size / 1048576).toFixed(1)} MB. The limit is 4 MB.`);
  const f = new FormData();
  f.set("file", file);
  return (await check(await fetch("/api/inspect", { method: "POST", body: f }))).json();
}

export async function downloadReport(ext: "pdf" | "xlsx", s: Source, config: object): Promise<void> {
  const r = await check(await fetch(`/api/report.${ext}`, { method: "POST", body: form(s, config) }));
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: `optima_report.${ext}` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
