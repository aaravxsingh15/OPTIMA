"use client";
import { Download, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, Notice, PageHead, Select, Stat, Table, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { getDatasets, inspect } from "@/lib/api";
import { int, label, pct } from "@/lib/format";
import type { DatasetInfo, Inspection } from "@/types";

export default function DataWorkspace() {
  const { setSource, source, loading } = useOptima();
  const [sets, setSets] = useState<DatasetInfo[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [info, setInfo] = useState<Inspection | null>(null);
  const [map, setMap] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { getDatasets().then(setSets).catch((e: Error) => setErr(e.message)); }, []);

  async function pick(f: File | undefined) {
    if (!f) return;
    setErr(null); setInfo(null); setFile(f); setBusy(true);
    try { const i = await inspect(f); setInfo(i); setMap(i.suggested_mapping); } catch (e) { setErr((e as Error).message); setFile(null); } finally { setBusy(false); }
  }
  const missing = info?.required.filter((r) => !map[r]) ?? [];

  return <>
    <PageHead title="Data Workspace">Upload an event log with one row per activity, or explore a synthetic dataset. Each row needs a case, an activity, a start and an end.</PageHead>
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Upload your event log" note="CSV or XLSX, up to 4 MB and 60,000 rows. The file is analysed in memory and discarded after each request.">
        <div className="rounded-md border border-dashed border-slate-300 bg-slate-50 p-6 text-center" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void pick(e.dataTransfer.files[0]); }}>
          <input ref={input} type="file" accept=".csv,.xlsx" className="sr-only" aria-label="Choose an event log file" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
          <Button icon={Upload} disabled={busy} onClick={() => input.current?.click()}>{busy ? "Reading file" : "Choose file"}</Button>
          <p className="mt-2 text-xs text-muted">{file ? `${file.name}, ${(file.size / 1024).toFixed(0)} KB` : "or drop it here"}</p>
        </div>
        {err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}
        <p className="mt-3 text-sm text-muted">Need the format? Download the template as <a className="font-medium text-blue underline" href="/api/template.csv">CSV</a> or <a className="font-medium text-blue underline" href="/api/template.xlsx">Excel</a>.</p>
      </Card>
      <Card title="Synthetic demonstration datasets" note="Generated with fixed random seeds. They do not describe any real company.">
        <Table head={["Dataset", "Events", "Files", ""]} align={["l", "r", "l", "r"]} rows={sets.map((s) => [s.label, int(s.events),
          <span key="f" className="flex gap-2"><a className="inline-flex items-center gap-1 text-blue underline" href={`/api/datasets/${s.id}.csv`}><Download size={13} />CSV</a><a className="text-blue underline" href={`/api/datasets/${s.id}.xlsx`}>Excel</a></span>,
          <button key="u" disabled={loading} className="font-medium text-blue underline" onClick={() => setSource({ kind: "demo", id: s.id })}>{source.kind === "demo" && source.id === s.id ? "In use" : "Analyse"}</button>])} />
      </Card>
      {info && file && <Card title="Map your columns" className="xl:col-span-2" note={`${int(info.rows)} rows found. Matches were suggested from the column names; check them before analysing.`}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[...info.required, ...info.optional].map((f) => <Select key={f} label={`${label(f)}${info.required.includes(f) ? " (required)" : ""}`} any="Not supplied" value={map[f] ?? ""} onChange={(v) => setMap({ ...map, [f]: v || null })} options={info.columns} />)}
        </div>
        <h3 className="mb-1 mt-5 text-sm font-semibold text-navy">First rows</h3>
        <Table head={info.columns} rows={info.preview.map((r) => r.map((c, i) => c ?? <span key={i} className="text-muted">empty</span>))} />
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button disabled={missing.length > 0 || loading} onClick={() => setSource({ kind: "upload", file, mapping: map })}>Analyse this file</Button>
          {missing.length > 0 && <span className="text-sm text-bad">Map these first: {missing.map(label).join(", ")}</span>}
        </div>
      </Card>}
    </div>
    <div className="mt-6"><WithData>{(d) => {
      const q = d.quality;
      return <>
        <h2 className="mb-3 text-lg font-semibold text-navy">Data quality report: {d.source.name}</h2>
        <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Quality score" value={`${q.quality_score} / 100`} tip={q.quality_score_definition} />
          <Stat label="Rows used" value={int(q.rows_valid)} sub={`of ${int(q.rows_received)} received`} />
          <Stat label="Rows excluded" value={int(q.rows_excluded)} sub={`${int(q.duplicate_rows)} duplicates`} />
          <Stat label="Cases" value={int(q.cases)} sub={`${q.activities} activities`} />
        </div>
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="Validation findings">
            {q.issues.length ? <ul className="space-y-2 text-sm">{q.issues.map((i) => <li key={i.code} className="flex gap-2"><Badge tone={i.severity === "error" ? "high" : i.severity === "warning" ? "medium" : "low"}>{label(i.severity)}</Badge><span>{i.message}</span></li>)}</ul> : <p className="text-sm">All rows passed validation.</p>}
            <p className="mt-3 text-sm text-muted">{q.timezone} Cost basis: {q.cost_basis.replace(/_/g, " ")}.</p>{q.notes.map((n) => <p key={n} className="mt-1 text-sm text-muted">{n}</p>)}
          </Card>
          <Card title="Missing values by field" note="Missing values stay missing. Nothing is imputed into your data."><Table max="300px" head={["Field", "Source column", "Missing", "Share"]} align={["l", "l", "r", "r"]} rows={Object.entries(q.missing_values).map(([k, v]) => [label(k), d.mapping[k] ?? "", int(v), pct(q.missing_pct[k])])} />
            {q.optional_fields_absent.length > 0 && <p className="mt-2 text-sm text-muted">Not supplied: {q.optional_fields_absent.map(label).join(", ")}.</p>}</Card>
        </div>
      </>;
    }}</WithData></div>
  </>;
}
